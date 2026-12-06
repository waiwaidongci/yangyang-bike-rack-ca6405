"""Rule tests for the blind-test map selection protocol."""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from blindtest import engine, scenario, votes  # noqa: E402
from blindtest.camap import fit_map, match_records, sealed_picks  # noqa: E402
from blindtest.ledger import Ledger  # noqa: E402

FEED = json.loads((ROOT / "scenario" / "event_feed.json").read_text(encoding="utf-8"))["items"]
SITES = ["alpha_point", "beta_point"]


def _rows_for_truth():
    """Two sites: alpha has a genuine two-way tie for most parked rack."""
    return [
        # alpha_point: compact_post and angled_rail both 100; standard_loop 40
        {"id": "a1", "site": "alpha_point", "rack_type": "compact_post", "bike_size": "compact",
         "survey": "weekday", "visits": 100, "available_width_cm": 200},
        {"id": "a2", "site": "alpha_point", "rack_type": "angled_rail", "bike_size": "standard",
         "survey": "weekday", "visits": 100, "available_width_cm": 200},
        {"id": "a3", "site": "alpha_point", "rack_type": "standard_loop", "bike_size": "standard",
         "survey": "weekday", "visits": 40, "available_width_cm": 200},
        # beta_point: cargo_bay unique top
        {"id": "b1", "site": "beta_point", "rack_type": "cargo_bay", "bike_size": "wide_cargo",
         "survey": "weekday", "visits": 80, "available_width_cm": 230},
        {"id": "b2", "site": "beta_point", "rack_type": "compact_post", "bike_size": "folding",
         "survey": "weekday", "visits": 10, "available_width_cm": 200},
    ]


def test_tie_for_first_counts_as_one_vote():
    rows = _rows_for_truth()
    truth = votes.reveal_truth(rows)
    assert truth["alpha_point"]["winner_set"] == ["angled_rail", "compact_post"]
    assert truth["beta_point"]["winner_set"] == ["cargo_bay"]

    picks = {
        "map_x": {
            "alpha_point": {"rack_type": "angled_rail"},   # one of the tied firsts
            "beta_point": {"rack_type": "cargo_bay"},
        },
        "map_y": {
            "alpha_point": {"rack_type": "compact_post"},  # the other tied first
            "beta_point": {"rack_type": "compact_post"},   # wrong at beta
        },
        "map_z": {
            "alpha_point": {"rack_type": "standard_loop"},  # third place, no vote
            "beta_point": {"rack_type": "cargo_bay"},
        },
    }
    cells = votes.build_cells(["map_x", "map_y", "map_z"], SITES, picks, truth)
    board = votes.tally(cells, ["map_x", "map_y", "map_z"])
    # Equal site weight: each site contributes at most one vote per map.
    assert board["map_x"]["hits"] == 2
    assert board["map_y"]["hits"] == 1
    assert board["map_z"]["hits"] == 1
    assert cells["map_x"]["alpha_point"]["status"] == votes.HIT
    assert cells["map_z"]["alpha_point"]["status"] == votes.MISS


def test_each_site_equally_weighted():
    truth = {s: {"winner_set": ["r1"]} for s in ["p1", "p2", "p3", "p4", "p5", "p6"]}
    picks = {"m": {s: {"rack_type": "r1" if i % 2 == 0 else "r2"} for i, s in enumerate(truth)}}
    cells = votes.build_cells(["m"], list(truth), picks, truth)
    board = votes.tally(cells, ["m"])
    assert board["m"]["hits"] == 3  # three sites guessed correctly, not visit-weighted


def _state_with_two_maps():
    rows = _rows_for_truth()
    truth = votes.reveal_truth(rows)
    picks = {
        "map_a": {"alpha_point": {"rack_type": "compact_post"}, "beta_point": {"rack_type": "cargo_bay"}},
        "map_b": {"alpha_point": {"rack_type": "angled_rail"}, "beta_point": {"rack_type": "cargo_bay"}},
    }
    state = engine.initial_state(["map_a", "map_b"], SITES, {})
    state["truth"] = truth
    state["picks"] = picks
    state["cells"] = votes.build_cells(["map_a", "map_b"], SITES, picks, truth)
    return state


def test_alias_voids_only_named_map_cell_and_keeps_opponent_vote():
    state = _state_with_two_maps()
    assert votes.tally(state["cells"], ["map_a", "map_b"])["map_a"]["hits"] == 2
    assert votes.tally(state["cells"], ["map_a", "map_b"])["map_b"]["hits"] == 2

    ledger = Ledger()
    rec = ledger.post("alias_record", {
        "record_id": "AL-1", "map_id": "map_a", "alias": "compact-old",
        "canonical_site": "alpha_point", "confirms_training": True, "evidence": "proven",
    })
    engine.reduce_state(state, rec)

    a_cell = state["cells"]["map_a"]["alpha_point"]
    b_cell = state["cells"]["map_b"]["alpha_point"]
    assert a_cell["status"] == votes.UNKNOWN
    assert a_cell["voided_by"] == "AL-1"
    assert b_cell["status"] == votes.HIT and b_cell["voided_by"] is None  # opponent valid vote retained
    board = votes.tally(state["cells"], ["map_a", "map_b"])
    assert board["map_a"] == {"hits": 1, "misses": 0, "unknown": 1, "valid_votes": 1}
    assert board["map_b"]["valid_votes"] == 2


def test_non_confirming_alias_changes_nothing():
    state = _state_with_two_maps()
    ledger = Ledger()
    rec = ledger.post("alias_record", {
        "record_id": "AL-X", "map_id": "map_a", "alias": "??",
        "canonical_site": "alpha_point", "confirms_training": False, "evidence": "unverified",
    })
    engine.reduce_state(state, rec)
    assert state["cells"]["map_a"]["alpha_point"]["status"] == votes.HIT
    assert state["alias_log"][0]["applied"] is False
    assert votes.tally(state["cells"], ["map_a", "map_b"])["map_a"]["hits"] == 2


def test_worst_case_gate_requires_strict_lead_after_voids():
    board = {
        "w": {"hits": 4, "misses": 0, "unknown": 2, "valid_votes": 4},
        "o": {"hits": 3, "misses": 3, "unknown": 0, "valid_votes": 3},
    }
    assert votes.worst_case_gate(board, "w", ["w", "o"])["passes_worst_case"] is True
    board["w"]["valid_votes"] = 2  # two more of w's hits voided
    board["w"]["hits"] = 2
    gate = votes.worst_case_gate(board, "w", ["w", "o"])
    assert gate["passes_worst_case"] is False
    assert votes.robust_leader(board, ["w", "o"]) == "o"
    tie = {"w": {"valid_votes": 3}, "o": {"valid_votes": 3}}
    assert votes.robust_leader(tie, ["w", "o"]) is None


def test_ledger_chain_and_point_in_time_readback():
    state = _state_with_two_maps()
    ledger = Ledger()
    r1 = ledger.post("alias_record", {"record_id": "A1", "map_id": "map_a", "alias": "x",
                                      "canonical_site": "alpha_point", "confirms_training": True})
    engine.reduce_state(state, r1)
    r2 = ledger.post("alias_record", {"record_id": "A2", "map_id": "map_b", "alias": "y",
                                      "canonical_site": "beta_point", "confirms_training": True})
    engine.reduce_state(state, r2)
    assert ledger.verify_chain() == []
    assert [e["seq"] for e in ledger.events] == [1, 2]

    # Replaying the prefix through the reducer applies the alias voids.
    replayed = ledger.readback(engine.reduce_state, _state_with_two_maps(), 1)
    assert replayed["cells"]["map_a"]["alpha_point"]["status"] == votes.UNKNOWN
    assert replayed["cells"]["map_b"]["alpha_point"]["status"] == votes.HIT

    # Tampering with a payload breaks the hash chain at that seq.
    ledger.events[0]["payload"]["record_id"] = "TAMPERED"
    assert ledger.verify_chain() == [1]


def test_concurrent_posts_get_contiguous_ordered_seqs(tmp_path):
    ledger = Ledger(tmp_path / "concurrent.jsonl")
    errors = []

    def post_many(start: int):
        try:
            for i in range(start, start + 50):
                ledger.post("tick", {"i": i})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=post_many, args=(k * 50,)) for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    seqs = [r["seq"] for r in ledger.events]
    assert sorted(seqs) == list(range(1, 201)) and len(set(seqs)) == 200
    assert ledger.verify_chain() == []
    lines = (tmp_path / "concurrent.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 200


def test_ca_records_match_production_evaluate_exactly():
    roster = scenario.w39_roster_rows()
    art = fit_map("map_jia", "A", scenario.W39_NAME, roster, {"source": "test"}, 2)
    records = match_records(art, roster)
    from src.domain.contract import Parameters
    from src.domain import algorithm

    ref = algorithm.evaluate(roster, Parameters(dimensions=2))["records"]
    assert records == ref
    picks = sealed_picks(records)
    assert {s: picks[s]["rack_type"] for s in sorted(picks)} == {
        "clinic_back": "compact_post",
        "hall_north": "standard_loop",
        "library_lane": "compact_post",
        "market_west": "cargo_bay",
        "plaza_edge": "cargo_bay",
        "studio_row": "standard_loop",
    }


def test_event_feed_is_ordered_and_well_formed():
    ids = [i.get("request_id") or i["record_id"] for i in FEED]
    assert len(ids) == len(set(ids))
    times = [i["arrived_at"] for i in FEED]
    assert times == sorted(times)
    assert sum(1 for i in FEED if i["kind"] == "open") == 7
    assert sum(1 for i in FEED if i["kind"] == "alias") == 6


def test_full_scenario_run_end_to_end(tmp_path, monkeypatch):
    import run as run_module

    feed = ROOT / "scenario" / "event_feed.json"
    monkeypatch.setattr(sys, "argv", ["run.py", "--root", str(tmp_path), "--no-api", "--feed", str(feed)])
    rc = run_module.main()
    assert rc == 0

    out = tmp_path / "output"
    summary = json.loads((out / "run_summary.json").read_text(encoding="utf-8"))
    verdict = json.loads((out / "verdict.json").read_text(encoding="utf-8"))
    verify = json.loads((out / "ledger_verify.json").read_text(encoding="utf-8"))

    assert verify["chain_valid"] is True
    assert verdict["champion_map_id"] == "map_jia"
    assert verdict["final_scoreboard"]["map_jia"]["valid_votes"] == 3
    assert verdict["final_scoreboard"]["map_yi"]["valid_votes"] == 2

    opened = summary["classes_opened"]
    assert [(c["class_id"], c["map_id"]) for c in opened] == [
        ("CLS-001", "map_yi"), ("CLS-002", "map_yi"), ("CLS-003", "map_yi"),
        ("CLS-004", "map_jia"), ("CLS-005", "map_jia"),
    ]
    assert [(b["request_id"], b["reason"]) for b in summary["requests_blocked"]] == [
        ("K-04", "tie_no_leader"),
        ("K-06", "tie_no_leader"),
    ]

    # Already-opened classes keep their original map and opening-time score snapshot.
    cls1 = json.loads((out / "classes" / "CLS-001.json").read_text(encoding="utf-8"))
    assert cls1["map_id"] == "map_yi"
    assert cls1["score_snapshot_at_opening"]["scoreboard"] == {
        "map_jia": {"hits": 4, "misses": 2, "unknown": 0, "valid_votes": 4},
        "map_yi": {"hits": 6, "misses": 0, "unknown": 0, "valid_votes": 6},
    }
    assert len(cls1["handoff"]["items"]) == 6  # capacity 6 -> one rack per site

    cls2 = json.loads((out / "classes" / "CLS-002.json").read_text(encoding="utf-8"))
    assert cls2["capacity"] == 4 and len(cls2["handoff"]["items"]) == 4

    cls5 = json.loads((out / "classes" / "CLS-005.json").read_text(encoding="utf-8"))
    assert cls5["map_id"] == "map_jia"
    assert cls5["score_snapshot_at_opening"]["scoreboard"]["map_jia"]["valid_votes"] == 3
    assert cls5["score_snapshot_at_opening"]["scoreboard"]["map_yi"]["valid_votes"] == 2

    # Point-in-time readback file has one row per ledger record and is consistent.
    rb_lines = (out / "score_readback.jsonl").read_text(encoding="utf-8").strip().splitlines()
    ledger_lines = (out / "ledger.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(rb_lines) == len(ledger_lines)
    # Readback at seq 12 (K-04 blocked outcome): score is the 4:4 tie after
    # the two Map 乙 alias voids; the row kind is the blocked outcome.
    snap12 = json.loads(rb_lines[11])
    assert snap12["seq"] == 12
    assert snap12["kind"] == "class_blocked"
    assert snap12["scoreboard"]["map_jia"]["valid_votes"] == 4
    assert snap12["scoreboard"]["map_yi"]["valid_votes"] == 4

    # Final readback row (adjudication) carries the 3:2 final score.
    snap_last = json.loads(rb_lines[-1])
    assert snap_last["kind"] == "adjudication"
    assert snap_last["scoreboard"]["map_jia"]["valid_votes"] == 3
    assert snap_last["scoreboard"]["map_yi"]["valid_votes"] == 2

    # Seal commitment exists and sealed file predates reveal content ordering.
    commitment = json.loads((out / "seal.commitment.json").read_text(encoding="utf-8"))
    assert len(commitment["commitment_sha256"]) == 64
    sealed = json.loads((out / "sealed_recommendations.json").read_text(encoding="utf-8"))
    assert sealed["maps"]["map_jia"]["sealed_picks"]["hall_north"]["rack_type"] == "standard_loop"
    assert sealed["maps"]["map_yi"]["sealed_picks"]["hall_north"]["rack_type"] == "angled_rail"


def test_concurrent_feed_processing_serialized_by_ledger(tmp_path):
    """Alias + open events submitted from threads; ledger posting order arbitrates."""
    roster = scenario.load_rows(ROOT / "scenario" / "blind_roster_w39.json")
    map_b_rows = scenario.load_rows(ROOT / "scenario" / "map_yi_w38.json")
    approval = {"source": "test", "verdict": "approve"}
    map_jia = fit_map("map_jia", "图甲", scenario.W39_NAME, roster, approval, 2)
    map_yi = fit_map("map_yi", "图乙", scenario.W38_NAME, map_b_rows, approval, 2)
    maps = {"map_jia": map_jia, "map_yi": map_yi}
    records = {m: match_records(a, roster) for m, a in maps.items()}
    picks = {m: sealed_picks(recs) for m, recs in records.items()}
    sites = sorted({r["site"] for r in roster})
    truth = votes.reveal_truth(roster)

    ledger = Ledger(tmp_path / "concurrent-feed.jsonl")
    state = engine.initial_state(["map_jia", "map_yi"], sites, {})
    seal_rec = ledger.post("seal", {"picks": {m: {s: picks[m][s]["rack_type"] for s in sites}
                                              for m in maps}})
    engine.reduce_state(state, seal_rec)
    reveal_rec = ledger.post("reveal", {"truth": truth})
    engine.reduce_state(state, reveal_rec)

    processing_lock = threading.Lock()

    def process(item):
        # Posting + reduction + admission are serialized together, exactly the
        # "按入账先后" arbitration the protocol requires.
        with processing_lock:
            if item["kind"] == "alias":
                rec = ledger.post("alias_record", {
                    "record_id": item["record_id"], "map_id": item["map_id"],
                    "alias": item["alias"], "canonical_site": item["canonical_site"],
                    "confirms_training": item.get("confirms_training", False),
                })
                engine.reduce_state(state, rec)
            else:
                req = {"request_id": item["request_id"], "map_id": item["map_id"],
                       "capacity": int(item["capacity"])}
                req_rec = ledger.post("class_open_request", req)
                engine.reduce_state(state, req_rec)
                kind, outcome = engine.admit_open_request(
                    state, req, maps, records, tmp_path, req_rec["seq"]
                )
                out_rec = ledger.post(kind, outcome)
                engine.reduce_state(state, out_rec)

    threads = [threading.Thread(target=process, args=(item,)) for item in FEED]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert ledger.verify_chain() == []
    assert len(ledger) == 2 + len(FEED) + sum(1 for i in FEED if i["kind"] == "open")  # req+outcome
    seqs = [r["seq"] for r in ledger.events]
    assert seqs == list(range(1, len(seqs) + 1))

    # Alias effects are order-independent: every confirming void is applied and
    # the final cell scoreboard is always 甲=3 / 乙=2.
    board = votes.tally(state["cells"], ["map_jia", "map_yi"])
    assert board["map_jia"]["valid_votes"] == 3
    assert board["map_yi"]["valid_votes"] == 2

    # Every admission/block decision's embedded snapshot equals the prefix
    # readback at its request sequence (point-in-time score is readable back).
    readback = engine.build_readback_rows(
        ledger, engine.initial_state(["map_jia", "map_yi"], sites, {})
    )
    rb_by_seq = {row["seq"]: row for row in readback}
    for rec in ledger.events:
        if rec["kind"] in ("class_opened", "class_blocked"):
            payload = rec["payload"]
            snap = payload["class_record"]["score_snapshot_at_opening"] if rec["kind"] == "class_opened" \
                else payload["score_snapshot_at_request"]
            req_seq = payload["class_record"]["request_seq"] if rec["kind"] == "class_opened" \
                else payload["request_seq"]
            assert snap["scoreboard"] == rb_by_seq[req_seq]["scoreboard"]

    # Every admitted class artifact was written and is bound to its target map.
    class_files = list((tmp_path / "classes").glob("CLS-*.json"))
    opened_records = [r for r in ledger.events if r["kind"] == "class_opened"]
    assert len(class_files) == len(opened_records)
    for rec in opened_records:
        cr = rec["payload"]["class_record"]
        artifact = json.loads((tmp_path / "classes" / f"{cr['class_id']}.json").read_text(encoding="utf-8"))
        assert artifact["map_id"] == cr["map_id"]
        assert artifact["handoff"]["capacity_unit"] == "one_rack_trial_at_one_site"
