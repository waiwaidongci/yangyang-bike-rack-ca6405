# 盲测选图任务 —— 结论与交付索引

任务原文见会话首条消息；完整实现、可复现实验与证据全部在 [`blindtest/`](blindtest/README.md)。

## 一句话结论

**胜图为「图甲·W39全量对应图」（`map_jia`）**：初盘图乙 6:4 领先，但 5 条晚到别名
证实记录把图乙 4 个点的票作废、图甲 1 个点（library_lane）的票作废后，全名单最不利
情形终盘为 **图甲 3 有效票 : 图乙 2 有效票**，图甲仍严格领先 1 票，满足开班门槛。

并发按台账入账顺序执行：共 **23 条哈希链台账记录**，开出 **5 个班**
（CLS-001/002/003 按图乙原图交接，CLS-004/005 按图甲原图交接，均固化开班时比分快照
与生产规划器计划），**K-04（4:4）、K-06（3:3）在胜图失去领先时被拦停**；
任意 seq 的比分可回读（`blindtest/output/score_readback.jsonl`）。

## 关键证据

- 两个候选图都是真实后端中经 reviewer 批准的 run（门槛 retained_inertia_share ≥ 0.82；
  图甲 0.98957901 / 图乙 0.99261069）：`blindtest/output/api_registration.json`
- 自动生成的完整流水报告：`blindtest/output/run_report.md`
- 机器可读裁决：`blindtest/output/verdict.json`、`blindtest/output/run_summary.json`
- 封存承诺（先封存后揭晓）：`blindtest/output/seal.commitment.json`
- 台账与回读：`blindtest/output/ledger.jsonl`、`score_readback.jsonl`、`ledger_verify.json`（链有效）
- 班次交接工件：`blindtest/output/classes/CLS-001..005.json`（图甲班次计划与真实 API
  `/api/runs/{id}/release/rack-pilot-placements?capacity=6` 返回完全一致）
- 11 个 pytest 全过（并列计票、等权、别名隔离、最不利门槛、哈希链/回读、多线程并发、
  与生产 CA 算法逐位一致、全链路场景）：`blindtest/output/test_results.txt`

## 一键复现（无需数据库/服务）

```bash
cd /workspace/blindtest && bash reproduce.sh
```

对接完整后端（本次证据的产生方式）的步骤见 `blindtest/README.md`「复现」。
