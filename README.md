# aside_review

iOS A 面审核技能

版本 **1.3.1**。对 iOS 项目执行只读上架风险检查，默认生成中文 A4 PDF。技能目录名为 `ios-aside-review`，GitHub 仓库名为 `aside_review`。

## 安装

从 [最新正式版本](https://github.com/LiHiTao/aside_review/releases/latest) 下载 `ios-aside-review.zip`，解压后将整个 `ios-aside-review` 文件夹放入：

- Codex：`~/.codex/skills/`
- 支持相同 SKILL.md 格式的工具：放入该工具的技能目录。

安装副本不要包含 `.git`。在 Codex 中使用 `$ios-aside-review` 并指定 iOS 项目路径即可。复制到桌面的文件夹也可直接安装。

需要 Python 3.10 或更新版本。图标比对需要 Pillow，PDF 需要 ReportLab 和可嵌入中文字体，验证 PDF 还需要 pypdf。Codex 优先使用 bundled Python。其它环境可运行 `python3 -m pip install pillow reportlab pypdf`，并按 SKILL.md 配置中文字体。

## 每次执行前自动更新

技能从固定的公开仓库 `LiHiTao/aside_review` 查询最新正式 Release，并将标签版本与本地 `VERSION` 比较。相同版本继续执行；有更新则下载该发布标签的完整技能，核验版本和文件结构后替换本地安装，再使用新扫描器运行。

```bash
python3 ~/.codex/skills/ios-aside-review/scripts/update_skill.py --check
python3 ~/.codex/skills/ios-aside-review/scripts/audit_ios_a_side.py /path/to/ios-project --format pdf
```

独立检查命令退出码：`0` 表示已是最新，`10` 表示已更新（需重新读取技能说明），`2` 表示失败。扫描器入口也会检查更新，不会在网络失败、版本不符或更新失败时静默执行旧版。正式 Release 以外的分支提交和预发布版本不作为更新源；本地版本更高时不降级。

更新保留旧目录备份以供恢复，失败回滚，不写入被审计项目。Git 仓库和 worktree 用于开发，不自动覆盖；请将发布文件复制为普通技能安装目录使用。

## 闪退与主动退出风险（CRASH-001）

默认在 `CODE-004` 后检查 A 面源码。弹窗按钮的回调调用 `exit(0)` 会被判为 `FAIL`。仅显示“Exit”或关闭弹窗不触发该规则。应让用户取消、重试或返回可继续操作的页面。

`try!`、`as!`、强制解包等风险提示为 `WARN`，需结合实际输入和调用路径核实。检查只读源码，不接入崩溃监控 SDK，也不运行应用。具体判定见 [闪退与主动退出风险](references/rules.md#闪退与主动退出风险crash-001)。

## 产品真实性与重复风险（REVIEW-002）

`REVIEW-002` 紧随 `REVIEW-001`，默认执行。完整清单为 24 项，schema 2.0 不变。三个子项共同形成一条结论。

| 子项 | 检查重点 | 可选输入 |
|---|---|---|
| 5.6 | 对照页面承诺和实际调用，复核支付交付、加密导出、评价奖励和操作结果 | `--description` 指定本轮送审描述 |
| 4.3(a) | 逐个对比工程的源码结构、界面文案、商店描述和素材 | `--peer` 指定本地对照工程，可重复传入 |
| 4.3(b) | 核对品类、核心任务和用户可感知的差异 | `--listing` 指定同类产品的描述文本，每款一份，可重复传入 |

以下示例同时提供本轮描述、两个对照工程、一份同类产品描述和一份脱敏审核反馈。

```bash
python3 scripts/audit_ios_a_side.py /path/to/App \
  --peer /path/to/PeerA --peer /path/to/PeerB \
  --listing /path/to/comparable-product.txt \
  --description /path/to/submitted-description.txt \
  --feedback /path/to/redacted-feedback.txt
```

对照工程与目标工程应为不同且互不包含的目录。请将报告写在这些工程外。送审描述、同类产品描述和审核反馈请使用不同的非空文本文件，每份不超过 4 MiB。

本项默认只读目标工程。仅在用户指定时读取额外材料，不自动查找相邻工程、访问商店或向外部服务发送材料。`--feedback` 用于提示历史条款的复测方向。未提供对照仍可检查本地实现，证据不足时保留需复核状态。具体判定见 [规则参考](references/rules.md#产品真实性与重复风险review-002)。

## 审核规则

完整规则见 [SKILL.md](SKILL.md) 与 [规则参考](references/rules.md)。其中：

- 5.6 隐藏功能与展示真实性风险：结合语句/分支关联检查业务切换、演示数据持久化、素材回退、模拟进度及本地成功提示；默认 WARN，不因关键词直接判违规。
- StoreKit 2 简化检查：任一明确 API 用法即可通过，允许新旧混用；并入内购汇总，保留子项结构。不追踪完整购买流程，不把导入、注释或普通同名方法作为证据。
- WKWebView 简化检查：工程存在 WKWebView 初始化/明确类型及对应加载调用即可。不识别按钮或协议入口，不要求代理、URL、挂载或调用可达性，不联网验证；通过不证明两类协议已接入。
- 同一档位同时含 `id` 与 `productId` 时只统计真实商品 ID，不需修改项目字段名规避重复计数。
- 档位按商品列表原有价格顺序，从默认 $0.99 起递增判断，不要求名称或商品 ID 包含序号。
- 存在非空应用描述文案即通过描述检查，不要求包含内购用语。
- 麦克风必须配置合格的 NSMicrophoneUsageDescription，缺失时权限配置和用途文案均失败。ATT 未使用且未配置时通过。
- 疑似无用代码与批量展开：Swift 私有函数候选达到 10% 且 300 行提醒，达到 20% 且 1000 行高优先级提醒。连续至少 100 次逐条追加静态数据独立提醒，并报告展开行数与扣除后的参考行数。
- A 面源码文件数必须严格超过 20：20 个失败，21 个通过；沿用 A 面范围，空文件、纯注释和非源码不计入。
- A 面源码重复度默认执行，从五个内部 GitLab 仓库中比对当前账号有权限读取的仓库。使用 `--no-compare-gitlab` 可跳过本次比对，原 `--compare-gitlab` 参数仍可用。报告列出比对范围和跳过的仓库。排除第三方库后，任一参考分支覆盖待审源码超过 10% 即失败。需要 Git 2.45 或更新版本及 GitLab SSH 读取权限。首次建立参考源码缓存，后续增量更新。
- A 面有效源码必须严格超过 5000 行，排除空行和纯注释；默认直接统计传入工程，`a_side_source_paths` 缺省或 `[]` 均使用根目录，具体口径见 SKILL.md。
- Restore 按实际代码/操作入口检查，协议中“不提供恢复购买”的说明不会因关键词误报。
- LaunchScreen 支持新版 Xcode 文件夹同步，核对对应 target、同步目录与排除名单。
- App 图标通过 `https://app-icon-audit.vercel.app` 只读比对共享 R2 图库，无需分享码。最高分高于 85% 为 FAIL。除补充分析 REVIEW-002 和明确跳过的 CODE-004 外，其余检查没有 FAIL 或 NOT_VERIFIABLE 且全部主图标比对完整后，统一提交低于 85% 的新图标入库。同工程已入库图标不作为自身相似度参考。
- 静态通过不代表购买、交易验证或真机布局已经通过，也不保证 Apple 审核结果。

## 开发与发布

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

测试使用模拟 GitHub 和图标 API 响应，不依赖公网，也不会修改已安装技能。开发者更新 `VERSION` 和发布说明后提交，再创建与版本相同的标签（例如 `v1.3.1`）。发布工作流会运行测试、核对标签与 VERSION，并创建带安装 ZIP 的正式 GitHub Release。只有 Release 发布成功后，使用者才会收到更新。

首个发布标签为 `v1.0.0`。不要复用或移动已经发布的版本标签。

更新 API 依据 [GitHub Releases 文档](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) 和 [仓库 ZIP 下载文档](https://docs.github.com/en/rest/repos/contents#download-a-repository-archive-zip)。
