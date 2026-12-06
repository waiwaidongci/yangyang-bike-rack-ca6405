"""Pure ledger reducer and the ordered blind-test execution engine.

The engine consumes the authored arrival-ordered event feed through the
:class:`~blindtest.ledger.Ledger`, so the posting sequence (入账先后) is the
only ordering that matters. Score state is reducible from the ledger prefix,
which gives point-in-time score readback.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from . import votes
from .camap import MapArtifact, canonical_json, plan_classes, sha256_text
from .ledger import Ledger


def initial_state(map_ids: Sequence[str], sites: Sequence[str], map_refs: dict[str, Any]) -> dict[str, Any]:
    return {
        "map_ids": list(map_ids),
        "sites": list(sites),
        "map_refs": map_refs,
        "seal": None,
        "picks": {},
        "truth": {},
        "cells": {},
        "alias_log": [],
        "open_requests": [],
        "classes": [],
        "blocked": [],
        "adjudication": None,
    }


def reduce_state(state: dict[str, Any], rec: dict[str, Any]) -> dict[str, Any]:
    """Apply one ledger record to the board state (mutates and returns state)."""
    kind = rec["kind"]
    p = rec["payload"]

    if kind == "seal":
        state["seal"] = p
        state["picks"] = p["picks"]
    elif kind == "reveal":
        state["truth"] = p["truth"]
        pick_rows = {
            map_id: {site: {"rack_type": rack} for site, rack in picks.items()}
            for map_id, picks in state["picks"].items()
        }
        state["cells"] = votes.build_cells(state["map_ids"], state["sites"], pick_rows, state["truth"])
    elif kind == "alias_record":
        entry = {
            "record_id": p["record_id"],
            "map_id": p["map_id"],
            "alias": p["alias"],
            "canonical_site": p["canonical_site"],
            "confirms_training": bool(p.get("confirms_training", False)),
            "evidence": p.get("evidence", ""),
            "seq": rec["seq"],
            "applied": False,
            "effect": None,
        }
        if not entry["confirms_training"]:
            entry["effect"] = "record_does_not_confirm_training_no_change"
        elif p["map_id"] not in state["cells"]:
            entry["effect"] = "unknown_map"
        elif p["canonical_site"] not in state["cells"][p["map_id"]]:
            entry["effect"] = "unknown_site"
        else:
            cell = state["cells"][p["map_id"]][p["canonical_site"]]
            if cell["status"] == votes.UNKNOWN:
                entry["applied"] = False
                entry["effect"] = "already_unknown"
            else:
                previous = cell["status"]
                cell["status"] = votes.UNKNOWN
                cell["vote"] = 0
                cell["voided_by"] = p["record_id"]
                cell["void_seq"] = rec["seq"]
                entry["applied"] = True
                entry["effect"] = f"cell {p['map_id']}@{p['canonical_site']} {previous} -> unknown"
                # The opponent map's cell at this site is deliberately untouched.
        state["alias_log"].append(entry)
    elif kind == "class_open_request":
        state["open_requests"].append({**p, "request_seq": rec["seq"]})
    elif kind == "class_opened":
        state["classes"].append(p["class_record"])
    elif kind == "class_blocked":
        state["blocked"].append(p)
    elif kind == "adjudication":
        state["adjudication"] = p
    return state


def score_snapshot(state: dict[str, Any]) -> dict[str, Any]:
    return votes.snapshot(state["cells"], state["map_ids"])


def admit_open_request(
    state: dict[str, Any],
    request: dict[str, Any],
    maps: dict[str, MapArtifact],
    records_by_map: dict[str, list[dict[str, Any]]],
    output_dir: Path,
    request_seq: int,
) -> tuple[str, dict[str, Any]]:
    """Decide one class-open request against the point-in-time worst-case gate.

    Returns ``(outcome_kind, record)`` where outcome_kind is ``class_opened``
    or ``class_blocked``. The decision is made on the score state at the
    request's ledger sequence (alias events earlier in posting order already
    applied; later events not yet posted).
    """
    snap = score_snapshot(state)
    target = request["map_id"]
    capacity = int(request["capacity"])
    base = {
        "request_id": request["request_id"],
        "request_seq": request_seq,
        "map_id": target,
        "capacity": capacity,
        "requested_by": request.get("requested_by", "duty-officer"),
        "note": request.get("note", ""),
        "score_snapshot_at_request": snap,
    }

    if not (0 <= capacity <= 500):
        return "class_blocked", {
            **base, "reason": "invalid_capacity",
            "detail": "capacity must be an integer in [0, 500]",
        }
    if target not in maps:
        return "class_blocked", {**base, "reason": "unknown_map", "detail": f"map {target} is not an approved map"}

    gate = votes.worst_case_gate(snap["scoreboard"], target, state["map_ids"])
    leader = snap["leader"]
    if not gate["passes_worst_case"] or leader != target:
        if leader is None:
            reason = "tie_no_leader"
        elif leader != target:
            reason = f"leader_lost:{leader}"
        else:
            reason = "worst_case_gate_failed"
        return "class_blocked", {**base, "reason": reason, "gate": gate, "leader": leader}

    map_artifact = maps[target]
    plan = plan_classes(records_by_map[target], capacity)
    class_number = len(state["classes"]) + 1
    class_id = f"CLS-{class_number:03d}"
    class_record = {
        "class_id": class_id,
        "request_id": request["request_id"],
        "request_seq": request_seq,
        "map_id": target,
        "map_label": map_artifact.label,
        "map_run_ref": map_artifact.approval,
        "dataset_name": map_artifact.training_name,
        "dataset_sha256": map_artifact.dataset_sha256,
        "dimensions": map_artifact.dimensions,
        "capacity": capacity,
        "capacity_unit": plan["capacity_unit"],
        "opened_because": "full-roster worst-case strict lead at posting time",
        "score_snapshot_at_opening": snap,
        "worst_case_gate": gate,
        "handoff": plan,
    }
    class_record["handoff_sha256"] = sha256_text(canonical_json(
        {"class_id": class_id, "map_id": target, "capacity": capacity, "handoff": plan}
    ))
    classes_dir = Path(output_dir) / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = classes_dir / f"{class_id}.json"
    artifact_path.write_text(json.dumps(class_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    class_record["artifact_path"] = str(artifact_path)
    return "class_opened", {"class_record": class_record}


def execute_feed(
    ledger: Ledger,
    state: dict[str, Any],
    feed_items: Sequence[dict[str, Any]],
    maps: dict[str, MapArtifact],
    records_by_map: dict[str, list[dict[str, Any]]],
    output_dir: str | Path,
) -> dict[str, Any]:
    """Post and process every feed item in the authored arrival order."""
    for item in feed_items:
        kind = item["kind"]
        occurred_at = item.get("arrived_at")
        if kind == "alias":
            rec = ledger.post(
                "alias_record",
                {
                    "record_id": item["record_id"],
                    "map_id": item["map_id"],
                    "alias": item["alias"],
                    "canonical_site": item["canonical_site"],
                    "confirms_training": bool(item.get("confirms_training", False)),
                    "evidence": item.get("evidence", ""),
                    "source": item.get("source", "street-alias-registry"),
                },
                occurred_at=occurred_at,
            )
            reduce_state(state, rec)
        elif kind == "open":
            req_payload = {
                "request_id": item["request_id"],
                "map_id": item["map_id"],
                "capacity": int(item["capacity"]),
                "requested_by": item.get("requested_by", "duty-officer"),
                "note": item.get("note", ""),
            }
            req_rec = ledger.post("class_open_request", req_payload, occurred_at=occurred_at)
            reduce_state(state, req_rec)
            outcome_kind, outcome = admit_open_request(
                state, req_payload, maps, records_by_map, output_dir, req_rec["seq"]
            )
            outcome_rec = ledger.post(outcome_kind, outcome, occurred_at=item.get("decided_at"))
            reduce_state(state, outcome_rec)
        else:
            raise ValueError(f"Unknown feed item kind: {kind!r}")
    return state


def build_readback_rows(ledger: Ledger, initial_state: dict[str, Any]) -> list[dict[str, Any]]:
    """One point-in-time score snapshot per ledger sequence."""
    rows: list[dict[str, Any]] = []
    for seq in range(1, len(ledger) + 1):
        state = ledger.readback(reduce_state, initial_state, up_to_seq=seq)
        snap = score_snapshot(state)
        rows.append({
            "seq": seq,
            "kind": ledger.events[seq - 1]["kind"],
            "posted_at": ledger.events[seq - 1]["posted_at"],
            "arrived_at": ledger.events[seq - 1]["occurred_at"],
            "leader": snap["leader"],
            "scoreboard": snap["scoreboard"],
        })
    return rows
