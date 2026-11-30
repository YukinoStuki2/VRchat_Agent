# VRChat Agent 0.2.0-preview.7 · 本地加密连接和关闭修复

更新仍用原 VCC 订阅，包名 `com.yukino.vrchat-agent`，固定依赖 Coplay 10.2.0。菜单位置不变。新版在每次连接的 TLS 流上核对本轮证书，匹配后才发凭据；没有要求导入系统证书或填写 API key。点击停止先撤权；不能确认清理时，面板不会把状态写成已可重连。

指定私聊的场景请求仍须在 Unity 本地批准。工作站侧对这种读取仅返回场景名、最多五个顶层对象名（保留原顺序），不附场景路径、对象 ID 或组件清单。此限制针对指定的场景读取结果，不表示连接握手、状态或待批清单没有协议元数据。普通 MCP 读取保留各自的授权及返回契约。

本包不是 Hermes 宿主更新器，不会替人批准、改动现有工程或开启图片传输。验收范围见 `CANDIDATE_STATUS.md`；以下为旧版说明。

## 0.2.0-preview.5 · Unity 面板：连接、权限、任务

- 保留原菜单 **Tools → VRChat Agent → 候选权限与清单**。默认先看连接状态，选择 Hermes 或本机 Codex，再明确启动。高级连接参数默认收起。
- 「权限」列出常用读取及可搜索的原生操作目录；「任务」显示需要核对的读取请求，并按材质、单文件、截图分类。停止连接和撤权保持可见。
- 本次只改 Unity 编辑器窗口，不改变任务批准、图片发送确认、备份、连接协议或依赖版本。切换页面和展开说明都不会连接或授权。旧版本保留在同一 VCC 源。
- 未在用户 Windows 编辑器上检查实际显示效果。

---

## 0.2.0-preview.4 · 修复资产读取脚本的 CS1061 与 Runtime~ 目录警告

- `CandidateScopedAssets.cs` 引入 Coplay 10.2.0 实际提供 `GetInstanceIDCompat` 的命名空间；保留原方法、权限检查和实例 ID 的兼容行为。
- 不再分发 `Runtime~.meta`。保留 `Runtime~/` 内的启动器、Python 和运行文件，不要手动删除该目录。
- 继续依赖 MCP for Unity 10.2.0；保留 preview.3 的测试发现修复。不修改工程 `Assets/` 下第三方插件，包括 HierarchyDecorator。
- VCC：关闭 Unity，在现有长期源更新 **Yukino VRChat Agent**，然后重新打开工程。本次未在用户的 Windows Unity Editor 中验收。

---

# VRChat Agent 0.2.0-preview.3：修复 Unity 启动时的 CS7036

`CandidateDiscoveryJob.cs` 现在兼容 Unity Test Framework 已知的零参、单参、双参测试发现构造函数，不要求降级 Unity、VRChat SDK 或测试框架。Coplay 10.2.0 依赖、运行时、权限和场景文件均不变。已做针对性 C# 编译和回归；未在用户的真实 Windows Unity 工程验收。

关闭 Unity，在 VCC 的项目管理页面更新 `com.yukino.vrchat-agent` 到 `0.2.0-preview.3`（需显示预发行版本），然后重新打开。长期订阅地址：`https://raw.githubusercontent.com/YukinoStuki2/VRchat_Agent/vpm/index.json`。如果之前只订阅了 URL 带 `releases/download/.../index.json` 的固定预览源，添加上述长期地址一次即可；不必卸载旧包或手动替换脚本。

以下如有旧版本说明，仅供查阅；后续更新以上述长期订阅地址为准。

---

# Hermes 优先预览：Coplay 自动依赖修正版

包 `com.yukino.vrchat-agent@0.2.0-preview.2`。此版本只修复 ALCOM/VPM 首次安装缺少 Coplay 的分发问题，不改变 Agent 功能源码、运行时或 Hermes 插件。仍是独立工程验收用预览，不是稳定发行；既有功能审查为主审非独审，Windows 专项暂缓，真实 Unity/模型尚未验收。

## 添加修正版预览源

在 ALCOM 软件包仓库页面添加：

`https://github.com/YukinoStuki2/VRchat_Agent/releases/download/hermes-preview-0.2.0-preview.2/index.json`

仓库名：**Yukino VRChat Agent — Hermes 预览（自动依赖）**。它与旧预览源 ID 不同，可以并存；旧地址固定在 preview.1，不会自己出现本次修复。开启“显示预发行软件包”。

## 新工程安装／缺依赖报错修复

1. 使用独立 Windows x64 测试工程或自己已备份的副本；保留当前受支持的 Unity/VRChat SDK，不升级整套工程。本包声明 Unity 2022.3。
2. 关闭 Unity。在 ALCOM 安装本包 **0.2.0-preview.2**；已装 preview.1 的测试工程直接更新，不必卸载模型或清空 Library。
3. 安装确认清单应同时包含 **MCP for Unity 10.2.0**。确认后 ALCOM 自动下载并安装依赖，再打开 Unity。不需要手动添加 Coplay Git URL，不需要为这条依赖安装本机 Git。
4. 如果清单没有 Coplay 或下载失败，先停留在 ALCOM 解决，不要带着不完整安装继续开工程。该方案不是隐藏依赖错误：它在 Unity 启动前实际补齐包。
5. Unity 自带模块、Newtonsoft JSON **3.0.2** 和 Test Framework **1.1.31** 仍由 Unity UPM 解析，需能访问对应包源。版本冲突先停下核对，不盲目升级／降级。
6. 重新打开 Unity，先检查 Console 和 **Tools → VRChat Agent → 候选权限与清单**。不清除错误、不自动保存场景，先不要启用写入。

## 已有 Coplay 的工程：先看安装变更清单

- 本依赖固定为 **10.2.0**，不会自动追随上游最新版。保留上游包 ID、代码和 `.meta` GUID；不是另造一个重名程序集。
- Git／磁盘／手动嵌入安装不等于 VPM 已管理。已有这些安装，或使用其他 Coplay 版本／自改内容的工程，**不要直接确认迁移或替换**；先记录版本、来源、备份并核对。本修复优先支持原本没有 Coplay 的新工程。
- 尤其 Git 引用仍存在时，VPM 的同名嵌入包会优先于它被 Unity 使用；不是“两份都加载”，也不是旧 Git 设置已删除。不要把清单不变当作有效代码版本不变。
- 不混装旧 `com.yukino.vrchat-readonly-mcp`、`com.yukino.vrchat-managed-editing`、`com.yukino.vrchat-agent-launcher`；本候选不删除它们。

## 范围与前置

- 本次没有新增 Unity 后台安装器、自动重试安装、自动连接或默认编辑权限。Coplay 10.2.0 上游自身的 Editor 初始化行为原样保留，不能把我们的权限门当作上游插件的全局沙箱。不要另开 Coplay 的直接 AI 控制通道来绕过本地权限。
- Windows 仍需微软官方 Visual C++ v14 **x64** 运行库：<https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist>。由本人安装，本包不附带系统 DLL／安装器。
- Hermes 插件仍为本 Release 附带的 `vrchat-agent-hermes-0.2.0-preview.1.zip`，字节与前版相同，不由 ALCOM 安装到服务器。遵循内含 INSTALL.md 正常扫描安装、默认关闭；本次不改现用 Hermes。
- 图片出口仍限 Linux pidfd＋HTTPS Chat＋静态内存 Bearer＋已识别原生直连 HTTPX；不支持的代理、凭据池、Responses/Codex OAuth 等保持拒绝。真实模型调用另行确认。
- 新工程依赖安装、版本锁及文件完整性用官方 vrc-get 实际验证；这不等于 Windows ALCOM GUI、Unity 编译／重载或真实模型验收。

## Coplay 来源和许可证

Coplay 源码固定于上游 v10.2.0 对应提交：

`30d22075093d1d35dfb0091c1c7550e9ad948577`

来源：<https://github.com/CoplayDev/unity-mcp/tree/30d22075093d1d35dfb0091c1c7550e9ad948577/MCPForUnity>

这是 Yukino 为依赖安装制作的 **非官方 VPM 分发**，不冒称上游发布或背书。原始包文件除 `package.json` 分发字段外均保持字节不变；包内新增上游 MIT LICENSE 和分发说明，保留原作者信息及 GUID。`coplay-provenance.json` 记录来源归档、原始和分发成员摘要；`SHA256SUMS.json` 记录 Release 资产摘要。

## 卸载与未验收项

先本地停止连接、关闭 Unity，再由 ALCOM 查看并确认移除计划。Coplay 是依赖包，ALCOM/VPM 可能随主包清理不再使用的依赖；已有独立用途的工程必须先检查计划。不会自动恢复已修改 Avatar、删除备份或保存场景。

只新增独立分支、标签和非 latest 预览 Release。旧源、旧版本、main 不变。真实 Unity 首次导入、编译和窗口仍需操作者实测，不将包管理器成功当作完整产品验收。

---
## Historical source README (preserved; current install instructions above)

# VRChat Agent 未发布候选源码

此目录不是可安装成品，不要直接添加到真实Unity工程。完整实现、客户端接线、独立审查、运行时分发及集中验收尚未完成。

目标布局：Editor为候选程序集；OwnedTransport子目录的asmref仅将独立传输类型加入固定Coplay程序集；Runtime~包含受控sidecar源码与SDK修订，不交给Unity importer编译。打开窗口/导入本包不会启动服务或授予任务权限。

固定Coplay来源： https://github.com/CoplayDev/unity-mcp/tree/30d22075093d1d35dfb0091c1c7550e9ad948577 ，包版本10.2.0。这里不自动安装或更新它，不升级Unity/VRChat SDK，不移除旧包或工程文件。

已提供固定便携Python的构建及验真流程，但完整安装包尚未发布；入口不会启动时联网安装依赖；账号、令牌、JWT私钥不写文件。停止/撤权不自动回退用户资产。真实Unity/Mono的导入、窗口和生命周期尚未验收。


## Windows 前置运行库

Windows x64 候选要求预先安装微软官方 **Visual C++ v14 Redistributable（x64，当前受支持版本）**。
下载与安装说明：https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist
由用户从微软官方页面手动安装；本包不附带安装器，不自动下载、不静默安装，也不修改已有系统运行库。

构建时先校验固定 Python 归档内 `vcruntime140.dll`、`vcruntime140_1.dll` 的原始哈希，
再仅从本次新建的运行时副本排除它们；保留 Python 与第三方依赖许可正文。
最终完整载荷再次拒绝这两种 DLL，避免依赖安装把它们带回。
因此本包不是完全免前置条件的便携发行。系统缺少兼容的 x64 运行库时，Python 启动或探测可能失败；
应先按官方说明安装，再手动重试连接，不会回退到系统 Python 或自行补装 DLL。
这只解决所列 DLL 的随包分发边界，不代表其他依赖许可、真实 Unity 或完整产品已获批准。

## 原生能力目录

客户端调用 `agent_catalog(offset=0, limit=12)` 后使用返回的 `next_offset` 逐页读取；目录来自固定版本的随包源码，运行时核验来源摘要。目录不访问Unity、不创建任务或授予权限。中文名称、原始工具/action与尚未接通的状态均保留，不能把“目录可见”解释为“操作已允许”。

本地面板的“展开原生操作目录”显示同一目录。已接通的只读操作复用真实能力开关；未接通操作保持灰色且拒绝，不提供假开关。当前通用只读覆盖仍不完整。

## 任务重载与重新绑定

同一连接内短暂停顿仍使用“暂停/继续”，保持原计划及到期时间。编译重载、断线或停止后旧授权失效，不自动连接、不自动继续写入。

已经成功复制/修改的材质候选会保留本次Editor会话内的任务记录；记录只包含任务范围和最后核验的证据，不包含凭据、活动授权或可跨重载使用的Undo对象。退出Editor即清除；失败的修改不作为可恢复成功点。

重连后重新启用所需的本地操作开关，让客户端以原任务ID提交同一原件/候选和引用范围的新清单（不要再复制已存在候选）。面板显示历史记录与新的认证主体/会话；点击“核验记录并重新批准此绑定”。系统重新检查候选、原件、依赖、引用和当前连接，任一变化则拒绝，保留现场。旧步骤不会重放；新文件/引用不借旧记录扩大权限。读取任务直接重新提交清单并审批，不继承旧读授权。

记录摘要仅作一致性检查，不是签名或真人身份凭据。重载后的明确撤回不复用已失效的Undo对象；不会为恢复而覆盖用户后改内容。当前自动测试包含内核外的C#门控和Unity API替身、Linux原生客户端，仍需真实Editor验收。

## 单个既有 C#/Shader 文件（候选路径，尚待实机验收）

`script_prepare / script_execute / script_status / script_stop` 只管理一个既有 `Assets/` 下的 `.cs` 或 `.shader`，不创建源码、开放远程批准/恢复/执行，也不保存场景。Unity 本地需认可当前工程插件，分别开启单文件写入与导入/编译效果，再批准精确任务。插件认可不是回调沙箱；源码改动可能触发 Unity 自动导入及插件回调。

每次写入先在非编译目录 `UserSettings/VRChatAgent/ScriptBackups/` 保留原始字节和持久事务。写入回读不等于编译成功。 写入结果日志损坏的警告与恢复结果分开记录；有效恢复结果必须独立匹配不可变准备记录，原损坏文件保留。编译观察区分写入后字节与恢复后字节，标注源码及 `.meta` 摘要并保留原失败；该摘要是预期输入关联，不是编译器对实际输入的证明。面板可对记录中的单文件明确发起导入；C# 编译回执按本次项目编译观察，Shader 诊断不承诺所有变体都已验证。失败/停止/断线/重载不自动回退，备份不自动删除。明确恢复只接受精确 postimage 和未变 `.meta`，不会覆盖用户后改；恢复后导入仍需独立本地点击。

编译重载后只保留任务线索及回执，不恢复旧开关、插件信任或授权。重新连接后，在 Unity 重新认可当前工程插件、开启所需能力，由客户端重新提交同任务ID和同文件的新清单。面板分别显示原任务线索与当前认证客户端；点击“核验历史并批准续接任务”重新核验持久记录、备份、源码和 `.meta`，成功才授予新清单。不会延续旧批准、重放旧写入、自动导入或自动编译；有并发变化则停止并保留现场。该脚本路径不参加读取/材质的一次性自动重载授权交接。

## 本地 Codex 开发入口（未做真实Editor验收）

在权限面板勾选本轮Codex，填写官方原生 `codex.exe` 绝对路径（当前验真版本 `0.159.2`，不接受npm的.cmd包装器）。门控连接成功后才启动独立可见控制台；导入/打开窗口不会启动。关闭控制台会结束本轮连接，若同时启用Hermes也会一起关闭。

客户端采用独立临时CODEX_HOME，不导入现用auth.json/配置；登录由用户在该原生控制台完成。`ephemeral`登录保存、禁用历史持久化/插件及受控MCP目录通过CLI覆盖固定；启动不附带提示，不自动发起模型轮次。关闭后账号不保留，重新启动需单独登录。本轮bearer只通过新进程环境交付且从原生终端的默认子环境排除，不写argv/配置/日志；公开证书可写私有临时目录。原生终端不属于MCP硬隔离，仍必须遵守项目AGENTS.md。自定义CA是附加信任，不宣称独占pin。

停止先撤销Unity任务权限，再结束本轮客户端/Job并清理临时profile，最后结束运行时；缺少客户端清理回执不算成功。进程崩溃时Job负责后代退出，但非秘密配置目录的崩溃后磁盘清理不冒称已保证。此入口仍需Windows原生Codex、Unity UI与用户登录完整验收；开发fixture不代替上述验收。

## 受限核心API元数据（本地测试，待实机验收）

`unity_reflect/get_type|get_member|search`复用固定上游读取/格式化方法，
`Editor/ScopedReflection/`是VRchat_Agent自己的独立命名附加类型，asmref加入固定Coplay程序集。
不覆盖已安装的Coplay文件，不修改全局UnityTypeResolver、Hermes源码或安全扫描器。
变换来源、输入hash、固定类型名单见该目录`PROVENANCE.json`，许可证正文一同保留。

必须本地勾选具体操作并批准`ApiMetadata`。仅查询`unity-engine-core-v1`集合：
Object、Component、GameObject、Transform、Animator、RuntimeAnimatorController、AnimationClip、
Material、Shader、SkinnedMeshRenderer、Vector3、Quaternion、Color，均为UnityEngine命名空间。
`class_name`接受集合成员的精确全名或短名；`member_name`为规范标识符，
`search`须显式`scope=unity`及非空规范`query`。拒绝程序集限定名、泛型语法和额外参数。
不读取对象实时值、不调用getter/方法、不查询项目/插件类型，不进行扩展方法发现。

返回`candidate_scope`明确标识类型集合以及`all_loaded_types=false`、
`extension_methods_included=false`。范围外类型/成员的`found=false`仅指本候选范围内没有结果，
绝不证明该API在整个工程/Unity中不存在；空扩展方法列表也不表示工程没有扩展方法。
原生读取主体保留，但通用上游反射入口仍被候选门控拒绝。
本地.NET回调对照测试和Unity API替身不替代真实Unity/Mono、UI和不同SDK/插件组合验收。

## 三类实时效果读取：默认关闭的候选入口

已接入资产`manage_asset/search,get_info`、Prefab `manage_prefabs/get_info,get_hierarchy`和非缓存测试发现`get_tests`（精确`EditMode`/`PlayMode`）。这不是纯只读或插件沙箱：加载/清理与发现可能触发工程插件回调，无法保证阻止内部未知回调，也不能承诺观察全部作用。

本地顺序为：核对当前工程并两步确认信任其插件 → 单独打开对应效果开关和具体操作能力 → 客户端提交含effects的精确任务清单 → 本地核对并批准。任何一步都不代替其他步骤，MCP没有认可插件/批准任务接口。连接、打开窗口或查看目录均不会自动授予这些权限。

- 资产：目标`AssetReads/Assets/...`；effect为`asset_load_callbacks`版本1。预览必须显式关闭；search明确页码/页大小，返回是实时页面而非快照。禁止刷新/全工程无效目录回退/写分支。
- Prefab：目标`PrefabReads/Assets/*.prefab`；info要求资产effect；hierarchy还需`prefab_contents_callbacks`版本1。仅卸载本次创建的临时内容，不保存或打开Stage。
- 发现：目标`TestDiscovery/EditMode`或`TestDiscovery/PlayMode`；effect为`test_discovery_callbacks`版本1。不启动测试、不维护作业、不抢焦点；有迭代/结果预算和30秒观测期限，但不能强停阻塞中的插件回调。
- 停止先撤销信任及任务，不自动回退作用；观察到连接/包/程序集库存变化要求重新本地核对，库存摘要不是执行代码证明。清理不确定会保留Editor会话拒绝标记，重连/新门控/重新勾选不能擦除它；界面不提供重置绕过。

当前发现附加源码固定于Unity Test Framework 1.1.31，候选显式声明依赖和Editor程序集引用；不宣称已兼容其他版本，也不自动修改真实工程来解决依赖冲突。真实Unity/Mono编译、域重载、UI、平台和VPM安装验收仍是交付前门槛。

### 单文件诊断历史

共享写租约或编辑器忙导致的无效果拒绝保留原编译观察，拒绝原因不会被成功观察覆盖。诊断独立于活计划，以事务、阶段、源码和meta摘要严格关联；同阶段重新导入及重载后恢复保留首次失败。最多128个事务、每个写入/恢复两阶段，容量满时先拒绝新效果，不自动删除备份或恢复权限。重载后仍需新插件信任、重新prepare及本地批准；这些摘要是预期输入关联，并非编译器输入证明。SessionState仅限本次Editor会话，不承诺退出后的编译诊断持久化，磁盘备份保持原策略。
