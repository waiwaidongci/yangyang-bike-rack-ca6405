# 盲测选图执行报告（自动生成）

- 执行时间（本机）：2026-12-06T02:26:32.950987+00:00
- 盲测名单：haixing-bike-rack-pilot-w39.json，6 个新点，各点等权（每点一票）
- 候选图：图甲·W39全量对应图；图乙·W38邻区对应图
- 台账记录数：23；哈希链断裂 seq：无

## 1. 封存与揭晓

- 封存承诺 SHA-256：`e6bda48f1c9fffee87343e6664c71091bb9b00558f9ff6729e8cddf4fa6284c2`（先写封存文件与台账 seal，后计算揭晓）

| 点位 | 揭晓并列第一架型 | 图甲封存推荐 | 图甲票（初判→终态） | 图乙封存推荐 | 图乙票（初判→终态） |
|---|---|---|---|---|---|
| clinic_back | compact_post | compact_post | 命中→命中 | compact_post | 命中→未知（AL-W38-C03） |
| hall_north | angled_rail | standard_loop | 未中→未中 | angled_rail | 命中→未知（AL-W38-H01） |
| library_lane | compact_post | compact_post | 命中→未知（AL-W39-L04） | compact_post | 命中→命中 |
| market_west | cargo_bay | cargo_bay | 命中→命中 | cargo_bay | 命中→未知（AL-W38-M05） |
| plaza_edge | cargo_bay | cargo_bay | 命中→命中 | cargo_bay | 命中→命中 |
| studio_row | angled_rail | standard_loop | 未中→未中 | angled_rail | 命中→未知（AL-W38-S02） |

## 2. 最终有效比分（别名作废后）

| 图 | 有效命中 | 未中 | 记未知 | 最不利门槛 |
|---|---|---|---|---|
| 图甲·W39全量对应图 | 3 | 2 | 1 | 通过（领先 1 票） |
| 图乙·W38邻区对应图 | 2 | 0 | 4 | 不通过 |

## 3. 最终裁决

- 全名单最不利情况胜者：**图甲·W39全量对应图**
- 裁决依据：全名单 6 点、各点等权；别名作废票记 unknown 且不补票。最不利（作废票对该图零贡献、对手有效票全部保留）情形下 图甲·W39全量对应图 有效票 3 仍严格领先 图乙·W38邻区对应图 2，故以 图甲·W39全量对应图 为胜图；并发阶段已开班次按各自开班时原图交接。

## 4. 并发入账与开班流水（按台账 seq）

| seq | 事件 | 到达时间 | 当时比分（甲:乙 有效票） | 结果 |
|---|---|---|---|---|
| 1 | seal | 2026-12-06T08:30:00+08:00 | 0:0 | 推荐已封存（承诺哈希落账） |
| 2 | reveal | 2026-12-06T08:31:00+08:00 | 4:6 | 揭晓六点停得最多架型，初盘计分 |
| 3 | class_open_request | 2026-12-06T08:35:00+08:00 | 4:6 | 开班请求 K-01（map_yi，容量6） |
| 4 | class_opened | 2026-12-06T02:26:32.939531+00:00 | 4:6 | 开班 CLS-001（map_yi，容量6，6项） |
| 5 | class_open_request | 2026-12-06T08:37:00+08:00 | 4:6 | 开班请求 K-02（map_yi，容量4） |
| 6 | class_opened | 2026-12-06T02:26:32.940824+00:00 | 4:6 | 开班 CLS-002（map_yi，容量4，4项） |
| 7 | alias_record | 2026-12-06T08:41:00+08:00 | 4:5 | 别名证实 map_yi@hall_north → 该票未知 |
| 8 | class_open_request | 2026-12-06T08:43:00+08:00 | 4:5 | 开班请求 K-03（map_yi，容量6） |
| 9 | class_opened | 2026-12-06T02:26:32.942298+00:00 | 4:5 | 开班 CLS-003（map_yi，容量6，6项） |
| 10 | alias_record | 2026-12-06T08:47:00+08:00 | 4:4 | 别名证实 map_yi@studio_row → 该票未知 |
| 11 | class_open_request | 2026-12-06T08:49:00+08:00 | 4:4 | 开班请求 K-04（map_yi，容量6） |
| 12 | class_blocked | 2026-12-06T02:26:32.943603+00:00 | 4:4 | 拦停 K-04：tie_no_leader |
| 13 | alias_record | 2026-12-06T08:53:00+08:00 | 4:3 | 别名证实 map_yi@clinic_back → 该票未知 |
| 14 | class_open_request | 2026-12-06T08:55:00+08:00 | 4:3 | 开班请求 K-05（map_jia，容量6） |
| 15 | class_opened | 2026-12-06T02:26:32.945138+00:00 | 4:3 | 开班 CLS-004（map_jia，容量6，6项） |
| 16 | alias_record | 2026-12-06T09:00:00+08:00 | 3:3 | 别名证实 map_jia@library_lane → 该票未知 |
| 17 | class_open_request | 2026-12-06T09:02:00+08:00 | 3:3 | 开班请求 K-06（map_jia，容量6） |
| 18 | class_blocked | 2026-12-06T02:26:32.946404+00:00 | 3:3 | 拦停 K-06：tie_no_leader |
| 19 | alias_record | 2026-12-06T09:06:00+08:00 | 3:2 | 别名证实 map_yi@market_west → 该票未知 |
| 20 | alias_record | 2026-12-06T09:10:00+08:00 | 3:2 | 别名记录不构成证实，比分不变 |
| 21 | class_open_request | 2026-12-06T09:15:00+08:00 | 3:2 | 开班请求 K-07（map_jia，容量6） |
| 22 | class_opened | 2026-12-06T02:26:32.948590+00:00 | 3:2 | 开班 CLS-005（map_jia，容量6，6项） |
| 23 | adjudication | 2026-12-06T09:20:00+08:00 | 3:2 | 最终裁决：图甲·W39全量对应图 |

## 5. 已开班次（按原图交接，快照固化在班次工件）

| 班次 | 台账seq | 原图 | 容量 | 开班时比分 | 计划项数 | 交接工件 |
|---|---|---|---|---|---|---|
| CLS-001 | 请求3／落账seq4 | 图乙·W38邻区对应图 | 6 | 4:6 | 6 | `output/classes/CLS-001.json` |
| CLS-002 | 请求5／落账seq6 | 图乙·W38邻区对应图 | 4 | 4:6 | 4 | `output/classes/CLS-002.json` |
| CLS-003 | 请求8／落账seq9 | 图乙·W38邻区对应图 | 6 | 4:5 | 6 | `output/classes/CLS-003.json` |
| CLS-004 | 请求14／落账seq15 | 图甲·W39全量对应图 | 6 | 4:3 | 6 | `output/classes/CLS-004.json` |
| CLS-005 | 请求21／落账seq22 | 图甲·W39全量对应图 | 6 | 3:2 | 6 | `output/classes/CLS-005.json` |

### 被拦停的开班请求

- K-04（请求 map_yi，容量 6，请求seq 11）：**tie_no_leader**，当时比分 甲:乙 = 4:4
- K-06（请求 map_jia，容量 6，请求seq 17）：**tie_no_leader**，当时比分 甲:乙 = 3:3

## 6. 别名记录入账效果

| 记录 | 图 | 别名→规范点 | 证实训练 | 效果 | 台账seq |
|---|---|---|---|---|---|
| AL-W38-H01 | map_yi | hall-north-old→hall_north | 是 | cell map_yi@hall_north hit -> unknown | 7 |
| AL-W38-S02 | map_yi | studio-row-old→studio_row | 是 | cell map_yi@studio_row hit -> unknown | 10 |
| AL-W38-C03 | map_yi | clinic-back-w38→clinic_back | 是 | cell map_yi@clinic_back hit -> unknown | 13 |
| AL-W39-L04 | map_jia | lib-lane-03→library_lane | 是 | cell map_jia@library_lane hit -> unknown | 16 |
| AL-W38-M05 | map_yi | market-west-old→market_west | 是 | cell map_yi@market_west hit -> unknown | 19 |
| AL-X-UNVERIFIED-06 | map_jia | market-west-claim→market_west | 否 | record_does_not_confirm_training_no_change | 20 |
