"""Blind-test reveal, equal-weight voting and the worst-case lead gate."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Sequence

HIT = "hit"
MISS = "miss"
UNKNOWN = "unknown"
CELL_STATUSES = (HIT, MISS, UNKNOWN)


def reveal_truth(roster_rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Reveal the most-parked rack type at every site.

    Counts are summed over every survey row (all bike sizes and survey days),
    exactly the street's parked-count tally. When several rack types tie for
    the maximum they are all returned as ``winner_set``: guessing any of them
    counts as the site's one vote.
    """
    totals: dict[str, Counter] = defaultdict(Counter)
    for row in roster_rows:
        totals[row["site"]][row["rack_type"]] += int(row["visits"])
    truth: dict[str, dict[str, Any]] = {}
    for site in sorted(totals):
        rack_totals = dict(sorted(totals[site].items()))
        top = max(rack_totals.values())
        winners = sorted(rack for rack, count in rack_totals.items() if count == top)
        truth[site] = {"rack_totals": rack_totals, "top_visits": top, "winner_set": winners}
    return truth


def build_cells(
    map_ids: Sequence[str],
    sites: Sequence[str],
    picks_by_map: dict[str, dict[str, dict[str, Any]]],
    truth: dict[str, dict[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Score every map/site cell from the sealed picks and the revealed truth.

    A cell is ``hit`` when the sealed pick is one of the tied first racks;
    otherwise ``miss``. A map with no eligible pick at a site cannot score and
    is recorded as ``miss`` with ``pick=None``.
    """
    cells: dict[str, dict[str, dict[str, Any]]] = {}
    for map_id in map_ids:
        cells[map_id] = {}
        picks = picks_by_map[map_id]
        for site in sites:
            pick_row = picks.get(site)
            pick = pick_row["rack_type"] if pick_row is not None else None
            winners = truth[site]["winner_set"]
            status = HIT if pick is not None and pick in winners else MISS
            cells[map_id][site] = {
                "map_id": map_id,
                "site": site,
                "sealed_rack": pick,
                "winner_set": winners,
                "status": status,
                "voided_by": None,
                "void_seq": None,
                "vote": 1 if status == HIT else 0,
            }
    return cells


def tally(cells: dict[str, dict[str, dict[str, Any]]], map_ids: Sequence[str]) -> dict[str, dict[str, int]]:
    """Valid vote counts per map.

    ``unknown`` cells are void ballots: they contribute to no map. The opponent
    map's cell at the same site is independent and keeps its own status.
    """
    result: dict[str, dict[str, int]] = {}
    for map_id in map_ids:
        counts = {HIT: 0, MISS: 0, UNKNOWN: 0}
        for cell in cells.get(map_id, {}).values():
            counts[cell["status"]] += 1
        result[map_id] = {"hits": counts[HIT], "misses": counts[MISS], "unknown": counts[UNKNOWN],
                          "valid_votes": counts[HIT]}
    return result


def robust_leader(scoreboard: dict[str, dict[str, int]], map_ids: Sequence[str]) -> str | None:
    """Return the unique strict leader on valid votes, or ``None`` on a tie."""
    ranked = sorted(map_ids, key=lambda m: (-scoreboard[m]["valid_votes"], m))
    if len(ranked) < 2:
        return ranked[0] if ranked else None
    top, second = ranked[0], ranked[1]
    if scoreboard[top]["valid_votes"] == scoreboard[second]["valid_votes"]:
        return None
    return top


def worst_case_gate(
    scoreboard: dict[str, dict[str, int]], candidate: str, map_ids: Sequence[str]
) -> dict[str, Any]:
    """Conservative full-roster lead test for ``candidate``.

    The most adverse admissible tally for the candidate is the mandated
    bookkeeping itself: every alias-voided (``unknown``) cell of the candidate
    carries no vote, while every opponent valid vote is retained (including
    hits at sites where the candidate's own ballot was voided). The candidate
    may open classes only if it is still *strictly* ahead of every opponent
    under that tally.

    ``optimistic_hits`` is the counterfactual where voided cells were restored
    as hits; it is reported only to make the conservatism visible, never used
    for the decision.
    """
    current = scoreboard[candidate]["valid_votes"]
    opponents = {m: scoreboard[m]["valid_votes"] for m in map_ids if m != candidate}
    best_opponent = max(opponents.values(), default=0)
    passes = current > best_opponent
    optimistic = current + scoreboard[candidate]["unknown"]
    return {
        "candidate": candidate,
        "candidate_valid_votes": current,
        "opponent_valid_votes": opponents,
        "best_opponent_votes": best_opponent,
        "strict_lead_margin": current - best_opponent,
        "passes_worst_case": passes,
        "optimistic_if_voids_restored": optimistic,
    }


def snapshot(cells, map_ids) -> dict[str, Any]:
    board = tally(cells, map_ids)
    leader = robust_leader(board, map_ids)
    gates = {m: worst_case_gate(board, m, map_ids) for m in map_ids}
    return {"scoreboard": board, "leader": leader, "gates": gates}
