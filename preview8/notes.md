# preview.8 G3：发行交接（未发布）

`hermes-preview-0.2.0-preview.8` 是正式发布触发器，不是演练标签。不要用它试跑。G1、G2 已否决，禁止发布或混用。以下是 G3 冻结资产的身份，不是下载可用性、产品独审批准或 Windows 通过的证明。

| 发布资产（仅此两件） | G3 SHA-256 |
|---|---|
| `com.yukino.vrchat-agent-0.2.0-preview.8.zip` | `e97a1944b4c4263c352a777772cfad4308dbaae8f79c5916573a522322e64cbb` |
| `vpm-entry.json` | `ae8c106e072e86f53a33da7e69ce644df43ae76ef09a31f617da4e1075bae66e` |

## 不联网复核冻结件

从**含 G3 冻结输入的工作树根目录**（维护者本地为 `source-g3`）执行。`BASE7` 必须指向缓存的已分发 `.7` ZIP；`TMPDIR` 位于工作树外。使用 Python 3.11+ 和 `zstd`。恢复已有冻结件，不重新 build、不改 overlay、不拿旧代补缺件。

```bash
set -euo pipefail
: "${BASE7:?set the absolute path of the cached distributed .7 ZIP}"
work=$(mktemp -d "${TMPDIR:?}/preview8-g3.XXXXXXXX")
printf '%s  %s\n' 858b4d340d3e7223dc7bef45e0e9164335a34acc1f30ac88d37c8af87174a450 "$BASE7" | sha256sum --strict -c -
printf '%s  %s\n' f106b74e39a0d5d4bf336fc1af45b3def6981c67b2037289f37fafba66ab16e6 preview8/preview.7-to-.8.zst | sha256sum --strict -c -
python3 -IB preview8/prepare.py recover "$BASE7" preview8 "$work/assets"
(cd "$work/assets" && printf '%s  %s\n' \
  e97a1944b4c4263c352a777772cfad4308dbaae8f79c5916573a522322e64cbb com.yukino.vrchat-agent-0.2.0-preview.8.zip \
  ae8c106e072e86f53a33da7e69ce644df43ae76ef09a31f617da4e1075bae66e vpm-entry.json | sha256sum --strict -c -)
```

`recover` 验证成员顺序、属性、字节、变更清单和 VPM 条目；本次 G3 恢复为 13,351 个成员，13 个变更或新增（11 个产品成员、2 个派生元数据成员）。delta 只是构建输入，不是发布资产。新字节必须作为新一代重新审查，不能为放行而更新校验值。

## 谁能放行、何时打 tag

1. 独立复核产品、CI 用例清单及发行工作流，锁定**最终完整提交**（含工作流、测试和冻结输入）与上述双摘要。随后仅在获准后推送 `preview8-connection-diagnostics`；核实该分支 **push** 触发的 `preview8-windows.yml`、同一完整 SHA、唯一成功的 run/attempt。历史成功的 SHA 不算当前分支头。`windows` 必须是 `windows-2022`、恢复步骤及两个测试步骤均运行；`producer` 必须是 `ubuntu-24.04`、原 producer 步骤与 `Verify frozen G3 cross-layer diagnostics and case inventory` 均运行。复核绑定 run/attempt、SHA、资产和逐项用例 ID 的 CI 回执；保留 B1–B6，并核实 G3 对 G2-R1 的回归；缺少、重复、skip 或零用例不能由 job 绿灯替代。Linux 离线演练不替代这两个托管 job。
2. 另行取得发布授权后，由有权维护者把审定的 **40 位 commit SHA** 记录在仓库 Actions 配置变量 `PREVIEW8_APPROVED_SHA`（非密钥，不从候选文件、run 或 tag 自动填充）。未设置或不一致时发布会失败。发布负责人再次核实当前分支头、审定 SHA 和 CI 相同，`.8` 精确 ref、所有同名草稿/公开 release 和原订阅版本均无冲突；排除其他写入者后，**仅由发布负责人创建一次轻量 tag**。不接受 annotated tag，不移动、删除、重建 tag，也不用 rerun 绕过失败。
3. 新 tag 会同时触发只读 `preview8-readback.yml` 和具写能力的 `preview8-prerelease.yml`。前者只重建，不是后者的门禁，也不是公开资产读回。后者的 `verify` job 只读 checkout、执行 `prepare.py recover`；独立 `release` runner 不 checkout、不运行候选代码、不使用上一 job 产物。它从确切提交只读 delta 和 entry，验 `.7` 和 delta 摘要后用系统 `zstd` 解码，并用本页双摘要验两件资产。
4. 写入前和公开前均核对准确的 CI run/attempt、两个 job 平台/必需步骤、当前分支头与精确轻量 tag commit；CI、分支头和 tag 指向的提交均须等于获准 SHA。CI run 的 `updated_at` 和两个 job 的 `completed_at` 均须早于 tag 发布工作流 run 的 `created_at`（服务端秒级，同秒也拒绝），不能等打完 tag 再补绿。这个界限不是轻量 tag 的创建时间；打 tag 前的签核仍由负责人完成。只 POST 新草稿，不覆盖；按新草稿 ID 上传两件，按资产 ID 下载，验精确集合、字节和双摘要，确认同名 release 仍只有本草稿，才 PATCH 为 `prerelease=true`、`make_latest=false`。失败可能留下 tag 或草稿：保留现场，停止并交回负责人。本次运行读取的审批变量是快照。两次检查不能锁住外部并发写入者，也不能证明两次之间无人移动过 ref 或替换过草稿资产。

## 发布后的另一步验收

带 token 的草稿读回不是匿名下载。实际发布后，匿名下载同名两件到空的 `PUBLIC_ASSETS`，核对上述双摘要，并从同一冻结工作树运行 `python3 -IB preview8/prepare.py verify "$BASE7" preview8 "$PUBLIC_ASSETS"`。通过后，只有在另行授权下才向原订阅追加唯一的 `.8` 条目；待规范 URL 可见，再在同一一次性工程跑 `python3 -IB preview8/check_upgrade.py --after-publication "$BASE7" preview8 "$PUBLIC_ASSETS" "$VRC_GET"` 验证 `.7 → .8`。此前不通知用户更新。发布器不写 main、feed 或主机，不变更旧版本、Coplay 10.2.0 或 `.host.2`；离线结果不证明 Unity、现场连接或升级成功。
