"""Deterministic scenario inputs for the blind-selection drill.

The common blind roster is the repository's own fixed-seed W39 sample
(``src.domain.fixture.sample_rows``): 180 observations across the six new
points. Map 甲 (``map_jia_w39_ca2``) is the approved 2-D CA map fit on that same
W39 batch — its provenance is therefore fully overlapping the tested points,
which the late alias records may expose.

Map 乙 (``map_yi_w38_ca2``) is a second approved map from a deterministic W38
prior-survey batch. It follows the same row contract and generator shape as
the shipped fixture but uses an explicit different random seed and a shifted
rack/size association matrix (an earlier survey regime), so its transferred
recommendations on the W39 size shares can differ from Map 甲's.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from .camap import rows_sha256

SITES = (
    ("library_lane", 95, (2.2, 2.0, 0.7, 0.35, 0.2)),
    ("hall_north", 120, (0.8, 0.8, 2.7, 0.7, 0.45)),
    ("market_west", 230, (0.36, 0.4, 0.9, 2.5, 2.6)),
    ("plaza_edge", 180, (0.57, 0.75, 1.0, 2.3, 2.0)),
    ("clinic_back", 102, (2.3, 1.8, 0.8, 0.5, 0.35)),
    ("studio_row", 149, (0.6, 0.85, 2.5, 0.67, 0.45)),
)

# W38 association strengths: same catalog, shifted regime — angled_rail carries
# more of the standard-size association while standard_loop is less dominant.
W38_BASE = (
    ("compact_post", (15, 13, 4, 1, 1)),
    ("angled_rail", (8, 13, 19, 4, 4)),
    ("standard_loop", (3, 4, 13, 4, 2)),
    ("cargo_bay", (1, 2, 6, 16, 17)),
)
SIZES = ("folding", "compact", "standard", "longtail", "wide_cargo")

W38_SEED = 20260339
W38_NAME = "haixing-bike-rack-ca-w38.json"
W39_NAME = "haixing-bike-rack-pilot-w39.json"

# Late alias records resolve these intake aliases (present in the W38 batch)
# to the canonical W39 blind-roster site ids. Only the four sites targeted by
# the alias feed are renamed; the CA matrix pools over rack x size so the
# decomposition is unchanged, while the provenance trail is concrete.
W38_SITE_ALIASES = {
    "hall_north": "hall-north-old",
    "studio_row": "studio-row-old",
    "clinic_back": "clinic-back-w38",
    "market_west": "market-west-old",
}


def w39_roster_rows() -> list[dict[str, Any]]:
    from src.domain.fixture import sample_rows  # via backend path on sys.path

    return sample_rows()


def build_map_b_rows(seed: int = W38_SEED, site_aliases: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Generate the deterministic W38 training batch for Map 乙."""
    from random import Random

    aliases = W38_SITE_ALIASES if site_aliases is None else site_aliases
    rng = Random(seed)
    rows: list[dict[str, Any]] = []
    for site_index, (site, width, demand) in enumerate(SITES):
        intake_site = aliases.get(site, site)
        for rack_index, (rack, strength) in enumerate(W38_BASE):
            for size_index, _bike in enumerate(SIZES):
                days = ("weekday", "weekend") if (rack_index + site_index) % 2 == 0 else ("weekday",)
                for survey in days:
                    visits = max(0, round(demand[size_index] * strength[size_index] + rng.uniform(-1.4, 1.4)))
                    rows.append(
                        {
                            "id": f"w38-rack-count-{len(rows) + 1:03d}",
                            "site": intake_site,
                            "rack_type": rack,
                            "bike_size": SIZES[size_index],
                            "survey": survey,
                            "visits": visits,
                            "available_width_cm": width,
                        }
                    )
    return rows


def write_scenario_files(scenario_dir: str | Path) -> dict[str, Path]:
    directory = Path(scenario_dir)
    directory.mkdir(parents=True, exist_ok=True)
    roster = w39_roster_rows()
    map_b = build_map_b_rows()
    paths = {
        "roster": directory / "blind_roster_w39.json",
        "map_b": directory / "map_yi_w38.json",
        "roster_meta": directory / "blind_roster_w39.meta.json",
        "map_b_meta": directory / "map_yi_w38.meta.json",
    }
    paths["roster"].write_text(json.dumps(roster, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths["map_b"].write_text(json.dumps(map_b, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths["roster_meta"].write_text(
        json.dumps(
            {"name": W39_NAME, "rows": len(roster), "sha256": rows_sha256(roster),
             "generator": "src.domain.fixture.sample_rows", "seed": 42016,
             "role": "common blind roster: new-point size shares + revealed rack modes"},
            ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths["map_b_meta"].write_text(
        json.dumps(
            {"name": W38_NAME, "rows": len(map_b), "sha256": rows_sha256(map_b),
             "generator": "blindtest.scenario.build_map_b_rows", "seed": W38_SEED,
             "site_alias_intake_keys": W38_SITE_ALIASES,
             "role": "approved Map 乙 training batch (prior W38 survey regime); "
                     "four points are keyed by late-record aliases"},
            ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    alias_map_path = directory / "alias_crosswalk.json"
    alias_map_path.write_text(json.dumps(W38_SITE_ALIASES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths["alias_crosswalk"] = alias_map_path
    return paths


def load_rows(path: str | Path) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))
