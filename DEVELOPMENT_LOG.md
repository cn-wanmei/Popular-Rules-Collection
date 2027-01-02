# DEVELOPMENT_LOG

## 2027-01-02 巡检与维护记录（Asia/Shanghai）

### 本次核验
- 仓库：`cn-wanmei/Popular-Rules-Collection`；默认分支 `main`。
- 读取的 main HEAD：`35d20ffe5733d15e0ace9db9466d98fc018d4b4b`，2027-01-01T16:13:56Z。
- 最新真实 Source Auto Handoff schedule：run [#53228550795](https://github.com/cn-wanmei/Popular-Rules-Collection/actions/runs/53228550795)，2027-01-02T01:19:02Z，success；实际 job #164835890868 全部步骤 success，artifact #18437596193，ZIP digest `sha256:79492c5268493b101b87b83056bc1c0a51a42e92942c90ae8529c5cfeb60ac59`。
- 下载并解压 artifact，确认 `handoff_status=NO_BINDING_CHANGES`、`changed=false`、`changed_services=[]`、`retired_services=[]`，source_ref 与 phase2_report_ref 均为 `c4564197ddabc37d6e241072fb3acf652742d548`；288 个 review/canary 服务被跳过，无 LKG/registry mutation。
- 最新 ecosystem read model 记录 Source durable seal 创建时间 2026-12-17T00:08:15Z、age_seconds 1,353,935、freshness=stale；Icon identity fresh，Icon frozen=false。

### 问题分级与根因
1. **P0 — Source durable freshness stale**：当前 handoff 虽成功，但只验证并消费旧 Source seal `c4564197ddabc37d6e241072fb3acf652742d548`。Source main 仍为 2026-12-17 commit `b831a352658db45f0ea9a6d67661284b73a116d1`。最新 Source generator run #53121721917 已成功，但其 PR #268 CI #53122285596 为 `action_required` 且 0 jobs，未合并、未触发 Durable Bridge，因此不能刷新 seal。handoff success 只是有效 no-op，不代表 freshness 恢复。
2. **P0 — Final Publish fail-closed**：Publish run #53078803409（2027-01-01T02:55:17Z）job #164363376488 在 `Publish atomically` step 失败。日志中的 `status_consistency_gate_v2` 为 FAIL，唯一错误是 ecosystem observation_status=STALE OBSERVATION，要求刷新 Ecosystem Status；其余 preflight、artifact integrity、Source lineage、distribution、semantic/overlap、P0 Service Production Gate 均 success。该失败是正确 fail-closed，不应绕过。由于底层 Source seal stale，单纯刷新 read model 不能修复根因。
3. **P1 — Handoff cadence 未达标**：最近五个真实 Handoff schedule runs（UTC）：2026-12-31 10:30:27Z #52948403044；18:03:04Z #53013431950；23:25:10Z #53055139582；2027-01-01 03:57:21Z #53085277952；12:31:00Z #53138745364；20:20:37Z #53194210490；2027-01-02 01:19:02Z #53228550795。最新相邻间隔 298.42 分钟；此前间隔也为数小时。尚无 10 个连续 near-15-minute 真实 schedule events。
4. **P0 — 历史 LKG 对账仍未完成**：Issue #321 的逐服务 exact-ref tuple 审计尚未完成；保持现有 LKG，不因 durable PERSISTED 或 handoff no-op 自动替换。

### 安全状态
- 未修改任何生产 binding、LKG、immutable release、Icon pointer。
- Icon production/rollback pointers 仍为 `icon-2026.10.06.full1` / `icon-2026.09.30.clean1`；Collection `config/icon_v6.yaml` 与 Icon `config/release-pointers.yaml` 一致；Icon dist tree 中生产 manifest 存在。
- 不合并 stale-base PR，不跳过 CI/Review，不将 watchdog success 计作 handoff success。

### 当前 PR/CI
- #426 commit-pinned Icon snapshot fallback：base SHA 已落后于当前 main；当前不具备新主干基线验收，且无独立 review。
- #424 bounded ecosystem lock retries：base SHA 已落后；未满足 merge 条件。
- #417 X hierarchy/materialization：base SHA 已落后且 diff 较大；需逐文件重新核验后再决定是否 reapply。
- 本次未将任何 PR 合并；不以历史 green checks 替代 exact-head checks。

### 后续安排
1. 先让 Source 最新生成快照通过 owner PR 正常 CI/review，再验证 Durable Bridge persist + seal + Phase-2 exact ref。
2. 仅在 exact-ref 生命周期、release/provenance/checksum/digest 全部合格时允许小范围 handoff PR。
3. 收集 10 次连续真实 schedule events，按实际 run timestamps 计算 cadence。
4. 逐项完成历史 active LKG exact-ref 审计，保留所有 review/canary/missing/stale LKG。
5. 重新执行正式 Publish，确认 post-merge main workflow、atomic publish、release lock 与生产输出。
