---
name: ios-aside-review
description: 用于目录结构不固定的 iOS A 面项目只读上架风险审计。适用于上架前检查、拒审排查、闪退与主动退出风险检查、产品真实性与重复风险分析、批量展开代码行数复核、疑似无用代码、隐藏功能、StoreKit、WKWebView、权限、隐私与商店元数据检查，以及用户明确使用 $ios-aside-review 的场景。
---

# iOS A 面审核检查

## 目标

使用只读扫描器和规则参考，对任意目录结构的 iOS A 面项目默认仅输出中文 A4 PDF 报告。报告必须列出全部检查项，并区分确定性缺陷、通过证据、静态无法确认事项和警告；不要把沙盒购买、真机弹窗、ATT 实际显示或视觉布局结果伪装成静态通过。

## 版本与执行前更新

当前发布版本为 `1.3.1`，安装版本以技能根目录 `VERSION` 为准，官方仓库为 `LiHiTao/aside_review`（公开）。每次使用本技能，必须先执行：

```bash
python3 scripts/update_skill.py --check
```

- 退出码 `0`：已确认本地与 GitHub 最新正式 Release 一致，继续审计。
- 退出码 `10`：已更新本地技能。重新读取更新后的 `SKILL.md` 和 `references/rules.md`，再按新版本规则执行。
- 其它非零退出码：检查或更新失败，明确告知原因并停止本次审计；不得静默使用旧版，也不得把失败解释为已是最新。

检查以 GitHub 的正式 Release 为准，不跟随未发布的分支提交或预发布版本。新版本下载完成并核验后才替换本地技能；失败保留原版，成功更新保留旧版备份供恢复。本地版本高于线上版本时不自动降级。Git 开发仓库和 worktree 不自动覆盖，需在独立安装副本运行技能。

扫描器命令本身也执行同样检查；更新后启动新的 Python 进程运行新扫描器，避免继续使用旧代码。更新只影响技能安装目录，不修改被审计的 iOS 项目。公开仓库无需 GitHub 登录即可检查更新。发布及安装方式见仓库 `README.md`。

## 快速使用

从 Skill 目录运行：

```bash
python3 scripts/audit_ios_a_side.py ./path/to/project \
  --format pdf \
  --output-dir /tmp/ios-aside-review-report
```

也可以使用项目级策略覆盖默认规则：

```bash
python3 scripts/audit_ios_a_side.py ./path/to/project \
  --config ./path/to/a-side-policy.json \
  --format pdf
```

未指定 `--output-dir` 时，报告写入系统临时目录。默认拒绝把报告写入被审计项目内部；只有用户明确要求并使用 `--allow-project-output` 时才允许项目内输出。

常规审计默认执行 GitLab 源码比对，使用 Git 2.45 或更新版本及当前账号已有的 GitLab SSH 读取权限。只有用户明确要求跳过时才添加 `--no-compare-gitlab`。重新检查曾显示“未启用 GitLab 源码比对”的项目时，直接执行默认审计命令。

## 工作流

1. 确认目标目录存在；先读取现有 `AGENTS.md`、项目说明和策略文件，但不要修改它们。
2. 发现 `.xcodeproj`、`.xcworkspace`、`Info.plist`、`.entitlements`、`.storyboard`、`.xcprivacy`、Swift/Objective-C 源码、JSON、字符串文件和商店元数据。不要假设固定目录。
3. 检查非忽略目录中是否存在 `PrivacyInfo.xcprivacy`；A 面默认不需要该文件，发现任意一个即判定为 `FAIL` 并列出全部相对路径。
4. 扫描源码、配置、权限文案、商店元数据和隐私文本中的敏感词；默认覆盖 AI/人工智能、Dating/交友、赌博/博彩、色情/成人内容，发现命中时聚合为一个失败项。
5. 默认忽略 `.git`、`Pods`、`Carthage`、`build`、`DerivedData`、`.build`、`xcuserdata`、`node_modules`、`swiftshield-output` 等生成或第三方目录；策略可追加忽略目录。
6. 先运行 `scripts/audit_ios_a_side.py`，再按 `references/rules.md` 解读证据。扫描器只读目标文件。图标检查使用共享 API，协议检查不发送网络请求。
7. 输出规则表中的全部检查项。在内部审计结果中为 `FAIL` 保留相对项目根目录的文件路径、行号、实际值、期望值和修复方向；PDF 仅显示完整检查清单与结论，不直接编辑代码。用户明确要求详细证据时再按需提供。
8. 对 `NOT_VERIFIABLE` 给出人工验证步骤，例如 StoreKit 沙盒购买和真机检查 iPad 视觉布局。相机/相册/麦克风/ATT/Push 权限不扩展检查运行时弹窗、ATT 请求时机或自定义授权按钮。
9. 最终回复使用中文，只交付 PDF 报告并汇总四种状态；优先提示 `FAIL`、`WARN` 和 `NOT_VERIFIABLE`，PDF 完整清单不得省略 `PASS`。除非用户明确要求其它格式，不生成或交付 Markdown、JSON 报告。

## 默认策略

```json
{
  "required_prices_usd": ["0.99", "2.99", "9.99", "19.99", "49.99", "99.99"],
  "allow_extra_tiers": true,
  "require_submit_for_review": true,
  "app_name_min_letters": 4,
  "app_name_max_letters": 7,
  "description_max_chars": 55,
  "forbid_restore": true,
  "forbid_notification_delegate": true,
  "forbid_privacy_manifest": true,
  "sensitive_terms": {
    "AI/人工智能": ["AI", "artificial intelligence", "人工智能", "OpenAI", "ChatGPT", "Gemini", "Claude", "LLM"],
    "Dating/交友": ["dating", "dating app", "matchmaking", "约会", "交友", "相亲"],
    "赌博/博彩": ["gambling", "casino", "betting", "poker", "lottery", "赌博", "博彩", "赌场", "下注"],
    "色情/成人内容": ["porn", "pornography", "xxx", "adult content", "sexual", "nude", "色情", "淫秽", "成人内容", "裸体"]
  },
  "a_side_source_paths": [],
  "code_line_excluded_paths": [],
  "code_line_threshold": 5000,
  "source_file_threshold": 20,
  "unused_code_warn_ratio": 0.10,
  "unused_code_warn_lines": 300,
  "unused_code_high_ratio": 0.20,
  "unused_code_high_lines": 1000,
  "ignored_paths": []
}
```

六个价格是默认 B 面基线，额外档位允许存在。不要根据某个项目当前的商品数量改变基线；如 B 面改档位，使用 `--config` 明确覆盖。商品的金币/积分数量不作为检查项，也不在报告中展示；不要要求 product ID、reference_name 或 name 包含金币/积分数量。

档位顺序（IAP-007）根据商品价格判断：默认从 $0.99 起，依次为 $2.99、$9.99、$19.99、$49.99、$99.99，额外档位按价格递增排列。检查商品列表原有顺序，不要求 product ID、reference_name 或 name 包含档位序号；缺少命名序号不能作为无法确认的理由。价格缺失或动态无法解析时保留 `NOT_VERIFIABLE`；明确乱序时为 `FAIL`。自定义价格基线沿用项目策略。

商店元数据购买用途（META-001）仅检查是否存在非空应用描述文案：有应用描述即 `PASS`，不要求文案说明内购方式、积分用途或付费操作，也不以是否存在内购作为触发条件。明确提供但为空的应用描述为 `FAIL`；描述文件缺失或无法识别为 `NOT_VERIFIABLE`。应用描述与内购商品 description、审核备注、README、隐私政策或用户协议应区分，后者不能替代应用描述。

同一商品记录同时存在通用 `id` 和显式 `productId` / `productID` / `product_id` 时，仅显式字段作为商品身份，不能把档位序号重复计入商品数量。例如 `MemoProductTier(id: "1", productId: "com.huvex.memos1", ...)` 只代表一个商品；不要求把 `id` 改名或改变类型名称。该优先关系仅适用于同一记录，不能抑制相邻记录的真实商品。显式商品 ID 为动态表达式时不纳入静态 ID 集合，也不回退到该记录的档位 `id`。注释、字符串和嵌套对象中的同名字段不作为外层记录的身份字段。

商品初始化调用支持 `.init(...)`、`Type.init(...)` 和 `Type(...)`，与真正的 `init` 方法声明区分；简写初始化可从直接所属的显式类型数组推断商品类型。商品引用仅在能关联到完整静态目录时沿用定义证据，交易结果读取与商品定义分开处理；动态商品 ID 不参与一致性和大小写检查，也不单独触发需复核。

商品 ID 必须有商品语义证据；不得仅因普通 `id` 含点号、价格字样或类似商品的命名就计入内购。通知、任务、路由等业务 ID 不参与商品数量、一致性和大小写统计。Swift 字符串插值或拼接不能截取为商品字面量；无法解析的动态 ID 不参与本项静态对比，不截取或猜测其值。具体识别边界见规则参考。

IAP 提交状态默认要求 `submit_for_review: true`。明确为 `false` 或非布尔值时判定 `FAIL`；字段缺失时判定 `NOT_VERIFIABLE`，不得把缺少提交证据自动视为通过。

## StoreKit 2 使用（IAP-010）

采用最简存在性检查，作为 IAP-SUMMARY 的固定子项，不增加顶层清单数量。识别任一明确 StoreKit 2 API 使用即 PASS，允许与旧版 StoreKit 混用；不追踪购买按钮、完整交易流程或方法可达性。

- 通过证据：`Product.products(for:)` 调用，`Transaction.updates` / `currentEntitlements` / `unfinished` / `all` 访问，`Transaction.latest(for:)` 调用，明确为 StoreKit `Product` 对象的 `purchase` 调用，以及 `ProductView` / `StoreView` / `SubscriptionStoreView` 初始化。
- 支持 `StoreKit.` 前缀、换行、空格和自定义封装内的代码。未限定模块名的 API 需有同文件 StoreKit 导入；本地同名类型或变量遮蔽不能作为证据。注释、字符串、普通 `.purchase()`、单独导入或类型声明、`.storekit` 配置和 `AppStore.sync()` 均不能单独通过。
- 完整扫描仅有明确旧版购买实现（如 SKPaymentQueue 提交付款）且无 StoreKit 2 证据为 FAIL；没有明确实现、只有导入/配置、不可读取的第三方封装或扫描不完整且无通过证据时为 NOT_VERIFIABLE。
- 支持 Swift / Objective-C 混合工程中的 Swift 实现，不要求 Objective-C 直接出现 StoreKit 2 API；不推断二进制框架内部版本。

保留文件、行号及 API 摘录，子项参与现有内购汇总。PASS 仅确认存在 StoreKit 2 API 使用，不验证购买成功、发货或完整交易流程。保持 24 项顶层清单及 schema 2.0，无网络请求、构建或运行。

## WKWebView 使用检查（LEGAL-001，简化标准）

只检查工程源码中是否存在 WKWebView 初始化或明确类型声明，以及对该 WebView 的 `load` / `loadRequest` / `loadHTMLString` / `loadFileURL` 调用；存在即为 PASS。支持 Swift、SwiftUI 和 Objective-C（.m/.mm）。

- 不识别按钮入口、协议标题，不追踪导航或协议页面关联，不要求隐私/用户协议各自存在入口。
- 不要求代理、URL 字面量、视图挂载、方法被入口调用或完整控制流证明。
- 注释、说明字符串以及其它类型对象上的同名 load 方法不作为 WKWebView 加载证据。
- 完整扫描无 WKWebView 证据为 FAIL；有 WKWebView 但无法关联加载调用为 NOT_VERIFIABLE；读取不完整且缺少通过证据时为 NOT_VERIFIABLE。
- 不再判断协议外跳、Safari 或多入口混用。工程任意页面的 WKWebView 加载均可满足本项。

不请求协议 URL，不检查部署或真机效果。PASS 仅证明工程存在 WKWebView 加载实现，不证明隐私协议、用户协议已接入，也不证明该方法实际执行。GitHub 更新检查独立保留。报告名称改为“WKWebView 使用（简化）”，保留 LEGAL-001、24 项清单及 schema 2.0，输出工程级证据，不伪造两类协议入口明细。

## A 面有效代码行数（CODE-001）

默认要求 **有效代码行数严格大于 5000**：5000 行不通过，5001 行通过。这是项目自定门槛。按物理行计数，排除空行、纯注释行；代码后带注释只计一行，同一行多条语句只计一行，只有括号、声明或 import 的代码行也计入。字符串中的注释符号不当作注释；多行字符串的非空内容行计入代码行。

只统计 A 面业务源码 `.swift`、`.m`、`.mm`、`.h`、`.c`、`.cc`、`.cpp`、`.hpp`。不统计配置、协议文档、资源文件；排除测试、第三方、B 面、生成代码与构建产物。默认排除名单及边界见规则参考；无法按名称识别的第三方、B 面或生成目录应显式填写 `code_line_excluded_paths`，不要猜测任意目录的业务归属。

默认把传入的正常工程目录作为 A 面源码统计范围，直接执行代码行数检查，不要求额外确认目录归属或提供策略文件。`a_side_source_paths` 未配置或为空数组 `[]` 时均等效于 `["."]`；默认排除规则仍生效，不会把第三方依赖、测试、B 面约定目录、生成代码和构建产物计入。若需限定子目录或文件，可用非空 `a_side_source_paths` 覆盖默认范围。显式路径无效或字段类型错误时报告 `NOT_VERIFIABLE`，不能静默回退到整个工程。

以下策略仅用于需要自定义范围或排除项的工程，普通工程无需配置：

```json
{
  "a_side_source_paths": ["App/Aside"],
  "code_line_excluded_paths": ["App/Aside/ExternalSDK", "App/Aside/GeneratedModels"],
  "code_line_threshold": 5000
}
```

两个路径字段均为相对根目录的精确路径列表，不使用 glob。重叠目录中的同一文件只计一次，不跟随指向根目录外的符号链接。默认工程或显式目录中没有符合条件的源码时按 0 行判 `FAIL`；显式路径无效或读取/解码/词法解析失败时为 `NOT_VERIFIABLE`，部分统计达到阈值也不能判通过。阈值为非负整数，比较关系始终为严格大于。

PDF 完整清单显示状态、有效行数、文件数和门槛。内部证据及显式请求的 JSON/Markdown 保留每个文件的相对路径、总行数、空白行、纯注释行和有效代码行。此检查不要求修改或自动补充目标项目代码。

## 疑似无用代码与批量展开（CODE-002）

完整清单 24 项，schema 2.0。只读源码扫描，与 CODE-001 使用同一 A 面范围、排除规则及有效物理行定义。

采用保守的静态候选规则：检测带明确函数体的 Swift private/fileprivate 函数是否缺少函数体之外的引用。自身递归不作为外部使用；其它位置的同名引用保留该候选，避免借用名字判断“确定无用”。代理、协议实现、override、动态调用、@objc/@IBAction/@IBOutlet、Objective-C 运行时相关实现不据此认定无用。源码字符串、selector、storyboard/配置中的明确名称引用可保留候选，注释不作为引用。

候选函数覆盖的有效物理行取并集，避免嵌套重复计数。疑似占比 = 候选有效行数 / A 面有效行数。此数值只覆盖可识别候选，是估算下界，不等同于整个工程真实无用代码比例；不评价代码业务价值、故意填充或编译器最终删除情况，不修改 CODE-001 的行数结果。

默认建议（工程维护标准，不是 Apple 规则）：达到 10% 且至少 300 行为中优先级 WARN；达到 20% 且至少 1000 行为高优先级 WARN。两个条件均需满足，等于阈值也触发。低于阈值 PASS 仅表示覆盖范围内没有发现过量候选；不证明零无用代码。此项不产生 FAIL。源码不完整、无可分析 Swift 源码或策略无效时为 NOT_VERIFIABLE。

阈值可通过策略配置：`unused_code_warn_ratio: 0.10`、`unused_code_warn_lines: 300`、`unused_code_high_ratio: 0.20`、`unused_code_high_lines: 1000`。比例在 [0, 1] 范围，行数为非负整数，高优先级阈值不得低于普通阈值；布尔值不作为合法数字。

报告包含候选行数、占比、候选数量、覆盖情况和人工复核建议；内部明细及按需 JSON/Markdown 保留路径、行号、结束行和有效行数。Objective-C/C/C++ 方法和动态入口不做“无引用即无用”的推断，覆盖限制须明确展示。

同一 Swift 代码块内，对同一简单变量连续写出至少 100 条静态数据 `.append(...)` 时单独给出 `WARN`，即使初始化函数确实被调用。统计源码中的调用点及其有效物理行，报告候选展开行数和扣除后的参考有效行数。循环中的单个调用点只算一次。展开行与无用函数候选分开呈现，`CODE-001` 的 5000 行门槛继续按原始有效行数判定。

批量展开的识别与计数边界见 [规则参考](references/rules.md#批量静态数据展开)。

## A 面源码文件数（CODE-003）

默认要求源码文件数严格大于 20：20 个 FAIL，21 个 PASS。作为独立顶层项，完整清单为 24 项，schema 2.0 不变。这是项目自定数量要求，不是 Apple 审核标准。

复用 CODE-001 的 A 面范围、源码扩展名及排除规则。只统计具有至少一行有效代码的源码文件；空文件、纯注释文件、图片、storyboard、配置、文档、测试、第三方、B 面及生成文件不计入。同一文件仅计一次，范围重叠不重复计算。

完整扫描文件数 > `source_file_threshold`（默认 20）为 PASS，否则 FAIL；范围无效、文件读取或词法统计不完整时为 NOT_VERIFIABLE，部分文件数达到要求也不能通过。阈值必须为非负整数，布尔值不接受。此项与有效代码总行数独立：CODE-001 未超过 5000 行不会使文件数检查自动失败。

PDF 显示有效源码文件数和要求；按需 JSON/Markdown 保留已计文件路径及有效行数。扫描保持只读，不生成文件凑数量。

## A 面源码重复度（CODE-004）

默认从 `gitlab.shutatech.com/phx/ios/` 下的 `aside`、`aside2`、`aside3`、`aside4`、`aside5` 中选择当前账号可读的仓库，比对其中所有含有效源码的最新分支快照。每次扫描先确认仓库可访问，再复用本地缓存。GitLab 明确拒绝仓库访问或返回项目不可见时跳过该仓库，报告列出实际比对和跳过的仓库。使用 Git 浅拉取和部分克隆，仅缓存目录树和需比对的源码对象；不检出参考项目、不拉完整提交历史、不上传待审源码。识别到同仓库同分支或同仓库同提交时跳过自身。

沿用 A 面范围与源码排除策略，忽略第三方、测试、生成目录、注释及空行。比对连续 5 条有效源码行的规范化片段，片段须有至少 80 字符及 3 条不同的行。重复率为单个参考分支覆盖的待审有效源码去重行数 ÷ 待审有效源码总行数。最高值严格超过 10% 判 FAIL，刚好 10% 可通过。已检查范围外的仓库权限不影响结论。没有可比对分支，或因网络、SSH 认证、源码读取失败导致覆盖不完整且未确认超标时，为 NOT_VERIFIABLE。PDF 展示最高值、分支和覆盖范围，JSON 保留分支提交和候选位置。该规则用于发现字面重复，对逻辑等价、重命名或重写没有完整覆盖。

使用 `--no-compare-gitlab` 时，报告显示本次已关闭比对，该项不参与图标入库判定。默认比对按正常审计结果参与入库判定。对使用非标准目录存放的第三方代码，用 `code_line_excluded_paths` 或 `ignored_paths` 指定路径。

## 闪退与主动退出风险（CRASH-001）

在 `CODE-004` 后默认执行，沿用 `CODE-001` 的 A 面源码范围和排除规则。检查 Swift、Objective-C、Objective-C++、C 和 C++ 源码，不构建或运行应用，不接入监控 SDK，不新增网络请求。

- `FAIL` 表示发现明确终止当前进程的调用。即使 `exit(0)` 位于 `UIAlertAction` 的用户确认回调内，也应报告并建议改为取消、重试或返回安全页面。
- `WARN` 提示核实 Swift 的 `fatalError`、`try!`、`as!`、强制解包或 Objective-C 显式抛异常等风险。复核时应说明哪些输入或路径可能触发。
- 编译条件不明的命中、源码读取不完整或无可扫描源码标为 `NOT_VERIFIABLE`。可确认仅用于调试的代码不计入。
- `PASS` 只表示扫描完整且未命中覆盖的模式。真实闪退需结合对应构建的崩溃日志和复现步骤确认。

同一工程按 `FAIL > WARN > NOT_VERIFIABLE > PASS` 汇总。按需输出的证据保留相对路径、行号和摘录。详见 [规则参考](references/rules.md#闪退与主动退出风险crash-001)。

## 5.6 隐藏功能与展示真实性风险（REVIEW-001）

独立顶层项，完整清单 24 项，schema 2.0 不变。本项依据源码线索提示人工复核，不自动认定 Apple 违规。当前官方隐藏/未披露功能要求见 2.5.19，5.6 关注误导等开发者行为，2.3.1 涉及功能披露和准确描述：[Apple 指南](https://developer.apple.com/app-store/review/guidelines/)。

按可关联的语句、分支和辅助调用识别以下静态风险，避免全文件关键词共现判断：

- 隐藏业务切换：审核/环境条件或远程配置与根页面、窗口、业务路由切换相联；一般登录/引导判断、普通功能开关或仅声明键名不直接认定隐藏业务。审核条件直接关联业务切换时提升 WARN 优先级。
- 演示数据进入业务存储：预置示例记录与业务集合写入、持久化或 upsert/insert 关联。报告提示复核是否明确标识、隔离统计及保护现有数据；默认资料库或 isDemo 字段本身不等于问题，也不全局证明隔离完成。
- 素材回退：用户图片或结果缺失时使用内置素材的实际回退实现，尤其是分享/导出路径；仅声明资源或明确的普通图标占位不判风险，复核素材是否可能冒充用户结果。
- 模拟进度：定时递增进度与完成/后续生成调用关联，提示复核进度是否反映真实工作；普通动画、计时器或真实 exportSession.progress 不单独命中。
- 本地结果冒充在线成功：明确的远程不可用分支返回本地发布成功等组合，提示核对用户提示和实际服务状态；普通离线保存或 success 关键词不单独命中。

注释、说明字符串、B 面规划注释、Base64、WebView、普通默认数值、单个 mock/seed/demo 名称均不足以证明隐藏功能。候选调用或配置无法关联时为 NOT_VERIFIABLE，关联风险为 WARN；完整扫描在支持模式内无风险证据为 PASS，仅表示未命中已覆盖模式。此项不直接输出 FAIL。

Debug 分支必须结合可解析的 Release 构建条件判断；确认 Release 不包含 DEBUG 时排除仅 Debug 的路径。Release 仍定义 DEBUG 时需检查相关逻辑；条件不明保留需复核，不将所有 #if 视为 Debug。Release 中正常执行的演示初始化不受其它 Debug 路由的排除影响。

当前仅覆盖有限的语句/分支、可解析的记录构造/工厂及命名辅助方法，不是完整调用图或业务语义分析；自定义封装、动态资产选择和不支持的条件可能漏检。

保留风险类别、文件、行号、关联证据及复核步骤；无法静态核实网页内容、运行时远程配置、真实统计/提示或发布包时明确说明。只读，不构建、运行、请求业务 URL、解码执行脚本或修改业务工程。不会因本项改变既有 WKWebView、敏感词或内购检查标准。

## 产品真实性与重复风险（REVIEW-002）

在 `REVIEW-001` 之后默认检查，三个子项合并为一条顶层结论。5.6 关联支付、导出、评价和业务结果与页面承诺。4.3(a) 对照不同应用的源码结构、界面文案、商店描述和素材。4.3(b) 核对同类产品的核心任务和可验证的差异。

仅使用目标工程及用户指定的本地材料。若用户提供下列材料，将对应参数传给主扫描器。所有参数均可省略，缺少对照时继续检查可见证据，指出尚无法核实的部分。

- `--peer` 指定另一个有权读取的本地工程，可重复传入。每个工程单独比较，不把不同工程的重合信号相加。
- `--listing` 指定一个同类产品的描述文本，可重复传入。应选择服务相同用户任务的产品。
- `--description` 指定本轮送审描述，替代本项自动发现的描述。
- `--feedback` 指定一份脱敏审核反馈。仅写 4.3 时保留原标注，不推测具体子款，不把历史反馈当作当前违规证据。

本项不自动读取相邻工程或请求网络。它与 `CODE-004` 的 GitLab 比对分别判定。发现有关联的线索标为 `WARN`，资料不足标为 `NOT_VERIFIABLE`。`PASS` 仅表示已覆盖模式未命中。本项不产生 `FAIL`，不参与图标入库判定。核价、清除数据后的照片与已购权益、示例数据标识等需按实际情况人工复测，报告中应区分自动命中和人工观察。详见 [规则参考](references/rules.md#产品真实性与重复风险review-002)。

## Restore 与 LaunchScreen 证据边界

- Restore（IAP-009）检查实际恢复购买代码或操作入口，不因协议、帮助说明或源码中的协议字符串提到 `Restore Purchases` 就判失败。诸如“不提供恢复购买 / does not provide Restore Purchases”只属于说明文案；同一文件或同一行存在真实恢复调用时仍须失败。`AppStore.sync()`、StoreKit 恢复交易调用及明确恢复购买按钮属于功能证据；普通数据备份恢复、交易监听和 `finish()` 不属于恢复购买。
- LaunchScreen（IOS-001）兼容 `PBXFileSystemSynchronizedRootGroup`。配置名称、磁盘文件、同步目录到对应 target 的关联及该 target 的例外名单均可解析，且文件未被排除时，静态判定为 `PASS`。不要求逐文件 `PBXFileReference` 或 Resources 中的 `files` 条目，也不单靠 `objectVersion = 77` 判通过。
- 同步目录必须属于配置所对应的 target；明确排除或无法解析 target、路径、构建变量等证据时不得绕过检查，仅因 pbxproj 的注释或排除名单出现 storyboard 文件名不能判通过。`NOT_VERIFIABLE` 应说明具体缺失的证据。静态通过表示资源接入证据充分，不代表已经构建或验证真机启动画面。

## App 图标相似度（IOS-003）

读取全部可识别的 Xcode 主图标，通过 `https://app-icon-audit.vercel.app` 的 `POST /api/audit/compare` 只读比对共享 R2 图库，提交 128 × 128 RGB 图标、项目目录名和经过 SHA-256 哈希的项目标识，无需分享码。最高分高于 85% 为 FAIL，恰好 85% 时通过且不入库。服务排除同工程入库记录作为参考，另行返回当前图像是否已在库。

完成所有检查后，除补充分析 REVIEW-002 和明确跳过的 CODE-004 外，其余检查没有 FAIL 或 NOT_VERIFIABLE 且所有主图标比对完整、不超过 85% 时，才通过一次 `POST /api/audit/enroll` 提交低于 85% 且未在库的图标，最多 16 个。WARN 不阻止入库。图标分数保留在报告，入库结果区分已在库、已跳过、已确认、被拒绝和待确认。请求超时或无法验证响应时需复核，409 表示参考库变化、索引未更新并需重新比对。详见 [图标检查规则](references/rules.md#app-图标相似度ios-003)。

## 判定约定

- `PASS`：有明确静态证据满足对应规则。
- `FAIL`：有明确证据违反规则、必要入口缺失，或配置文件确定无效。
- `NOT_VERIFIABLE`：文件缺失、代码动态生成/混淆、只靠运行时才能确认，或没有足够证据。
- `WARN`：发现可疑模式但不足以确定违反规则；必须同时给出人工复核建议。

敏感词检查是确定性文本规则：默认按完整 ASCII 单词或完整中文短语匹配，`main`、`paid` 等不会因为包含字母 `ai` 而误报。源码注释会被忽略；远端配置、服务端下发文案、截图文字和运行时拼接内容不在静态扫描范围内。可通过策略中的 `sensitive_terms` 替换默认词库；设置为空 object 可关闭该项。

相册用途动作支持 `export`、`exports`、`exported`、`exporting` 和“导出”；英文按完整词匹配，仍要求资源对象和原有最短长度，不能仅出现 exporter 等名词就通过。

麦克风为项目必需配置，即使未扫描到麦克风 API，也必须提供 NSMicrophoneUsageDescription；缺失时 PERM-001 和 PERM-002 均为 FAIL。配置存在但文案为空、过短或缺少资源对象与用途动作时，PERM-002 为 FAIL。相机、相册、ATT 和 Push 通过 API 证据判断是否需要配置，发现使用时必须能在 Xcode 的 `Info.plist`、`InfoPlist.strings`、Build Settings（`INFOPLIST_KEY_*`）、`.xcconfig` 或 `.entitlements` 中找到对应配置。Push 只检查权限配置：存在值为 `development` / `production` 的有效 `aps-environment` 或启用的 `com.apple.Push` capability 即通过，无需通知用途文案，不因扫描不到 API 而失败。未使用且未配置 Push 时不触发要求；发现 API 但缺少配置时失败。ATT 仅检查 `NSUserTrackingUsageDescription` 配置是否存在以及文案是否合理；配置存在且文案合理即通过，无需发现 ATT 请求调用。ATT-002 只检查文案非空且不是“个性化推荐 / personalized recommendations / personalized content”等通用默认推荐模板；满足即通过。不再要求达到 20 字符或包含追踪、广告、数据对象与用途动作关键词。不得仅因具体用途文案含 personalized ads 就判为默认推荐模板。未使用且未配置 ATT 时不触发要求。不会因为“声明但扫描不到 API”而失败，也不检查文案与产品主题是否匹配、ATT 请求调用、请求时机、系统弹窗、自定义授权按钮或运行时 Push 行为。

`PASS` 不代表 Apple 审核一定通过。尤其是购买成功、隐私同意是否真的阻止发送，以及 iPad 布局，必须在真机或沙盒中复核；权限组本身按本节约定只做静态 API 与 Xcode 配置检查。

## 输出格式

默认 PDF 包含全部顶层检查项。以下 JSON 与 Markdown 约定只适用于用户明确要求这些格式时；内部审计结果仍保留完整证据与子检查。JSON 使用稳定的 `schema_version`、`summary`、`only_failures` 和 `findings` 字段；schema 2.0 默认 `only_failures` 为 `false`，`summary` 固定包含 `PASS`、`FAIL`、`NOT_VERIFIABLE`、`WARN`，`findings` 按规则顺序包含全部检查项。每条 finding 至少包含：

- `id`、`status`、`severity`、`title`
- `expected`、`actual`
- `evidence`：相对项目根目录的路径、行号和摘录；不得输出绝对项目路径
- `manual_check`：需要真机、App Store Connect 或人工确认时提供步骤

Markdown 展示四态汇总、完整检查清单以及每项的期望、实际、证据与人工验证步骤。PDF 为控制篇幅，只展示报告标题和完整检查清单，不展示项目标识、规则版本、统计卡、状态说明、详细检查、聚合子检查、期望、证据或人工复核区块。完整清单仍必须包含规则表中的每个顶层检查项及其状态和结论。所有内购商品配置检查必须聚合为一个“内购项统一检查”结果，不得按商品逐条输出；IAP-001、002、003、005、006、007、008、010 仍在 JSON 与 Markdown 中作为固定子检查全部展示。PERM-001 聚合相机、相册、麦克风和 Push 的配置检查；PERM-002 检查相机、相册、麦克风用途文案，Push 不参与文案判定。ATT-001 与 ATT-002 独立展示，分别只检查配置和文案。

不传 `--format` 时默认只输出 PDF；`--format pdf` 同样只输出 PDF。仅当用户明确要求时使用 `--format all` 输出三种格式，或 `--format both` 输出 Markdown 与 JSON，保留旧接口兼容。PDF 使用延迟加载的 ReportLab 和可嵌入中文字体；缺少依赖或字体时必须在写入报告前明确失败。优先使用 Codex bundled Python；其他环境可安装 `reportlab`，或通过 `IOS_ASIDE_REVIEW_PDF_FONT` 指定 TTF/TTC 字体。

## PDF 技能与依赖准备

- 生成 PDF 前，先检查当前技能目录是否已安装 `pdf` / `pdf:pdf` 技能；已安装则读取并使用，不重复安装。
- 若未安装，使用可用的 `skill-installer` 工作流查找并安装官方 PDF 技能，然后读取其 `SKILL.md`。用户已授权补装所缺 PDF 技能；不要将技能缺失与 Python 包缺失混为一谈。
- 若安装失败或来源无法确认，明确报告具体原因，不声称已经安装或生成成功。
- 按 PDF 技能要求准备运行时和中文字体，生成后核验 A4 页尺寸、全部检查项，并渲染查看文字与表格是否裁切。所有临时渲染和测试产物必须放在被审计项目之外，结束后清理不再需要的中间文件。

## 规则参考

读取 [references/rules.md](references/rules.md) 了解规则 ID、证据要求和静态限制。需要确定性扫描时优先调用 `scripts/audit_ios_a_side.py`，不要重新发明一次性正则检查。

## 只读边界

不得对目标项目运行格式化器、代码生成、迁移、Xcode 自动修复或写入报告。协议检查不发起网络请求，不验证页面部署。扫描器只读取文件，并把报告写到项目外临时目录或用户明确指定的外部目录。


内购一致性及大小写仅检查已解析的静态商品 ID；不因未知动态引用降级，不输出动态 ID 警告。两侧静态 ID 有缺项或可解析价格冲突仍失败；任一侧完全缺少静态商品证据时一致性仍需复核。静态检查通过不表示已验证运行时商品全集。
