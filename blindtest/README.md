# 街道盲测选图 —— 两张获批对应图的封存、计票、别名核账与开班裁决

本目录是对任务 brief 的完整、可复现实现与执行记录。它**复用仓库自带的 CA 引擎
（`backend/src/domain/algorithm.py`）与点位规划器（`backend/src/domain/handoff.py`）**，
在其上实现 brief 规定的盲测协议：

> 两张获批图按新点车型占比先封存推荐，再揭晓停得最多的架型；各点等权，猜中并列第一
> 也算一票；晚到别名记录若证实某图用该点训练过，只把该图这票记未知、保留对手有效票；
> 全名单按最不利情况仍领先才用胜图开班；别名确认与开班并发按入账先后，胜图失去领先就
> 停开新班，已开班按原图交接，并可回读当时比分。

## 结论（本次确定性执行）

- 初盘（封存后揭晓）：**图乙（W38 邻区图）6 票全中，图甲（W39 全量图）4 票**
  （图甲在 `hall_north`、`studio_row` 按尺寸匹配选了 `standard_loop`，而实际停放最多的是
  `angled_rail`）。
- 6 条晚到别名记录（5 条证实、1 条不构成证实）按到达顺序入账，逐票作废后终盘：
  **图甲 3 有效票（1 票未知、2 未中） vs 图乙 2 有效票（4 票未知、0 未中）**。
- 全名单最不利门槛（作废票对本图零贡献、对手有效票全部保留、要求严格领先）下
  **图甲仍以 3:2 领先 1 票 → 胜图 = 图甲·W39全量对应图**。
- 并发流水共 23 条台账记录、哈希链完整：**开出 5 个班**
  （CLS-001/002/003 按图乙原图交接，开班时比分分别为 4:6、4:6、4:5；
  CLS-004/005 按图甲原图交接，开班时比分 4:3、3:2）；
  **K-04（4:4 并列）与 K-06（3:3 并列）两次开班请求在胜图失去领先时被拦停**。
- 所有班次工件固化了开班时比分快照与生产规划器产出的点位计划；任意台账 seq 的比分可回读
  （`output/score_readback.jsonl` 与 `python -m blindtest.cli scores/readback`）。

## 规则到代码的映射

| Brief 规则 | 实现 | 证据/测试 |
|---|---|---|
| 两张**获批图** | `blindtest/api_bridge.py` 走真实 API：analyst 导入/提交 run（幂等键）→ worker 计算 → reviewer 按 `retained_inertia_share ≥ 0.82` 批准 → 取 release SHA | `output/api_registration.json`（两个 run 均 succeeded/approve，指标与本地拟合逐位一致） |
| 按新点车型占比出推荐 | `camap.match_records` 用各图训练批次拟合的 lift，对 W39 名单的站点尺寸分布打分；排除宽度不足/观察不足/匹配值非正，按生产 `_option_priority` 取每点最优 | `tests/test_rules.py::test_ca_records_match_production_evaluate_exactly`（图甲记录与 `algorithm.evaluate` 完全相等） |
| 先封存再揭晓 | `run.py` 先写 `sealed_recommendations.json` 与承诺哈希、落 `seal` 台账事件，之后才计算并落 `reveal` 事件 | `output/seal.commitment.json`（承诺 SHA `e6bda48f…`，重跑不变）、台账 seq 1/2 |
| 各点等权；并列第一算一票 | `votes.reveal_truth` 取架型总停放数最大值集合；`votes.build_cells` 中封存推荐命中 winner_set 任一即该点 1 票，每图每点至多 1 票 | `test_tie_for_first_counts_as_one_vote`、`test_each_site_equally_weighted` |
| 别名证实 → 仅该图该票未知，对手票保留 | `engine.reduce_state` 的 `alias_record` 分支只改指名 map-site 单元格；`confirms_training=false` 不动账 | `test_alias_voids_only_named_map_cell_and_keeps_opponent_vote`、`test_non_confirming_alias_changes_nothing`；报告第 6 节 |
| 全名单最不利仍领先才开班 | `votes.worst_case_gate` 要求候选有效票严格大于所有对手；每次开班请求在其台账 seq 的状态上判定，终裁再对全名单判定 | `test_worst_case_gate_requires_strict_lead_after_voids`；各班次 `worst_case_gate` 字段、`output/verdict.json` |
| 并发按入账先后 | `ledger.Ledger` 线程锁 + 单调 seq + 逐行 fsync + SHA-256 哈希链；事件以实际 post 顺序入账 | `test_concurrent_posts_get_contiguous_ordered_seqs`、`test_concurrent_feed_processing_serialized_by_ledger` |
| 失去领先停开新班 | `engine.admit_open_request` 在 `tie_no_leader`/`leader_lost:*`/门槛不过时返回 `class_blocked`，不产生班次 | K-04/K-06 被拦停；`test_full_scenario_run_end_to_end` 断言顺序与原因 |
| 已开班按原图交接 | 每个 admitted 请求生成 `output/classes/CLS-xxx.json`，绑定 `map_id`、run 批复信息、输入 SHA、开班时比分快照与 `handoff.plan` 计划；后续别名不改写已有工件 | `test_full_scenario_run_end_to_end` 断言 CLS-001 永久保留 4:6 图乙快照；CLS-004/005 计划与真实 API `rack-pilot-placements?capacity=6` 返回的站点/架型集合完全一致 |
| 回读当时比分 | `engine.build_readback_rows` 重放台账前缀；CLI 可按 seq 查看 | `output/score_readback.jsonl`（23 行）、`python -m blindtest.cli scores` |

## 场景数据（全部确定性，可重放）

- `scenario/blind_roster_w39.json`：仓库自带固定种子（Random(42016)）的 180 行 W39 样本，
  即 README 所述 `haixing-bike-rack-pilot-w39.json`，作为六个新点的盲测名单
  （车型占比 + 揭晓用停放计数同源）。SHA 与 API 种子批次 `279b4655…d82ed7` 一致。
- `scenario/map_yi_w38.json`：图乙的 W38 既往调查批次（`scenario.build_map_b_rows`，
  种子 20260339，同一四架型×五尺寸目录、180 行，关联强度矩阵按“更早调查轮次”做了
  确定性迁移），二维保留惯量 0.99261069（≥0.82，获批）。其中四个点以晚到别名键录入
  （`hall-north-old`、`studio-row-old`、`clinic-back-w38`、`market-west-old`），
  见 `scenario/alias_crosswalk.json`。
- 图甲训练批次就是 W39 名单本身（二维保留惯量 0.98957901，API 种子 run
  `06ddb803-…`，reviewer 已批准）——这正是别名核账要暴露的“用受测点训练过”的来源。
- `scenario/event_feed.json`：13 个按时间到达的并发事件（7 个开班请求 K-01…K-07、
  6 条别名记录 AL-…，时间 08:35–09:15 +08:00）。事件只给原始输入，所有比分与裁决均由
  代码计算，没有硬编码结果。

> 说明：W39 真实聚合计数中六个点的停得最多架型均为唯一第一（无并列）；“并列第一算一票”
> 规则由 `tests/test_rules.py` 的合成并列场景完整覆盖。map 比分在流水里两次出现并列
> （4:4、3:3），用于触发停开与门槛。

## 目录

```
blindtest/
├── run.py                     # 一键流水线：封存→揭晓→并发台账→裁决→报告
├── README.md                  # 本文件
├── blindtest/
│   ├── camap.py               # 复用后端 CA 分解/记录 schema/生产规划器
│   ├── votes.py               # 揭晓、并列计票、unknown、最不利门槛
│   ├── ledger.py               # 线程安全、哈希链、fsync 的 append-only 台账
│   ├── engine.py               # 纯 reducer + 按入账顺序执行 + 开班准入/工件
│   ├── scenario.py             # W39 名单与 W38 图乙批次的确定性生成
│   ├── api_bridge.py           # 真实 FastAPI 全流程注册/批准/发布/ placements
│   └── cli.py                  # verify / readback / scores
├── scenario/                  # 确定性输入与事件流（含元数据、别名对照）
├── tests/test_rules.py         # 11 个测试（规则、并发、与生产算法一致性、全链路）
└── output/                    # 本次执行的全部证据（见下）
    ├── sealed_recommendations.json / seal.commitment.json
    ├── reveal.json / votes.json / verdict.json
    ├── ledger.jsonl / ledger_verify.json / score_readback.jsonl
    ├── api_registration.json  # 两个真实获批 run 的 ID、指标、批复、发布 SHA
    ├── run_summary.json / run_report.md / test_results.txt
    └── classes/CLS-001..005.json
```

## 复现

### A. 仅用领域引擎（不需要数据库/服务，测试同款路径）

```bash
cd /workspace/blindtest
/opt/solo2611/python/bin/python run.py --no-api
/opt/solo2611/python/bin/python -m pytest tests/ -q
```

`run.py --root <dir>` 可把全部生成物写到任意目录（端到端测试即用 `tmp_path`）。

### B. 对接仓库完整后端（本次证据的产生方式）

标准方式是在 `/workspace` 用 `docker compose up -d --build --wait`（API 经网关
18304，演示账号 `analyst`/`reviewer`，密码 `Local-bike-2026!`，`SEED_DEMO=true`
会准备 W39 批次与三个角色）。然后：

```bash
cd /workspace/blindtest
python run.py            # 默认 http://127.0.0.1:18304；幂等键可安全重跑
```

本环境没有 docker 与 root，我用解包的 Debian 官方二进制在用户态起了等价依赖：
PostgreSQL 15.20（`/tmp/srv/extract/.../postgres -p 15432`，库 `lab`）、
Redis 7.0.15（系统多调用二进制以 `redis-server` 名在 16379），并以
`DATABASE_URL=postgresql://lab@127.0.0.1:15432/lab REDIS_URL=redis://127.0.0.1:16379/0
JWT_SECRET=… SEED_DEMO=true DEMO_PASSWORD=Local-bike-2026!` 启动
`backend` 的 uvicorn（18304）与 `src.worker`；另安装了缺失的 `psycopg-pool==3.2.8`。
`output/api_registration.json` 记录了两个 run 的真实状态。

### 回读与核验

```bash
python -m blindtest.cli verify --ledger output/ledger.jsonl      # 哈希链校验
python -m blindtest.cli scores --output output/score_readback.jsonl
python -m blindtest.cli readback --ledger output/ledger.jsonl --seq 12
```

重跑 `run.py` 会清空并重建 `output/` 的派生文件（`api_registration.json` 与后端
Postgres 中的 run 经幂等键复用，不会重复建 run/批复）；封存承诺哈希因输入确定性而保持不变。

## 语义约定（brief 未形式化处的取舍）

1. **“最不利情况”**：别名规则已把证实污染的票强制记为 unknown（不补票、不转移给对手），
   因此候选图的最不利可采纳计票就是“其全部 unknown 单元格零贡献、对手全部有效票保留”
   的当前账；门槛要求**严格领先**（并列不算领先）。`verdict.json` 同时给出
   `optimistic_if_voids_restored` 反事实值仅供对照，不参与决策。
2. **开班判定时点**：每个 `class_open_request` 在其台账 seq 上、且在它之前入账的别名
   均已应用后判定；请求本身不改比分。终裁在全部事件入账后对完整名单再判一次。
3. **停开**：判定失败的请求落 `class_blocked` 且不生成班次；已生成班次是不可变工件，
   后续别名/翻票不回溯修改其原图与快照——即“已开班按原图交接”。
4. **并发顺序**：唯一顺序依据是台账 post 顺序（seq）。线程并发测试验证了锁下 seq 连续、
   哈希链有效、快照与前缀重放一致；正式流水按 `event_feed.json` 的到达时间顺序走同一条
   入账路径。
