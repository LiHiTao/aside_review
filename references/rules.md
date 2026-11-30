# iOS A 面审核规则

扫描器把规则分成确定性检查和运行时/人工检查，并始终输出本文件列出的全部检查项。金币/积分数量不是本 Skill 的检查项：不要求 product ID、reference_name 或 name 展示数量，也不在报告中输出金币/积分数量。内购报告只展示统一汇总结果，不按商品逐条列出。

状态含义：`PASS` 表示存在明确静态证据，或完整扫描未发现禁止模式；`FAIL` 表示确定违反规则或必要入口缺失；`NOT_VERIFIABLE` 表示证据不足、策略关闭或必须依赖真机/App Store Connect；`WARN` 表示发现可疑模式但证据不足。不得为追求二态结果把 `NOT_VERIFIABLE` 强行改成通过或失败。

## A 面代码规模

| ID | 检查 | 判定 |
|---|---|---|
| CODE-001 | A 面有效代码行数 | 完整有效统计 > `code_line_threshold`（默认 5000）为 PASS，<= 门槛为 FAIL；显式路径无效或读取/解析失败为 NOT_VERIFIABLE。 |
| CODE-002 | 疑似无用代码与批量展开 | 无用候选达到 10% 且 300 行为 WARN，20% 且 1000 行为高优先级 WARN；静态数据逐条追加块达到 100 次独立给 WARN。覆盖不足且无预警证据为 NOT_VERIFIABLE。 |
| CODE-003 | A 面源码文件数 | 有效源码文件数严格 > `source_file_threshold`（默认 20）为 PASS，否则 FAIL；范围或统计不完整为 NOT_VERIFIABLE。 |
| CODE-004 | A 面源码重复度 | 启用 GitLab 比对后，任一参考分支覆盖待审源码超过 10% 为 FAIL；可读仓库至少有一个有效参考分支、比对完成且最高不超过 10% 为 PASS；无可比对分支或读取不完整且未确认超标为 NOT_VERIFIABLE。 |

默认统计传入的正常工程根目录，无需确认 A 面归属；`a_side_source_paths` 缺省或为空列表 `[]` 均等效于 `["."]`。非空列表可指定相对根目录的目录/源码文件；无效显式范围不得自动回退。`code_line_excluded_paths` 是相对根目录的精确排除路径（含全部后代）；沿用 `ignored_paths`。路径列表不使用 glob。源码扩展名为 swift/m/mm/h/c/cc/cpp/hpp；配置、资源和文档不计入。

按物理行统计，空白行与纯注释行不计数；代码与行尾注释共存时算一行。括号、声明、import 与多行字符串中的非空内容行均计入。正确识别 Swift 嵌套注释、普通/raw/多行字符串；无法完成词法识别时不得静默使用部分行数。各文件满足总行数 = 空白行 + 纯注释行 + 有效代码行。

默认按目录名忽略（不区分大小写）：`.git`、`Pods`、`Carthage`、`build`、`DerivedData`、`.build`、`xcuserdata`、`node_modules`、`.venv`、`venv`、`swiftshield-output`、`SourcePackages`、`checkouts`、`vendor`、`vendors`、`thirdparty`、`third-party`、`generated`、`generatedsources`、`tests`、`uitests`、`unittests`、`bside`、`b-side`、`b_side`。另外忽略以 `Tests`/`UITests` 结尾的目录，以及文件 stem 以 `Test`/`Tests` 结尾（区分大小写）、以 `test_` 开头或以 `.generated` 结尾（后两者不区分大小写）的源码。不同命名的 B 面、测试、依赖和生成文件通过精确排除路径补充。

默认工程或显式目录没有合格源码时为 0 行失败；同一文件不因重叠路径重复计数。无法按名称识别的 B 面、第三方和生成代码应通过排除路径指定，不根据代码内容猜测归属。PDF 仅显示聚合检查，JSON/Markdown 按需提供文件计数明细。

## 疑似无用代码与批量展开（CODE-002）

完整清单 22 项，schema 2.0。只读源码扫描，与 CODE-001 使用同一 A 面范围、默认排除规则及有效物理行定义。

采用保守的静态候选规则：检测带明确函数体的 Swift private/fileprivate 函数是否缺少函数体之外的引用。自身递归不作为外部使用；其它位置的同名引用保留该候选，避免借用名字判断“确定无用”。代理、协议实现、override、动态调用、@objc/@IBAction/@IBOutlet、Objective-C 运行时相关实现不据此认定无用。源码字符串、selector、storyboard/配置中的明确名称引用可保留候选，注释不作为引用。

候选函数覆盖的有效物理行取并集，避免嵌套重复计数。疑似占比 = 候选有效行数 / A 面有效行数。此数值只覆盖可识别候选，是估算下界，不等同于整个工程真实无用代码比例；不评价代码业务价值、故意填充或编译器最终删除情况，不修改 CODE-001 的行数结果。

默认建议（工程维护标准，不是 Apple 规则）：达到 10% 且至少 300 行为中优先级 WARN；达到 20% 且至少 1000 行为高优先级 WARN。两个条件均需满足，等于阈值也触发。低于阈值 PASS 仅表示覆盖范围内没有发现过量候选；不证明零无用代码。此项不产生 FAIL。源码不完整、无可分析 Swift 源码或策略无效时为 NOT_VERIFIABLE。

阈值可通过策略配置：`unused_code_warn_ratio: 0.10`、`unused_code_warn_lines: 300`、`unused_code_high_ratio: 0.20`、`unused_code_high_lines: 1000`。比例在 [0, 1] 范围，行数为非负整数，高优先级阈值不得低于普通阈值；布尔值不作为合法数字。

报告包含候选行数、占比、候选数量、覆盖情况和人工复核建议；内部明细及按需 JSON/Markdown 保留路径、行号、结束行和有效行数。Objective-C/C/C++ 方法和动态入口不做“无引用即无用”的推断，覆盖限制须明确展示。

### 批量静态数据展开

- 在 Swift 中寻找同一代码块、同一简单变量、连续至少 100 个直接 `.append(...)` 调用点。识别静态字面量及由静态值构成的初始化表达式，支持跨行。与其它语句共用首尾行的调用从连续块剔除。单个循环调用点只计一次，注释、字符串示例及不同作用域的调用不合并。此阈值是经验复核标准。
- 报告块数、调用点数和展开候选有效行数。空白和纯注释行不计，物理行去重。完整范围同时给出“原始有效行数 − 已识别展开候选行数”的参考值。不完整范围保留已识别的块，参考值需复核。明细保留相对路径及起止行。
- 达到阈值独立给 `WARN`，即使私有函数无用代码占比为零。展开行可能承载真实业务数据，与无用函数候选分别统计，不做相加。此项覆盖逐条追加的特定写法，无法判断是否为凑行数，也不覆盖所有大型静态数据表。CODE-001 继续按原始有效行数判断门槛。

## A 面源码文件数（CODE-003）

默认要求源码文件数严格大于 20：20 个 FAIL，21 个 PASS。作为独立顶层项，完整清单为 22 项，schema 2.0 不变。这是项目自定数量要求，不是 Apple 审核标准。

复用 CODE-001 的 A 面范围、源码扩展名及排除规则。只统计具有至少一行有效代码的源码文件；空文件、纯注释文件、图片、storyboard、配置、文档、测试、第三方、B 面及生成文件不计入。同一文件仅计一次，范围重叠不重复计算。

完整扫描文件数 > `source_file_threshold`（默认 20）为 PASS，否则 FAIL；范围无效、文件读取或词法统计不完整时为 NOT_VERIFIABLE，部分文件数达到要求也不能通过。阈值必须为非负整数，布尔值不接受。此项与有效代码总行数独立：CODE-001 未超过 5000 行不会使文件数检查自动失败。

## A 面源码重复度（CODE-004）

通过 `--compare-gitlab` 使用现有 SSH 权限，从 `aside`、`aside2`、`aside3`、`aside4`、`aside5` 中选择当前账号可读的内部仓库，只读比对最新分支快照。每次复查访问权限后再使用用户缓存的 Git 对象。GitLab 明确拒绝仓库访问或返回项目不可见时跳过，并在报告写明比对范围和跳过的仓库。待审项目沿用 CODE-001 的 A 面范围，双方均排除常规第三方、测试、B 面和生成目录，以及 `code_line_excluded_paths` 和 `ignored_paths` 声明的路径。使用 Git 来源跳过同仓库的自身分支或相同提交。

移除注释及空行后，归一化连续空白。连续 5 条有效代码行且归一化总长至少 80 字符、至少 3 条内容不同的窗口参与匹配。每个参考分支独立统计，其命中的待审有效代码行取并集，再除以待审有效代码总行数。多个参考分支的命中不相加。严格高于 10% 判 FAIL，等于 10% 可通过。任一分支已确认超限时优先 FAIL；否则没有可比对分支，或网络故障、SSH 认证失败或源码无法解析造成覆盖不完整时需复核。该口径可识别搬动、改文件名和注释/空白变化，无法全面识别标识符改名和重写。

PDF 显示有效源码文件数和要求；按需 JSON/Markdown 保留已计文件路径及有效行数。扫描保持只读，不生成文件凑数量。

## WKWebView 使用（简化）

| ID | 检查 | 判定 |
|---|---|---|
| LEGAL-001 | WKWebView 使用（简化） | 工程存在 WKWebView 初始化/类型及对应加载调用为 PASS；无 WKWebView 为 FAIL；存在但无法关联加载为 NOT_VERIFIABLE；读取不完整且无通过证据时为 NOT_VERIFIABLE。 |

只检查工程中 WKWebView 的初始化/明确类型及对应 load/loadRequest、loadHTMLString、loadFileURL 调用，支持 Swift/SwiftUI 和 Objective-C。不识别按钮、标题、协议入口或导航，不要求代理、URL 字面量、挂载、方法可达性或完整控制流。工程任意页面的真实加载实现均可满足本项，包括未关联入口的方法；注释、字符串示例和其它类型的同名方法不作为证据。

不检查两类协议分别接入、外部浏览器、Safari、多入口混用或网络部署。PASS 仅证明工程存在 WKWebView 加载实现，不证明协议已接入或方法实际执行。报告保留 22 项、schema 2.0 与 LEGAL-001，使用工程级证据，不输出虚构的两类协议入口。无 LEGAL-002 或协议网络请求记录；GitHub 自动版本检查独立保留。

## 5.6 隐藏功能与展示真实性风险（REVIEW-001）

新增独立顶层项，完整清单 22 项，schema 2.0 不变。本项依据源码线索提示人工复核，不自动认定 Apple 违规。当前官方隐藏/未披露功能要求见 2.5.19，5.6 关注误导等开发者行为，2.3.1 涉及功能披露和准确描述：[Apple 指南](https://developer.apple.com/app-store/review/guidelines/)。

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

## 内购

| ID | 检查 | 失败条件 |
|---|---|---|
| IAP-001 | B 面价格基线 | 可识别的商品价格缺少 0.99、2.99、9.99、19.99、49.99 或 99.99；额外价格允许。 |
| IAP-002 | 代码/JSON 商品一致 | 两侧都有证据时，product ID 或价格映射不一致。只有一侧可识别时标记 `NOT_VERIFIABLE`。 |
| IAP-003 | 提交审核 | `submit_for_review` 默认要求为布尔值 `true`；明确为 `false` 或非布尔值时失败，字段缺失时标记 `NOT_VERIFIABLE`。 |
| IAP-005 | 描述长度 | description 的 Unicode 字符数超过 55；恰好 55 个字符通过。 |
| IAP-006 | product ID 大小写 | product ID 不是全小写。 |
| IAP-007 | 档位价格顺序 | 商品列表原有价格顺序不是递增排列。默认从 0.99 起，依次为 2.99、9.99、19.99、49.99、99.99；额外档位按价格递增，自定义基线沿用策略。不要求名称或 ID 包含序号，缺少序号不影响通过。缺少可解析价格证据时为 `NOT_VERIFIABLE`。 |
| IAP-008 | JSON 可解析性 | IAP 配置 JSON 无法解析；扫描器可用安全的尾逗号容错继续提取，但仍报告原文件无效。 |
| IAP-010 | StoreKit 2 使用 | 任一明确 StoreKit 2 API 用法为 PASS，允许新旧混用；完整扫描仅有明确旧版购买实现为 FAIL；无足够证据为 NOT_VERIFIABLE。 |

同一记录的显式商品字段优先于通用 `id`：`id: "1"` 与 `productId: "com.huvex.memos1"` 共存时只识别后者，避免七档被计为十四档。优先关系严格限制在同一记录，不借用相邻或嵌套记录的字段，不把注释和字符串当作字段；显式字段动态不可解析时不回退档位 `id`，不纳入静态集合。真实额外商品、大写 ID 和仅使用通用 `id` 的商品语义识别仍须保留。

代码侧优先识别显式商品字段 `productID`/`productId`/`product_id`；通用 `id` 只有具备商品配置匹配或明确的局部商品上下文证据时才作为候选，不得只靠含点号、包含 `coin`/`pack` 等词或文件导入 StoreKit 判定。通知、任务和路由等业务 ID 不纳入商品统计；真正额外或含大写字母的商品仍须检查，不能仅白名单过滤 JSON 中已有的 ID。Swift 插值和拼接表达式不得截取成静态商品 ID，动态 ID 不参与静态一致性或大小写判定。JSON 侧识别 `iap_products`、`products`、`in_app_purchases` 等列表中的商品记录。静态检查不声称覆盖动态拼接、字符串混淆或运行时配置。IAP-001、002、003、005、006、007、008、010 在报告中合并成一个 `IAP-SUMMARY` finding，并作为固定子检查全部出现。

## StoreKit 2 使用（IAP-010）

采用最简存在性检查，作为 IAP-SUMMARY 的固定子项，不增加顶层清单数量。识别任一明确 StoreKit 2 API 使用即 PASS，允许与旧版 StoreKit 混用；不追踪购买按钮、完整交易流程或方法可达性。

- 通过证据：`Product.products(for:)` 调用，`Transaction.updates` / `currentEntitlements` / `unfinished` / `all` 访问，`Transaction.latest(for:)` 调用，明确为 StoreKit `Product` 对象的 `purchase` 调用，以及 `ProductView` / `StoreView` / `SubscriptionStoreView` 初始化。
- 支持 `StoreKit.` 前缀、换行、空格和自定义封装内的代码。未限定模块名的 API 需有同文件 StoreKit 导入；本地同名类型或变量遮蔽不能作为证据。注释、字符串、普通 `.purchase()`、单独导入或类型声明、`.storekit` 配置和 `AppStore.sync()` 均不能单独通过。
- 完整扫描仅有明确旧版购买实现（如 SKPaymentQueue 提交付款）且无 StoreKit 2 证据为 FAIL；没有明确实现、只有导入/配置、不可读取的第三方封装或扫描不完整且无通过证据时为 NOT_VERIFIABLE。
- 支持 Swift / Objective-C 混合工程中的 Swift 实现，不要求 Objective-C 直接出现 StoreKit 2 API；不推断二进制框架内部版本。

保留文件、行号及 API 摘录，子项参与现有内购汇总。PASS 仅确认存在 StoreKit 2 API 使用，不验证购买成功、发货或完整交易流程。保持 22 项顶层清单及 schema 2.0，无网络请求、构建或运行。

## A/B 冲突与购买入口

| ID | 检查 | 失败条件 |
|---|---|---|
| AB-001 | 通知代理 | A 面源码实现 `UNUserNotificationCenterDelegate`，或把 `UNUserNotificationCenter.current().delegate` 指向 A 面对象。 |
| IAP-009 | Restore | 检测到实际 `restorePurchases`、`restoreCompletedTransactions`、`AppStore.sync()` 调用/实现，或明确的恢复购买 UI 操作入口。仅协议和帮助说明中的关键词不构成功能证据。 |

协议、帮助文字和嵌入源码的协议字符串（包括明确不提供恢复购买的声明）不得仅因含 `Restore Purchases` 或“恢复购买”判失败。真实调用和按钮仍须检查，不能用同文件或同一行的否定说明屏蔽功能证据。

消费型商品的 `Transaction.updates`、未完成交易处理和 `finish()` 不等于恢复购买，不应误报为 restore。

## 权限、ATT 与 Push

| ID | 检查 | 失败条件 |
|---|---|---|
| PERM-001 | Xcode 权限配置 | 麦克风未配置时直接失败；相机、相册或 Push 检测到 API 使用却缺少配置时失败。相机使用 `NSCameraUsageDescription`，相册使用 `NSPhotoLibraryUsageDescription`/`NSPhotoLibraryAddUsageDescription`，麦克风使用 `NSMicrophoneUsageDescription`，Push 使用 `.entitlements` 中的 `aps-environment` 或已启用的 `com.apple.Push` capability。 |
| PERM-002 | 权限用途文案 | 麦克风用途文案缺失，或已配置的相机、相册、麦克风文案为空、少于默认 20 字符，或未说明资源/数据对象和用途动作。Push 不检查用途文案。 |
| ATT-001 | ATT Xcode 配置 | 发现 ATT API 或追踪标识使用，却没有 `NSUserTrackingUsageDescription` 配置。 |
| ATT-002 | ATT 用途文案 | `NSUserTrackingUsageDescription` 存在但为空，或为“个性化推荐 / personalized recommendations / personalized content”等通用默认推荐模板；其它非空文案通过。 |

麦克风必须提供 NSMicrophoneUsageDescription，未检测到 API 也须检查。缺失时 PERM-001 和 PERM-002 均为 FAIL。这是项目自定检查要求。其它权限通过 API 证据判断是否需要配置；配置存在但扫描不到 API 不会失败。相机、相册和麦克风用途文案检查仅验证文本存在、长度和基本的资源/数据对象与用途动作，不判断文案是否契合产品主题。Push 仅检查权限配置：值为 `development` / `production` 的有效 `aps-environment` 或已启用 `com.apple.Push` capability 存在即通过，不检查通知/提醒用途文案。ATT 仅检查配置和文案；配置存在且文案非空、不是通用默认个性化推荐模板即通过；不检查最小长度、追踪/广告关键词或用途动作，不要求存在 ATT 请求调用。具体用途中的 personalized ads 本身不视为默认推荐模板。

PERM-001 按相机、相册、麦克风和 Push 聚合展示；PERM-002 只判定相机、相册和麦克风文案，Push 不参与文案判定；相机、相册、Push、ATT 未使用且未配置时，相应子检查以 `PASS` 表示未触发配置要求。ATT-001 与 ATT-002 独立展示。

本组规则不检查 ATT 请求调用、请求时机、系统权限弹窗、清除权限后的流程、自定义授权按钮或运行时 Push 行为；这些不属于本 Skill 的静态判定范围。

## AI 数据共享与商店元数据

| ID | 检查 | 失败条件 |
|---|---|---|
| PRIV-001 | AI 数据共享 | 发现第三方 AI endpoint/SDK 与照片、音频、用户资料等个人数据上传证据，但没有隐私政策中的数据类别、接收方和用途，或没有发送前同意证据。 |
| META-001 | 商店元数据购买用途 | 仅检查非空应用描述是否存在；存在即 `PASS`，明确为空为 `FAIL`，文件缺失或无法识别为 `NOT_VERIFIABLE`。无需包含购买方式、积分用途或付费操作，也不要求项目存在内购。商品 description、审核备注、README 和法律文本不能替代应用描述。 |
| META-002 | 免费/价格声明 | 配置表明 App 下载不是免费，但商店元数据宣称 free/免费；只有截图中的文字无法通过静态文本确认时标记 `NOT_VERIFIABLE`。 |
| META-003 | IAP 提交状态 | IAP 配置中存在商品但没有提交审核，通常由 IAP-003 直接报告。 |

META-003 必须复用 IAP-003 的状态和静态证据，避免同一商品提交状态在报告中出现矛盾结论。年龄分级不属于本 Skill 的检查范围。

## 隐私清单文件

| ID | 检查 | 失败条件 |
|---|---|---|
| PRIV-002 | `PrivacyInfo.xcprivacy` | 非忽略目录中存在任意名为 `PrivacyInfo.xcprivacy` 的文件。A 面默认不需要隐私清单文件；报告列出找到的全部相对路径。 |

默认策略 `forbid_privacy_manifest` 为 `true`。仅当项目策略明确允许隐私清单时将其设为 `false`；此时 `PRIV-002` 仍会输出，但状态为 `NOT_VERIFIABLE` 并说明检查已由策略关闭。

## 敏感词

| ID | 检查 | 失败条件 |
|---|---|---|
| SENSITIVE-001 | 敏感词检查 | 源码、配置、权限文案、商店元数据或隐私文本命中默认敏感词，包括 AI/人工智能、Dating/交友、赌博/博彩、色情/成人内容，或命中项目策略中的自定义词库。 |

敏感词检查按类别聚合为一个 finding，不按词语逐条输出。英文词按完整 ASCII 单词匹配，中文按完整短语匹配；源码注释会被忽略，以降低注释说明造成的误报。默认 `AI` 会匹配独立单词和常见 AI 产品名，但不会匹配 `main`、`paid` 等普通单词。用户可在策略 JSON 中使用 `sensitive_terms` 替换默认类别和词语，使用 `{}` 可关闭敏感词扫描；关闭后该项输出 `NOT_VERIFIABLE`。启用词库且完整扫描无命中时输出 `PASS`。静态扫描不能覆盖远端配置、服务端下发文案、图片截图文字或运行时拼接内容，报告中应提示人工复核这些来源。

## LaunchScreen 与名称

| ID | 检查 | 失败条件 |
|---|---|---|
| IOS-001 | LaunchScreen | target 的 Info.plist 或构建设置没有 `UILaunchStoryboardName`，或对应 storyboard 文件缺失。 |
| IOS-002 | App 名称 | 用户可见 `CFBundleDisplayName`、本地化名称或 App Store 名称中的 ASCII 英文字母数量少于 4 或多于 7。 |
| IOS-003 | App 图标相似度 | 任一可识别主图标的最高参考分严格高于 85% 时为 FAIL。完整比对且最高分不超过 85% 为 PASS。全工程没有 FAIL 或 NOT_VERIFIABLE 且全部主图标比对完整后，才批量提交低于 85% 的新图标入库。证据不足时为 NOT_VERIFIABLE。 |

新版 Xcode 文件夹同步工程：解析 `PBXFileSystemSynchronizedRootGroup` 的真实路径、target 的 `fileSystemSynchronizedGroups`、该 target 的构建配置和 `membershipExceptions`。启动配置、磁盘文件、所属 target、同步目录和未排除证据完整即可静态 `PASS`，即使 Resources 的 `files = ()` 为空，且没有逐文件引用。不能仅凭 `objectVersion = 77` 或工程中出现同步目录类型判通过；未关联 target、排除名单命中、路径或配置归属无法解析时保持 `NOT_VERIFIABLE` 并说明原因。同步工程不得回退到文件名字符串匹配，因为排除名单也会包含文件名。静态接入检查不替代实际构建、真机启动与视觉检查。

名称检查默认只统计 `A-Z/a-z`，忽略空格、标点和数字；无法解析构建变量时标记 `NOT_VERIFIABLE`，并列出 `PRODUCT_NAME`/Bundle ID 作为辅助证据。

### App 图标相似度（IOS-003）

按 Xcode 的 `ASSETCATALOG_COMPILER_APPICON_NAME` 定位 `.appiconset`，优先使用默认外观的 iOS 营销图或 1024 像素通用图。存在多个明确配置的主图标时逐一检查。不同配置无法定位时保留需复核，已确认超阈值的匹配仍为 FAIL。

技能使用正式入口 `https://app-icon-audit.vercel.app`。先用 `POST /api/audit/compare` 只读比对网页和钉钉共用的 R2 图库。客户端纠正 EXIF 方向、叠加白底并缩放为 128 × 128 RGB。服务评分比较颜色、边缘和亮暗区域的位置，返回最多 5 个名称、分数及当前图像是否已在本工程名下入库。比对时排除本工程全部已登记图标，其他工程及旧版无归属记录仍作为参考。同一工程内完全相同的缩放图像只比对一次。

发送的 `X-App-Project` 是 SHA-256 项目标识，优先哈希唯一且明确的字面量 Bundle ID，存在多个值或未解析构建变量时改为哈希工程解析后的绝对路径。发送项目目录名作为 `X-App-Name`，不发送原始路径或 Bundle ID。工程迁移后没有稳定字面量 Bundle ID 时，路径标识会变化。

完成所有其他检查和全部图标比对后，全工程没有 FAIL 或 NOT_VERIFIABLE、所有主图标都比对完整且最高分不超过 85% 时，才调用一次 `POST /api/audit/enroll`，按顺序拼接低于 85% 且未入库图标的 RGB 数据，最多 16 个。WARN 不阻止入库。恰好 85% 不入库。任一图标失败或比对不完整时，全批跳过入库。超过批量上限也跳过，保留分数并说明原因。

两个入口均无需凭证。本地解码依赖 Pillow。JSON 明细保留分数、参考名称和入库状态，PDF 展示最高分、参考名称、比对数、入库数及跳过原因。报告区分已在库、已跳过、已确认入库、入库被拒绝和入库结果待确认。服务返回 409 表示参考库变化、索引未更新，需重新比对。已提交的入库请求超时或响应无效时，结果为 NOT_VERIFIABLE，保留已获取分数，不推定已经入库或没有写入。兼容函数 `check_icon` 仍连接原服务的 `/api/audit`，技能扫描统一使用 Vercel 上的两阶段接口。

## 不能静态代替的检查

- StoreKit 沙盒中每个必需 SKU 是否能加载、购买成功、交易验证成功并正确发放。
- iPhone/iPad 上页面是否拥挤、按钮是否可点、内容是否滚动完整。
- App Store Connect 实际价格、截图 OCR 和审核备注。

## 报告格式

- JSON schema 2.0 默认 `only_failures: false`，`summary` 固定包含四种状态，`findings` 按规则顺序输出。
- Markdown 输出四态汇总、完整清单、逐项证据、聚合子检查和人工复核。A4 PDF 只输出报告标题和完整检查清单，不输出项目标识、规则版本、统计卡、状态说明、详细检查、子检查、期望、证据或人工复核区块。
- 默认仅生成 PDF；其它格式只在用户明确要求时使用。`--format pdf` 只生成 `ios-aside-review.pdf`；`--format all` 同时生成 Markdown、JSON 和 PDF；`--format both` 保留 Markdown + JSON。
- PDF 缺少 ReportLab 或可嵌入中文字体时必须在写报告前失败，不留下损坏文件。

### 相册用途兼容

相册权限用途动作包含 export/exports/exported/exporting 和“导出”；英文新增动作使用完整词匹配，资源对象和长度门槛保持不变。

### 1.0.11 商品识别

初始化调用 `.init` / `Type.init` 不作为方法声明跳过。显式类型数组中的简写初始化可沿用元素类型的商品语义；显式 productID 优先规则仍局限同一记录。只有能够关联到完整静态目录的商品引用可消除对应动态不确定性，交易结果读取不当作新的商品定义；1.1.0 起不再因动态 ID 引用触发需复核。


1.1.0 内购检查仅对已解析静态 ID 集合及可解析价格进行对比：任一静态缺项或价格冲突失败，一侧无静态证据则需复核；大小写仅统计已解析 ID。动态 ID 不产生额外检查状态、警告或人工复核提示。
