"""Compare a working tree with GitLab branch tips without checking them out."""
from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

try:
    from .code_lines import EXCLUDED_DIRS, SOURCE_EXTENSIONS, mask_source_comments
except ImportError:
    from code_lines import EXCLUDED_DIRS, SOURCE_EXTENSIONS, mask_source_comments


REPOSITORIES = {
    name: f"git@gitlab.shutatech.com:phx/ios/{name}.git"
    for name in ("aside", "aside2", "aside3", "aside4", "aside5")
}
REPOSITORY_ACCESS_ERRORS = (
    b"the project you were looking for could not be found or you don't have permission to view it",
    b"you are not allowed to download code from this project",
    b"you are not allowed to access this project",
)
WINDOW = 5
VENDOR_DIRS = EXCLUDED_DIRS | {"third_party", "thirdparties", "dependencies", "external"}
GIT_LOCATION_VARS = {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
                     "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_REPLACE_REF_BASE", "GIT_PREFIX"}
GIT_ENV = {key: value for key, value in os.environ.items() if key not in GIT_LOCATION_VARS}
GIT_ENV.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
GIT_OPTIONS = ("-c", "core.sshCommand=ssh -o BatchMode=yes -o ConnectTimeout=8")


def git(directory, *args, data=None, timeout=120):
    command = ["git", *GIT_OPTIONS, "-C", str(directory), *args]
    if args[0] not in {"fetch", "ls-remote"}:
        return subprocess.run(command, env=GIT_ENV, input=data, capture_output=True,
                              check=True, timeout=timeout).stdout
    # Interrupt Git and its SSH child together so Git can release shallow.lock.
    with subprocess.Popen(command, env=GIT_ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as process:
        try:
            stdout, stderr = process.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
            raise
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command, stdout, stderr)
        return stdout


def target_branch(root):
    """Exclude only the target's own tracked branch or exact same-origin commit."""
    try:
        url = git(root, "remote", "get-url", "origin").decode().strip()
        match = re.fullmatch(
            r"(?:git@|(?:ssh://git@|https://))gitlab\.shutatech\.com[:/]phx/ios/(aside[2-5]?)(?:\.git)?/?",
            url,
        )
        if match is None:
            return None, None, None
        commit = git(root, "rev-parse", "HEAD").decode().strip()
        local_ref = git(root, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()
        tracked = git(
            root, "for-each-ref", "--format=%(upstream:remotename)%00%(upstream:remoteref)",
            f"refs/heads/{local_ref}",
        ).decode().strip()
        branch = tracked.removeprefix("origin\0refs/heads/") if tracked.startswith("origin\0refs/heads/") else local_ref
        return match[1], branch, commit
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None, None, None


def eligible(path, ignored, excluded):
    parts = path.parts
    return (
        path.suffix.lower() in SOURCE_EXTENSIONS
        and not any(
            part.lower() in VENDOR_DIRS or part.lower() in ignored
            or part.endswith(("Tests", "UITests"))
            or part.lower().endswith((".framework", ".xcframework"))
            for part in parts[:-1]
        )
        and not path.stem.endswith(("Test", "Tests"))
        and not path.stem.lower().startswith("test_")
        and not path.stem.lower().endswith(".generated")
        and not any(path.is_relative_to(prefix) for prefix in excluded)
    )


def effective_lines(text, suffix):
    clean = mask_source_comments(text, suffix)
    return [(line, " ".join(raw.split())) for line, raw in enumerate(clean.split("\n"), 1) if raw.strip()]


def source_windows(lines, target_starts=None):
    keys = [key for _, key in lines]
    for start in range(len(lines) - WINDOW + 1):
        if target_starts is not None and keys[start] not in target_starts:
            continue
        window = tuple(keys[start:start + WINDOW])
        if target_starts is not None or (sum(map(len, window)) >= 80 and len(set(window)) >= 3):
            yield start, lines[start][0], window


def load_repository(directory, url, name, target, ignored, excluded):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not (directory / "HEAD").exists():
        git(directory, "init", "--bare", "--quiet", "--template=")
        git(directory, "config", "remote.origin.url", url)
        git(directory, "config", "remote.origin.promisor", "true")
        git(directory, "config", "remote.origin.partialclonefilter", "blob:none")
    if git(directory, "config", "remote.origin.url").decode().strip() != url:
        raise ValueError("Git 缓存地址不匹配")
    ref_args = ("for-each-ref", "--format=%(objectname)%09%(refname)", "refs/heads")
    refs = git(directory, *ref_args).splitlines()
    upstream = git(directory, "ls-remote", "--heads", "origin", timeout=20).splitlines()
    if set(refs) != set(upstream):
        git(directory, "fetch", "--quiet", "--depth=1", "--filter=blob:none", "--no-tags",
            "--no-recurse-submodules", "--no-write-fetch-head", "--prune",
            "origin", "+refs/heads/*:refs/heads/*", timeout=360)
        refs = git(directory, *ref_args).splitlines()
    branches, trees, blobs = [], {}, {}
    skipped = 0
    for ref in refs:
        commit, refname = ref.decode().split("\t")
        branch = refname.removeprefix("refs/heads/")
        if name == target[0] and (commit == target[2] or branch == target[1]):
            skipped += 1
            continue
        if commit not in trees:
            files = []
            for entry in git(directory, "ls-tree", "-rz", commit).split(b"\0")[:-1]:
                header, filename = entry.split(b"\t", 1)
                mode, _, oid_bytes = header.split()
                if mode not in (b"100644", b"100755"):
                    continue
                path = PurePosixPath(os.fsdecode(filename))
                if eligible(path, ignored, excluded):
                    oid = oid_bytes.decode("ascii")
                    language = ".swift" if path.suffix.lower() == ".swift" else ".c"
                    blobs.setdefault(oid, set()).add(language)
                    files.append((path.as_posix(), oid, language))
            trees[commit] = files
        if trees[commit]:
            branches.append((branch, commit, trees[commit]))

    if blobs:
        checked = git(directory, "cat-file", "--batch-check=%(objectname) %(objecttype)",
                      data=("\n".join(blobs) + "\n").encode("ascii"))
        missing = [row.split()[0] for row in checked.splitlines() if row.endswith(b" missing")]
        # An explicit batch of blob OIDs needs --refetch to bypass shallow
        # connectivity negotiation on GitLab's upload-pack.
        if missing:
            git(directory, "fetch", "--quiet", "--no-tags", "--no-recurse-submodules",
                "--no-write-fetch-head", "--refetch", "--filter=blob:none",
                "--stdin", "origin", data=b"\n".join(missing) + b"\n", timeout=360)
    return branches, blobs, skipped


def read_blob_hits(directory, blobs, index, memo):
    """Stream only source blobs, analyzing identical blobs once per audit."""
    pending = [(oid, languages - memo.get(oid, {}).keys()) for oid, languages in blobs.items()]
    pending = [(oid, languages) for oid, languages in pending if languages]
    if not pending:
        return
    target_starts = {window[0] for window in index}
    # --batch does not need a worktree or invoke filters or diff drivers.
    with tempfile.TemporaryFile() as requests:
        requests.write(("".join(f"{oid}\n" for oid, _ in pending)).encode("ascii"))
        requests.seek(0)
        with subprocess.Popen(
            ["git", "-C", str(directory), "cat-file", "--batch"],
            env=GIT_ENV, stdin=requests, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as batch:
            try:
                for oid, languages in pending:
                    header = batch.stdout.readline().split()
                    if len(header) == 2 and header[-1] == b"missing":
                        continue
                    if len(header) != 3 or header[0].decode() != oid or header[1] != b"blob":
                        raise ValueError("Git 源码对象读取不完整")
                    raw = batch.stdout.read(int(header[2]))
                    if len(raw) != int(header[2]) or batch.stdout.read(1) != b"\n":
                        raise ValueError("Git 源码对象读取不完整")
                    for language in languages:
                        try:
                            text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
                            hits = {}
                            for _, line, window in source_windows(effective_lines(text, language), target_starts):
                                if window in index:
                                    hits.setdefault(window, line)
                        except (UnicodeError, ValueError, RecursionError):
                            hits = None
                        memo.setdefault(oid, {})[language] = hits
                if batch.wait(timeout=5):
                    raise ValueError("Git 源码对象读取失败")
            finally:
                if batch.poll() is None:
                    batch.kill()


def audit_source_similarity(root, policy, code_result, cache_dir=None):
    result = {
        "id": "CODE-004", "title": "A 面源码重复度", "status": "NOT_VERIFIABLE",
        "severity": "medium", "expected": "与任一参考分支的有效源码重复率不超过 10%",
        "actual": "", "manual_check": None, "evidence": [], "details": [],
    }
    index = defaultdict(list)
    locations = []
    total = 0
    try:
        if code_result["status"] == "NOT_VERIFIABLE":
            raise ValueError("A 面源码统计不完整")
        ignored = {str(path).lower() for path in policy.get("ignored_paths", [])}
        excluded = [PurePosixPath(path) for path in policy.get("code_line_excluded_paths", [])]
        for item in code_result["details"]:
            if not item.get("code_lines"):
                continue
            path = PurePosixPath(item["path"])
            if not eligible(path, ignored, excluded):
                continue
            raw = (root / path).read_text(encoding="utf-8-sig")
            lines = effective_lines(raw, path.suffix)
            for start, line, window in source_windows(lines):
                index[window].append((total + start, len(locations)))
                locations.append((path.as_posix(), line))
            total += len(lines)
        if not total or not index:
            raise ValueError("A 面没有可用于比对的连续有效代码")
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        result["actual"] = f"无法建立待审源码指纹（{error if type(error) is ValueError else type(error).__name__}）"
        result["manual_check"] = "确认有效源码范围与读取状态后重新扫描。"
        return result

    target = target_branch(root)
    cache = cache_dir or Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "ios-aside-review" / "gitlab-v1"
    try:
        version = re.search(rb"git version (\d+)\.(\d+)", git(root, "--version", timeout=5))
        git_supported = version and tuple(map(int, version.groups())) >= (2, 45)
    except (OSError, subprocess.SubprocessError):
        git_supported = False
    if not git_supported:
        result["actual"] = "GitLab 比对需要 Git 2.45 或更高版本"
        result["manual_check"] = "升级本机 Git 后重跑。"
        return result
    # Prevent concurrent refreshes from changing the same shallow refs mid-scan.
    try:
        import fcntl

        if cache.resolve().is_relative_to(root.resolve()):
            raise OSError("缓存必须位于被扫描项目之外")
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = (cache / ".lock").open("a")
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            score = compare_repositories(cache, index, locations, total, target, ignored, excluded)
    except (OSError, ImportError) as error:
        result["actual"] = f"无法使用 GitLab 本地缓存（{type(error).__name__}）"
        result["manual_check"] = "确认缓存可写、当前无并行更新后重跑。"
        return result
    result.update(score)
    return result


def compare_repositories(cache, index, locations, total, target, ignored, excluded):
    details, failures = [], []
    checked_repositories, inaccessible_repositories = [], []
    memo = {}
    best = None
    compared = self_skipped = unread = 0
    with ThreadPoolExecutor(max_workers=len(REPOSITORIES)) as pool:
        jobs = {
            name: pool.submit(load_repository, cache / name, url, name, target, ignored, excluded)
            for name, url in REPOSITORIES.items()
        }
        for name, job in jobs.items():
            try:
                branches, blobs, skipped = job.result()
                read_blob_hits(cache / name, blobs, index, memo)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                if isinstance(error, subprocess.CalledProcessError) and any(
                    message in (error.stderr or b"").lower() for message in REPOSITORY_ACCESS_ERRORS
                ):
                    inaccessible_repositories.append(name)
                    continue
                failures.append(name)
                reason = "请求超时" if isinstance(error, subprocess.TimeoutExpired) else "SSH 拉取或 Git 对象读取失败"
                details.append({
                    "label": name, "status": "NOT_VERIFIABLE",
                    "actual": f"GitLab 读取不完整（{reason}）",
                })
                continue
            if branches:
                checked_repositories.append(name)
            self_skipped += skipped
            for branch, commit, files in branches:
                covered, evidence = set(), []
                complete = True
                for path, oid, language in files:
                    hits = memo.get(oid, {}).get(language)
                    if hits is None:
                        complete = False
                        continue
                    for window, ref_line in hits.items():
                        for start, location in index[window]:
                            if start not in covered and len(evidence) < 5:
                                local_path, local_line = locations[location]
                                evidence.append({"path": local_path, "line": local_line,
                                                 "excerpt": f"{name}/{branch} · {path}:{ref_line}"})
                            covered.update(range(start, start + WINDOW))
                compared += 1
                unread += not complete
                count = len(covered)
                status = "FAIL" if count * 10 > total else "PASS" if complete else "NOT_VERIFIABLE"
                row = {
                    "label": f"{name}/{branch}", "status": status,
                    "actual": f"{count / total:.2%}（{count:,}/{total:,} 行）" + ("" if complete else "，参考源码部分无法解析"),
                    "commit": commit, "matched_lines": count, "target_lines": total, "evidence": evidence,
                }
                details.append(row)
                if best is None or count > best["matched_lines"]:
                    best = row
    incomplete = bool(failures or unread or best is None)
    status = "FAIL" if best and best["status"] == "FAIL" else "NOT_VERIFIABLE" if incomplete else "PASS"
    actual = f"最高 {best['actual']} · {best['label']}" if best else "未找到可比对参考分支"
    if checked_repositories:
        actual += f"；比对范围：{'、'.join(checked_repositories)}"
    actual += f"；已比较 {compared:,} 个分支，跳过自身 {self_skipped} 个"
    if inaccessible_repositories:
        actual += f"；无访问权限或仓库不可见，已跳过：{'、'.join(inaccessible_repositories)}"
    if failures:
        actual += f"；读取失败：{'、'.join(failures)}"
    if unread:
        actual += f"；{unread} 个分支有源码无法读取或解析"
    return {
        "status": status, "severity": {"FAIL": "high", "PASS": "info", "NOT_VERIFIABLE": "medium"}[status],
        "actual": actual, "details": details, "evidence": best["evidence"] if best else [],
        "manual_check": (
            "复核最高匹配的源码及第三方排除范围。" if status == "FAIL" else
            "确认 GitLab SSH 权限、网络和参考分支源码可读取后重跑。" if incomplete else None
        ),
    }
