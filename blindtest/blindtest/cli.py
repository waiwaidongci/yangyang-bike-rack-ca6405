"""Command-line readback of the blind-test ledger.

Examples:
  python -m blindtest.cli verify --ledger output/ledger.jsonl
  python -m blindtest.cli readback --ledger output/ledger.jsonl --seq 12
  python -m blindtest.cli scores --output output/score_readback.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ledger import Ledger


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="blindtest.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_verify = sub.add_parser("verify", help="verify the hash chain")
    p_verify.add_argument("--ledger", required=True)

    p_rb = sub.add_parser("readback", help="print ledger records up to --seq")
    p_rb.add_argument("--ledger", required=True)
    p_rb.add_argument("--seq", type=int, default=None)

    p_sc = sub.add_parser("scores", help="print point-in-time score rows")
    p_sc.add_argument("--output", required=True)
    p_sc.add_argument("--seq", type=int, default=None)

    args = parser.parse_args(argv)

    if args.cmd == "verify":
        ledger = Ledger(args.ledger)
        broken = ledger.verify_chain()
        print(json.dumps({"records": len(ledger), "broken_chain_seq": broken, "valid": not broken}, ensure_ascii=False, indent=2))
        return 0 if not broken else 2

    if args.cmd == "readback":
        ledger = Ledger(args.ledger)
        events = ledger.events
        if args.seq is not None:
            events = [e for e in events if e["seq"] <= args.seq]
        for rec in events:
            print(json.dumps(rec, ensure_ascii=False))
        return 0

    if args.cmd == "scores":
        path = Path(args.output)
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if args.seq is not None and row["seq"] != args.seq:
                continue
            sb = row["scoreboard"]
            print(f"seq={row['seq']:>2} {row['kind']:<20} leader={row['leader']} "
                  f"jia={sb['map_jia']['valid_votes']} yi={sb['map_yi']['valid_votes']}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
