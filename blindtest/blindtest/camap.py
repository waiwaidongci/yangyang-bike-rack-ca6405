"""Bridge to the repository's own correspondence-analysis engine and planner.

The blind test never re-implements CA: it fits the published
``src.domain.algorithm`` decomposition on each approved map's training batch
and transfers the reconstructed lift to the common blind roster's size
shares, producing records with exactly the schema the production
``handoff.plan`` consumes.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

BACKEND_ROOT = Path(os.environ.get("BLINDTEST_BACKEND_ROOT", "/workspace/backend"))
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from src.domain import algorithm as ca  # noqa: E402
from src.domain import handoff as planner  # noqa: E402
from src.domain.contract import Parameters  # noqa: E402

BIKE_SIZES = ca.BIKE_SIZES
RACK_WIDTH = ca.RACK_WIDTH


def canonical_json(obj: Any) -> str:
    """Stable JSON encoding used for commitments and the ledger hash chain."""
    import json

    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rows_sha256(rows: Sequence[dict]) -> str:
    return sha256_text(canonical_json(rows))


@dataclass(frozen=True)
class MapArtifact:
    """One approved correspondence map bound to its training batch."""

    map_id: str
    label: str
    training_name: str
    training_rows: tuple[dict, ...]
    dimensions: int
    retained_inertia_share: float
    total_inertia: float
    inertia_by_axis: tuple[float, ...]
    lift: tuple[tuple[float, ...], ...]
    dataset_sha256: str
    approval: dict[str, Any]

    def to_public(self) -> dict[str, Any]:
        return {
            "map_id": self.map_id,
            "label": self.label,
            "training_name": self.training_name,
            "dimensions": self.dimensions,
            "retained_inertia_share": self.retained_inertia_share,
            "total_inertia": self.total_inertia,
            "inertia_by_axis": list(self.inertia_by_axis),
            "dataset_sha256": self.dataset_sha256,
            "approval": self.approval,
        }


def fit_map(
    map_id: str,
    label: str,
    training_name: str,
    training_rows: Sequence[dict],
    approval: dict[str, Any],
    dimensions: int = 2,
) -> MapArtifact:
    """Fit the same CA decomposition the backend run would store."""
    params = Parameters(dimensions=dimensions)
    counts, _site_sizes, _clearance = ca._aggregate(list(training_rows))
    lift, _rack_coords, _size_coords, inertia = ca._decompose(counts, params.dimensions)
    retained = float(inertia[: params.dimensions].sum() / inertia.sum())
    return MapArtifact(
        map_id=map_id,
        label=label,
        training_name=training_name,
        training_rows=tuple(training_rows),
        dimensions=params.dimensions,
        retained_inertia_share=round(retained, 8),
        total_inertia=round(float(inertia.sum()), 8),
        inertia_by_axis=tuple(round(float(x), 8) for x in inertia[: len(RACK_WIDTH) - 1]),
        lift=tuple(tuple(float(x) for x in row) for row in lift),
        dataset_sha256=rows_sha256(list(training_rows)),
        approval=approval,
    )


def roster_site_data(roster_rows: Sequence[dict]) -> dict[str, dict[str, Any]]:
    """Per-site size distribution, visit total and clearance from the blind roster."""
    _counts, site_sizes, clearance = ca._aggregate(list(roster_rows))
    out: dict[str, dict[str, Any]] = {}
    for site, sizes in sorted(site_sizes.items()):
        total = sizes.total()
        distribution = np.array([sizes[size] for size in BIKE_SIZES], dtype=float) / max(total, 1)
        priority_size = max(BIKE_SIZES, key=lambda size: sizes[size])
        out[site] = {
            "distribution": distribution,
            "total_visits": total,
            "clearance_cm": clearance[site],
            "priority_size": priority_size,
            "size_share": round(sizes[priority_size] / max(total, 1), 6),
        }
    return out


def match_records(map_artifact: MapArtifact, roster_rows: Sequence[dict]) -> list[dict[str, Any]]:
    """Produce per-site/per-rack match records exactly like ``algorithm.evaluate``.

    The lift comes from the map's training batch; the site distributions and
    clearance come from the common blind roster (the new points).
    """
    site_data = roster_site_data(roster_rows)
    lift = np.array(map_artifact.lift, dtype=float)
    records: list[dict[str, Any]] = []
    for site, data in site_data.items():
        distribution = data["distribution"]
        for index, (rack, width) in enumerate(RACK_WIDTH.items()):
            score = float(lift[index] @ distribution)
            fits = width <= data["clearance_cm"]
            records.append(
                {
                    "id": f"{site}:{rack}",
                    "site": site,
                    "rack_type": rack,
                    "target_size": data["priority_size"],
                    "association_lift": round(score, 8),
                    "available_width_cm": data["clearance_cm"],
                    "required_width_cm": width,
                    "size_share": data["size_share"],
                    "site_visits": data["total_visits"],
                    "fits_clearance": fits,
                    "review": bool(not fits or data["total_visits"] < 20 or score <= 0),
                }
            )
    return records


def sealed_picks(records: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """One sealed rack per site using the production exclusion + priority rule.

    This mirrors ``handoff.plan``'s per-site choice: drop review-flagged
    candidates (insufficient width / observations / non-positive match), then
    take the highest ``association_lift`` (ties: site visit total, site, rack
    name as in ``_option_priority``).
    """
    eligible = sorted((row for row in records if not row["review"]), key=planner._option_priority)
    chosen: dict[str, dict[str, Any]] = {}
    for row in eligible:
        chosen.setdefault(row["site"], row)
    return chosen


def plan_classes(records: Sequence[dict[str, Any]], capacity: int) -> dict[str, Any]:
    """Run the production pilot placement planner for one opened class."""
    return planner.plan(list(records), capacity)
