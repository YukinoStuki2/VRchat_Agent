# 0.2.0-preview.7 · 连接与权限边界修复预览

基线为 VCC 实际分发的 preview.6，不修改旧版。证书正确/错误、撤权与关闭、预检后取消以及场景结果最小化，分别使用隔离的可执行回归验证。模拟的项目身份、本地点选和编辑器 API 不等于真实 Windows Unity。没有在既有 Avatar 工程内读场景、写文件、截图或保存。无法确认清理时不允许在同一编辑器会话里立即重连；未证明锁定状态可以跨域重载保留。

升级后仍需在目标 Unity 编辑器验收实际启动、连接、本地批准和原私聊回复；不能凭包可安装、SSH 握手或单条成功日志宣称已完成。管理端宿主需单独管理，VCC 升级不会部署或重启它。

## preview.6 · 已分发的历史版本

新增 `agent_scene_receipt(task_id, plan_id)`：仅在原调用方、会话、连接和有效期内查询精确的 `Scenes` 读取清单是否已在 Unity 本地批准。仅支持 `manage_scene/get_active`、`get_hierarchy`，不执行读取、不续权。回执不是执行许可；执行仍须通过本地门。离线测试不代表真实 Unity、Windows、聊天宿主联调或独立审查通过。

以下为前序包的历史说明，不是本候选的审查记录。

# Hermes 优先预览候选：验收状态

本包仅供独立测试工程验收；预览分发不表示已在真实 Unity/ALCOM 或真实模型上验收。
Unity 端为 Windows x64 载荷；Hermes 图片桥目前要求 Linux 主机。

- 当前源码按 source-inputs.json 组装；Windows 运行时来自固定、已核来源的 CRT-free 开发载荷，仅复用字节，不冒称本次重跑 Windows。
- 门 B 三项修复、本轮打包与有限功能清单已按用户单次授权由主 Agent 审查；非独立审查。历史失败和独审服务中断未改写。
- Windows 专项验证已由用户暂缓。Unity 导入、编译/域重载、真实模型图片、跨机接线仍未验证，不能当作可直接投入真实工程的发布版。
- 单文件 C#/Shader 的本地批准、备份/恢复和重载诊断已有实现及局部证据；视觉需要每张预览及修正都经过 Unity 本地确认。
- 原生能力只限已声明的子集；完整组件字段、任意写入/代码执行/发布等未开放入口仍拒绝。已接通与未接通操作以包内原生能力目录及运行时拒绝结果为准。
- 包内 README.md 是保留的来源说明；本文件补充本次状态，不把旧文档或旧测试报告改写为本次验收。

## 外部前置及安全边界

- 不附带 Microsoft CRT DLL/安装器；如缺失 Visual C++ v14 x64 运行库，由用户从微软官方页面手动安装，不静默下载或更改系统 DLL。
- Hermes 插件单独交付，使用正常原生安装扫描，不使用 --force，不自动启用，不更改现用 Hermes 配置。
- 图片桥当前仅支持 Linux pidfd、HTTPS Chat、静态内存 Bearer、已识别原生直连 HTTPX。Responses/Codex OAuth、代理/凭据池或不支持设置拒绝，绝不静默改路或换身份。
- 本地工程插件必须明确信任；这是效果授权边界，不是恶意插件回调沙箱。
- 不自动保存场景、不替用户批准任务、不上传 Avatar、不改 GitHub Release/VPM 源。

## preview.2 依赖分发修复

仅 package.json、README.md 和本状态文件变化，主功能源码/运行时与 preview.1 相同。Coplay 10.2.0 由同源 VPM 自动安装，代码/GUID原样保留；这是分发修复，不是新增 Unity 安装器或新的权限批准。原审查状态仅适用既有功能源码，不冒充本次独审。真实 Unity 编译/导入仍未验证。

# VRChat Agent 0.2.0-preview.3：修复 Unity 启动时的 CS7036

`CandidateDiscoveryJob.cs` 现在兼容 Unity Test Framework 已知的零参、单参、双参测试发现构造函数，不要求降级 Unity、VRChat SDK 或测试框架。Coplay 10.2.0 依赖、运行时、权限和场景文件均不变。已做针对性 C# 编译和回归；未在用户的真实 Windows Unity 工程验收。

关闭 Unity，在 VCC 的项目管理页面更新 `com.yukino.vrchat-agent` 到 `0.2.0-preview.3`（需显示预发行版本），然后重新打开。长期订阅地址：`https://raw.githubusercontent.com/YukinoStuki2/VRchat_Agent/vpm/index.json`。如果之前只订阅了 URL 带 `releases/download/.../index.json` 的固定预览源，添加上述长期地址一次即可；不必卸载旧包或手动替换脚本。

以下如有旧版本说明，仅供查阅；后续更新以上述长期订阅地址为准。

## 0.2.0-preview.4 · 修复资产读取脚本的 CS1061 与 Runtime~ 目录警告

- `CandidateScopedAssets.cs` 引入 Coplay 10.2.0 实际提供 `GetInstanceIDCompat` 的命名空间；保留原方法、权限检查和实例 ID 的兼容行为。
- 不再分发 `Runtime~.meta`。保留 `Runtime~/` 内的启动器、Python 和运行文件，不要手动删除该目录。
- 继续依赖 MCP for Unity 10.2.0；保留 preview.3 的测试发现修复。不修改工程 `Assets/` 下第三方插件，包括 HierarchyDecorator。
- VCC：关闭 Unity，在现有长期源更新 **Yukino VRChat Agent**，然后重新打开工程。本次未在用户的 Windows Unity Editor 中验收。

## 0.2.0-preview.5 · Unity 面板：连接、权限、任务

- 保留原菜单 **Tools → VRChat Agent → 候选权限与清单**。默认先看连接状态，选择 Hermes 或本机 Codex，再明确启动。高级连接参数默认收起。
- 「权限」列出常用读取及可搜索的原生操作目录；「任务」显示需要核对的读取请求，并按材质、单文件、截图分类。停止连接和撤权保持可见。
- 本次只改 Unity 编辑器窗口，不改变任务批准、图片发送确认、备份、连接协议或依赖版本。切换页面和展开说明都不会连接或授权。旧版本保留在同一 VCC 源。
- 未在用户 Windows 编辑器上检查实际显示效果。
