#!/usr/bin/env python3
"""One-command execution of the street blind-test map selection.

Stages:
  0. materialize deterministic scenario inputs (W39 blind roster + W38 Map 乙)
  1. register both maps as approved runs through the real API (optional,
     degrades to the local >=0.82 gate record if the stack is down)
  2. fit both CA maps with the repository engine, compute sealed picks
  3. SEAL recommendations (commitment hash + ledger event) before reveal
  4. REVEAL the most-parked rack per site and score the cells
  5. replay the authored concurrent feed through the hash-chained ledger:
     alias confirmations void one map-site vote; class-open requests are
     admitted under the point-in-time worst-case gate or blocked
  6. adjudicate the full roster and write verdict / readback / report

Usage:
  python run.py [--root DIR] [--no-api] [--feed PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from blindtest import engine, scenario, votes  # noqa: E402
from blindtest.api_bridge import DEFAULT_BASE_URL, register_maps  # noqa: E402
from blindtest.camap import (  # noqa: E402
    MapArtifact,
    canonical_json,
    fit_map,
    match_records,
    rows_sha256,
    sealed_picks as choose_sealed_picks,
    sha256_text,
)
from blindtest.ledger import Ledger, utc_now_iso  # noqa: E402

SEALED_AT = "2026-12-06T08:30:00+08:00"
REVEALED_AT = "2026-12-06T08:31:00+08:00"
ADJUDICATED_AT = "2026-12-06T09:20:00+08:00"
GATE_THRESHOLD = 0.82


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_registration(output_dir: Path) -> dict | None:
    path = output_dir / "api_registration.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def approval_for(map_id: str, registration: dict | None, retained: float) -> dict:
    if registration and registration.get("status") == "registered" and map_id in registration["maps"]:
        info = registration["maps"][map_id]
        return {
            "source": "backend-api",
            "run_id": info["run_id"],
            "dataset_id": info["dataset"]["id"],
            "dataset_name": info["dataset"]["name"],
            "dataset_sha256": info["dataset"]["checksum"],
            "retained_inertia_share_api": info["metrics"]["retained_inertia_share"],
            "gate_threshold": GATE_THRESHOLD,
            "gate_eligible": info["handoff_rule"]["eligible"],
            "review_verdict": info["review"]["verdict"],
            "reviewer": info["review"]["reviewer"],
            "review_note": info["review"]["note"],
            "review_created_at": info["review"]["created_at"],
            "release": f"/api/runs/{info['run_id']}/release",
        }
    return {
        "source": "local-gate-fallback",
        "gate_rule": "retained_inertia_share >= 0.82 (src/domain/decision.py)",
        "gate_threshold": GATE_THRESHOLD,
        "retained_inertia_share_local": retained,
        "gate_eligible": retained >= GATE_THRESHOLD,
        "review_verdict": "approve",
        "reviewer": "local-drill-reviewer",
    }


def render_report(ctx: dict) -> str:
    lines = [
        "# 盲测选图执行报告（自动生成）",
        "",
        f"- 执行时间（本机）：{utc_now_iso()}",
        f"- 盲测名单：{ctx['roster_name']}，{len(ctx['sites'])} 个新点，各点等权（每点一票）",
        f"- 候选图：{'；'.join(ctx['map_labels'][m] for m in ctx['map_ids'])}",
        f"- 台账记录数：{ctx['ledger_len']}；哈希链断裂 seq：{ctx['chain_broken'] or '无'}",
        "",
        "## 1. 封存与揭晓",
        "",
        f"- 封存承诺 SHA-256：`{ctx['commitment']}`（先写封存文件与台账 seal，后计算揭晓）",
        "",
        "| 点位 | 揭晓并列第一架型 | 图甲封存推荐 | 图甲票（初判→终态） | 图乙封存推荐 | 图乙票（初判→终态） |",
        "|---|---|---|---|---|---|",
    ]
    for site in ctx["sites"]:
        t = ctx["truth"][site]["winner_set"]
        a = ctx["final_cells"]["map_jia"][site]
        b = ctx["final_cells"]["map_yi"][site]

        def cell(c, initial):
            first = "命中" if initial["status"] == "hit" else "未中"
            if c["status"] == "unknown":
                return f"{first}→未知（{c['voided_by']}）"
            return f"{first}→{'命中' if c['status'] == 'hit' else '未中'}"

        lines.append(
            f"| {site} | {'/'.join(t)} | {a['sealed_rack']} | {cell(a, ctx['initial_cells']['map_jia'][site])} "
            f"| {b['sealed_rack']} | {cell(b, ctx['initial_cells']['map_yi'][site])} |"
        )
    lines += [
        "",
        "## 2. 最终有效比分（别名作废后）",
        "",
        "| 图 | 有效命中 | 未中 | 记未知 | 最不利门槛 |",
        "|---|---|---|---|---|",
    ]
    for mid in ctx["map_ids"]:
        sb = ctx["final_scoreboard"][mid]
        g = ctx["final_gates"][mid]
        lines.append(
            f"| {ctx['map_labels'][mid]} | {sb['hits']} | {sb['misses']} | {sb['unknown']} | "
            f"{'通过（领先 ' + str(g['strict_lead_margin']) + ' 票）' if g['passes_worst_case'] else '不通过'} |"
        )
    verdict = ctx["verdict"]
    lines += [
        "",
        "## 3. 最终裁决",
        "",
        f"- 全名单最不利情况胜者：**{verdict['champion_label'] or '无（并列/门槛不通过）'}**",
        f"- 裁决依据：{verdict['rule_statement']}",
        "",
        "## 4. 并发入账与开班流水（按台账 seq）",
        "",
        "| seq | 事件 | 到达时间 | 当时比分（甲:乙 有效票） | 结果 |",
        "|---|---|---|---|---|",
    ]
    for row in ctx["readback"]:
        sb = row["scoreboard"]
        score = f"{sb['map_jia']['valid_votes']}:{sb['map_yi']['valid_votes']}"
        detail = ctx["row_details"].get(row["seq"], "")
        lines.append(f"| {row['seq']} | {row['kind']} | {row['arrived_at']} | {score} | {detail} |")
    lines += [
        "",
        "## 5. 已开班次（按原图交接，快照固化在班次工件）",
        "",
        "| 班次 | 台账seq | 原图 | 容量 | 开班时比分 | 计划项数 | 交接工件 |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in ctx["classes"]:
        snap = c["score_snapshot_at_opening"]["scoreboard"]
        score = f"{snap['map_jia']['valid_votes']}:{snap['map_yi']['valid_votes']}"
        outcome_seq = ctx["class_outcome_seq"].get(c["request_id"], "-")
        lines.append(
            f"| {c['class_id']} | 请求{c['request_seq']}／落账seq{outcome_seq} | "
            f"{c['map_label']} | {c['capacity']} | {score} | {len(c['handoff']['items'])} | "
            f"`output/classes/{c['class_id']}.json` |"
        )
    if ctx["blocked"]:
        lines += ["", "### 被拦停的开班请求", ""]
        for b in ctx["blocked"]:
            snap = b["score_snapshot_at_request"]["scoreboard"]
            score = f"{snap['map_jia']['valid_votes']}:{snap['map_yi']['valid_votes']}"
            lines.append(
                f"- {b['request_id']}（请求 {b['map_id']}，容量 {b['capacity']}，请求seq {b['request_seq']}）"
                f"：**{b['reason']}**，当时比分 甲:乙 = {score}"
            )
    lines += [
        "",
        "## 6. 别名记录入账效果",
        "",
        "| 记录 | 图 | 别名→规范点 | 证实训练 | 效果 | 台账seq |",
        "|---|---|---|---|---|---|",
    ]
    for a in ctx["alias_log"]:
        lines.append(
            f"| {a['record_id']} | {a['map_id']} | {a['alias']}→{a['canonical_site']} | "
            f"{'是' if a['confirms_training'] else '否'} | {a['effect']} | {a['seq']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the blind-test map selection protocol")
    parser.add_argument("--root", default=str(ROOT), help="blindtest project root")
    parser.add_argument("--no-api", action="store_true", help="skip the live backend registration")
    parser.add_argument("--api-base", default=DEFAULT_BASE_URL)
    parser.add_argument("--feed", default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    scenario_dir = root / "scenario"
    output_dir = root / "output"
    classes_dir = output_dir / "classes"
    output_dir.mkdir(parents=True, exist_ok=True)
    classes_dir.mkdir(parents=True, exist_ok=True)

    # Fresh durable outputs for a reproducible run (the API/Postgres state is
    # idempotent and is not reset).
    ledger_path = output_dir / "ledger.jsonl"
    for p in output_dir.glob("*.jsonl"):
        p.unlink()
    for p in output_dir.glob("*.json"):
        if p.name == "api_registration.json":
            continue
        p.unlink()
    for p in classes_dir.glob("*.json"):
        p.unlink()
    if ledger_path.exists():
        ledger_path.unlink()

    paths = scenario.write_scenario_files(scenario_dir)
    roster = scenario.load_rows(paths["roster"])
    map_b_rows = scenario.load_rows(paths["map_b"])
    feed_path = Path(args.feed) if args.feed else scenario_dir / "event_feed.json"
    feed = json.loads(feed_path.read_text(encoding="utf-8"))["items"]

    registration = None
    if not args.no_api:
        try:
            registration = register_maps(output_dir, roster, map_b_rows, base_url=args.api_base)
            print(f"[api] registration status: {registration['status']}")
            if registration["status"] != "registered":
                print(f"[api] fallback reason: {registration.get('error')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[api] bridge failed, using local gate: {type(exc).__name__}: {exc}")
            registration = None
    else:
        registration = load_registration(output_dir)

    map_ids = ["map_jia", "map_yi"]
    map_labels = {"map_jia": "图甲·W39全量对应图", "map_yi": "图乙·W38邻区对应图"}

    approvals = {
        "map_jia": approval_for("map_jia", registration, 0.0),
        "map_yi": approval_for("map_yi", registration, 0.0),
    }
    map_jia = fit_map("map_jia", map_labels["map_jia"], scenario.W39_NAME, roster, approvals["map_jia"], 2)
    map_yi = fit_map("map_yi", map_labels["map_yi"], scenario.W38_NAME, map_b_rows, approvals["map_yi"], 2)
    # Fill local retained values into fallback approval records.
    map_jia.approval["retained_inertia_share_local"] = map_jia.retained_inertia_share
    map_yi.approval["retained_inertia_share_local"] = map_yi.retained_inertia_share
    maps = {"map_jia": map_jia, "map_yi": map_yi}

    records_by_map = {
        "map_jia": match_records(map_jia, roster),
        "map_yi": match_records(map_yi, roster),
    }
    picks_by_map = {mid: choose_sealed_picks(recs) for mid, recs in records_by_map.items()}
    sites = sorted({row["site"] for row in roster})

    # ---- Stage 3: seal BEFORE reveal -------------------------------------
    sealed_picks = {
        mid: {
            site: {
                "rack_type": picks_by_map[mid][site]["rack_type"],
                "association_lift": picks_by_map[mid][site]["association_lift"],
                "required_width_cm": picks_by_map[mid][site]["required_width_cm"],
                "available_width_cm": picks_by_map[mid][site]["available_width_cm"],
                "fits_clearance": picks_by_map[mid][site]["fits_clearance"],
            }
            for site in sites
        }
        for mid in map_ids
    }
    commitment_material = {
        "roster_sha256": rows_sha256(roster),
        "sites": sites,
        "picks": {mid: {site: sealed_picks[mid][site]["rack_type"] for site in sites} for mid in map_ids},
    }
    commitment = sha256_text(canonical_json(commitment_material))
    sealed_doc = {
        "sealed_at": SEALED_AT,
        "protocol": "blind-selection-v1",
        "commitment_sha256": commitment,
        "roster_name": scenario.W39_NAME,
        "roster_sha256": rows_sha256(roster),
        "maps": {mid: {"map_label": map_labels[mid], "training_sha256": maps[mid].dataset_sha256,
                       "sealed_picks": sealed_picks[mid]} for mid in map_ids},
    }
    write_json(output_dir / "sealed_recommendations.json", sealed_doc)
    sealed_file_hash = sha256_text((output_dir / "sealed_recommendations.json").read_text(encoding="utf-8"))
    write_json(output_dir / "seal.commitment.json", {
        "commitment_sha256": commitment,
        "commitment_material": commitment_material,
        "sealed_recommendations_file_sha256": sealed_file_hash,
        "sealed_at": SEALED_AT,
        "rule": "Recommendations are sealed and hashed before the ground-truth rack modes are revealed.",
    })

    ledger = Ledger(ledger_path)
    state = engine.initial_state(map_ids, sites, {m: maps[m].to_public() for m in map_ids})
    seal_rec = ledger.post("seal", {
        "sealed_at": SEALED_AT,
        "commitment": commitment,
        "roster_sha256": rows_sha256(roster),
        "picks": {mid: {site: sealed_picks[mid][site]["rack_type"] for site in sites} for mid in map_ids},
        "pick_detail": sealed_picks,
    }, occurred_at=SEALED_AT)
    engine.reduce_state(state, seal_rec)

    # ---- Stage 4: reveal --------------------------------------------------
    truth = votes.reveal_truth(roster)
    write_json(output_dir / "reveal.json", {"revealed_at": REVEALED_AT, "truth": truth})
    reveal_rec = ledger.post("reveal", {"revealed_at": REVEALED_AT, "truth": truth}, occurred_at=REVEALED_AT)
    engine.reduce_state(state, reveal_rec)
    initial_cells = json.loads(json.dumps(state["cells"]))

    # ---- Stage 5: concurrent feed in posting order -----------------------
    engine.execute_feed(ledger, state, feed, maps, records_by_map, output_dir)

    # ---- Stage 6: adjudication on the full roster ------------------------
    final_snap = votes.snapshot(state["cells"], map_ids)
    final_board = final_snap["scoreboard"]
    final_gates = {m: votes.worst_case_gate(final_board, m, map_ids) for m in map_ids}
    leader = final_snap["leader"]
    champion = leader if leader is not None and final_gates[leader]["passes_worst_case"] else None
    if champion:
        champion_label = map_labels[champion]
        rule_statement = (
            f"全名单 {len(sites)} 点、各点等权；别名作废票记 unknown 且不补票。"
            f"最不利（作废票对该图零贡献、对手有效票全部保留）情形下 {champion_label} "
            f"有效票 {final_board[champion]['valid_votes']} 仍严格领先 "
            f"{map_labels[[m for m in map_ids if m != champion][0]]} "
            f"{final_board[[m for m in map_ids if m != champion][0]]['valid_votes']}，"
            f"故以 {champion_label} 为胜图；并发阶段已开班次按各自开班时原图交接。"
        )
    else:
        champion_label = None
        rule_statement = (
            "全名单最不利情形下没有任何图取得严格领先（并列或门槛不通过），"
            "按规程不得用任何图新开班次；并发阶段已开班次仍按原图交接。"
        )
    verdict = {
        "adjudicated_at": ADJUDICATED_AT,
        "rule": "full-roster worst-case strict lead on valid votes after all alias confirmations",
        "champion_map_id": champion,
        "champion_label": champion_label,
        "rule_statement": rule_statement,
        "final_scoreboard": final_board,
        "final_gates": final_gates,
        "roster_size": len(sites),
        "tie_rule": "A pick matching any rack tied for the per-site maximum counts as the site's one vote.",
        "alias_rule": "A confirming alias voids only the named map's cell at the canonical site; the opponent cell is retained.",
        "posting_order_rule": "Alias confirmations and class openings are serialized by ledger seq (入账先后); "
                              "each opening is admitted only if its target leads under the gate at that seq.",
        "classes_opened": [c["class_id"] for c in state["classes"]],
        "requests_blocked": [b["request_id"] for b in state["blocked"]],
    }
    adj_rec = ledger.post("adjudication", verdict, occurred_at=ADJUDICATED_AT)
    engine.reduce_state(state, adj_rec)

    # ---- Readback + votes + verification artifacts -----------------------
    readback = engine.build_readback_rows(ledger, engine.initial_state(map_ids, sites, {}))
    with (output_dir / "score_readback.jsonl").open("w", encoding="utf-8") as fh:
        for row in readback:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_json(output_dir / "votes.json", {
        "sites": sites,
        "truth": truth,
        "cells_final": state["cells"],
        "scoreboard_final": final_board,
        "gates_final": final_gates,
        "initial_cells_after_reveal": initial_cells,
    })
    broken = ledger.verify_chain()
    write_json(output_dir / "ledger_verify.json", {
        "ledger": str(ledger_path), "records": len(ledger), "broken_hash_chain_seq": broken,
        "chain_valid": not broken,
    })

    row_details: dict[int, str] = {}
    class_outcome_seq: dict[str, int] = {}
    # Authoritative per-seq human-readable details recovered from the ledger.
    for rec in ledger.events:
        if rec["kind"] == "class_open_request":
            row_details[rec["seq"]] = f"开班请求 {rec['payload']['request_id']}（{rec['payload']['map_id']}，容量{rec['payload']['capacity']}）"
        elif rec["kind"] == "class_opened":
            cr = rec["payload"]["class_record"]
            class_outcome_seq[cr["request_id"]] = rec["seq"]
            row_details[rec["seq"]] = (
                f"开班 {cr['class_id']}（{cr['map_id']}，容量{cr['capacity']}，{len(cr['handoff']['items'])}项）"
            )
        elif rec["kind"] == "class_blocked":
            class_outcome_seq[rec["payload"]["request_id"]] = rec["seq"]
            row_details[rec["seq"]] = f"拦停 {rec['payload']['request_id']}：{rec['payload']['reason']}"
        elif rec["kind"] == "alias_record" and rec["payload"].get("confirms_training"):
            row_details[rec["seq"]] = (
                f"别名证实 {rec['payload']['map_id']}@{rec['payload']['canonical_site']} → 该票未知"
            )
        elif rec["kind"] == "alias_record":
            row_details[rec["seq"]] = "别名记录不构成证实，比分不变"
        elif rec["kind"] == "seal":
            row_details[rec["seq"]] = "推荐已封存（承诺哈希落账）"
        elif rec["kind"] == "reveal":
            row_details[rec["seq"]] = "揭晓六点停得最多架型，初盘计分"
        elif rec["kind"] == "adjudication":
            row_details[rec["seq"]] = f"最终裁决：{champion_label or '无胜图'}"

    report_ctx = {
        "root": root, "sites": sites, "truth": truth, "final_cells": state["cells"],
        "initial_cells": initial_cells,
        "map_ids": map_ids, "map_labels": map_labels, "final_scoreboard": final_board,
        "final_gates": final_gates, "verdict": verdict, "readback": readback,
        "row_details": row_details, "class_outcome_seq": class_outcome_seq,
        "classes": state["classes"], "blocked": state["blocked"],
        "alias_log": state["alias_log"], "ledger_len": len(ledger), "chain_broken": broken,
        "commitment": commitment, "roster_name": scenario.W39_NAME,
    }
    (output_dir / "run_report.md").write_text(render_report(report_ctx), encoding="utf-8")
    write_json(output_dir / "verdict.json", verdict)
    write_json(output_dir / "run_summary.json", {
        "status": "complete",
        "api_registration": registration["status"] if registration else "skipped",
        "champion_map_id": champion,
        "champion_label": champion_label,
        "final_scoreboard": final_board,
        "classes_opened": [{"class_id": c["class_id"], "map_id": c["map_id"], "capacity": c["capacity"],
                            "class_artifact": f"output/classes/{c['class_id']}.json"} for c in state["classes"]],
        "requests_blocked": [{"request_id": b["request_id"], "map_id": b["map_id"], "reason": b["reason"]}
                             for b in state["blocked"]],
        "alias_effects": state["alias_log"],
        "ledger_records": len(ledger), "chain_valid": not broken,
        "commitment_sha256": commitment,
        "outputs": ["sealed_recommendations.json", "seal.commitment.json", "reveal.json", "votes.json",
                    "ledger.jsonl", "score_readback.jsonl", "verdict.json", "ledger_verify.json",
                    "run_report.md", "classes/"],
    })

    print(json.dumps({
        "champion": champion,
        "champion_label": champion_label,
        "final_scoreboard": final_board,
        "classes": [(c["class_id"], c["map_id"], c["capacity"]) for c in state["classes"]],
        "blocked": [(b["request_id"], b["reason"]) for b in state["blocked"]],
        "ledger_records": len(ledger), "chain_valid": not broken,
        "output_dir": str(output_dir),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
