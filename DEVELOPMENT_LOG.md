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


## 2027-01-02 后续推进补充（Asia/Shanghai 09:50）

### PR 基线重放与清理
- PR #426（旧 base `1d9350f57e89a80b935d78b600d2bf139456aaa9`）已关闭为 superseded；PR #428 从当前 main `35d20ffe5733d15e0ace9db9466d98fc018d4b4b` 重放同一两文件修复。验证 main 的 7 个 intervening commits 仅改 `PUBLISH_STATUS.md` 和 `backup/2027-01-01/**`，与 `scripts/ensure_icon_identity.py`、`tests/test_ensure_icon_identity.py` 无重叠。PR #428 head `aa51305d5834481abdb7974f9af5b3f7b04edc84`，五个 required workflow 已启动，均尚未完成。
- PR #424（旧 base `b114d2b0b004e1c55adfac7d5257d792626f5648`）已关闭为 superseded；PR #429 从当前 main 重放 `.github/workflows/ecosystem-release-lock.yml` 与 `tests/test_ecosystem_release_lock_workflow_retry.py`。对比旧 base 至当前 main 的 14 个 intervening commits，目标文件无重叠。PR #429 head `388a8fcdb35635a13d8fa550141add5433168c46`，创建后尚未观察到新的 PR workflow run，不能声称 CI 已通过。
- PR #427 为本次根目录开发日志文档 PR，Unit Tests run #53231753628 正在执行；PR #427 未合并。
- PR #417 的 head 与 main 比较为 diverged（head ahead 19 / behind 59，merge-base `90eecbf6eb6483b420e3459fa3f11d353ba856c9`），变更规模约 300 files；保留，不关闭，不在本次批量重放。

### 分支清单更新
本轮 GitHub REST branches API 返回 Collection 44 refs（含 main）；main 标记 protected。classic branch protection API 对 main 返回 403 Resource not accessible by integration，故详细 required checks/review 规则不可读。当前可见 open PR branches 必须保留；本轮没有执行 branch deletion。连接器没有真实 delete-branch/delete-ref 写操作，不能模拟删除。


## Branch lifecycle audit — 2027-01-02
- REST branch enumeration: 46 refs; protected refs reported by branch API: main.
- Non-default branch comparison: all unique non-default heads compared to main. Safe-to-delete candidates are listed in `BRANCH_CLEANUP_SAFE_TO_DELETE.json`; all other ahead/diverged/P1/P2/open-PR branches are retained.
- Actual deletions: 0. The connected write API has no delete-branch/delete-ref operation; no update_ref/force-push workaround was used.
- Classic branch protection API returned 403 Resource not accessible by integration; detailed required-review/check rules are unknown. Branch API protected flags are reported separately.


## Branch comparison summary update — 2027-01-02 09:55 Asia/Shanghai
Collection latest refs=47; non-default=46; unique heads: ahead=4, behind=3, diverged=39, no-common-ancestor=0. The new #430 branch is ahead 6/behind 0.


## Historical active LKG exact-ref recheck — 2027-01-02 09:58 Asia/Shanghai

Collection registry blob `20af9dccc6498b3050225e9264812276350f86b0` still has 282 active bindings. Current active exact Source refs are c456 (28), 4452 (1 Taobao), and a878 (253); ref 564899 now belongs only to retired neteaseemail. c456 has 28/28 Phase-2/lifecycle/canary matches (7 production + 21 verified). 4452 Taobao has tuple mismatch, verified=false, blockers `release_state:REVIEW` and `declared_production_without_verified_evidence`. a878 has 247/253 tuple matches; six mismatches (baidunetdisk, doubao, firebase, googlecloud, tencentmeeting, wecom) plus qq Phase-2 unverified; 245 review + 8 canary, no eligible production entries. Full immutable release manifest/provenance/checksum bytes were not re-opened for all 28 c456 entries, so this is partial exact-ref closure, not full issue acceptance. No registry/LKG mutation; preserve all 254 historical LKG entries and keep Issue #321 open.


## Publish freshness root-cause refinement — 2027-01-02 09:58 Asia/Shanghai

The exact Publish failure at #53078803409 was `status_consistency_gate_v2=FAIL`, sole gate error `observation_status=STALE OBSERVATION`; its run-time read model was generated 2027-01-01T03:05:16Z while Source durable seal ref `c4564197ddabc37d6e241072fb3acf652742d548` was already beyond hard freshness SLA. Current main read model generated 2027-01-01T16:13:51Z is also stale against current Collection main: read-model `collection_head=d7aceb5888dc6cc59259fb69dc8e94a11ccd56ef`, current main `35d20ffe5733d15e0ace9db9466d98fc018d4b4b`. Therefore recovery requires both a new qualified Source persist/seal/Phase-2 and a new ecosystem status read against exact current Collection main. The former is not yet available; the latter must be regenerated after relevant merges. No bypass or production mutation.
