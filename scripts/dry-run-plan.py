#!/usr/bin/env python3
"""Dry-run the GHA eval plan without running anything.

Validates batches.json against kit/eval/dev_set.yaml (all 29 dev tasks,
each exactly once, no unknown ids) and prints, per batch, the exact
eval/run.py command the workflow will execute (secrets shown as names only).

Usage: python3 scripts/dry-run-plan.py [--gate-base-url https://host:8443]
Exit code 0 = plan is consistent.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def dev_task_ids() -> list[str]:
    text = (ROOT / "kit" / "eval" / "dev_set.yaml").read_text(encoding="utf-8")
    return re.findall(r"^- id: (\S+)\s*$", text, flags=re.MULTILINE)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--gate-base-url",
        default="https://gate.chuangda.abrdns.com:8443",
        help="Gate base URL the workflow will use (default mirrors the workflow env).",
    )
    args = ap.parse_args()

    batches = json.loads((ROOT / "batches.json").read_text(encoding="utf-8"))["batches"]
    dev = dev_task_ids()
    seen: list[str] = []
    problems: list[str] = []

    print(f"gate base URL : {args.gate_base_url}")
    print(f"dev tasks     : {len(dev)} in kit/eval/dev_set.yaml")
    print()
    for batch in batches:
        tasks = batch["tasks"]
        seen.extend(tasks)
        csv = ",".join(tasks)
        print(f"[{batch['name']}] ({batch.get('kind', '?')}, {len(tasks)} task(s))")
        print(
            "  cd kit && uv run python eval/run.py ../my-harness-ds"
            " --env-file local.env"
            f" --model-base-url {args.gate_base_url}/v1"
            f' --tasks "{csv}"'
            " --trials 1"
            f" --out runs/{batch['name']}"
        )
        print("  env file      : MODEL_API_KEY=<secret PLE_GATE_KEY>, HF_TOKEN=<secret HF_TOKEN>")
        print(f"  artifact name : ple-eval-{batch['name']}")
        print()

    dupes = sorted({t for t in seen if seen.count(t) > 1})
    missing = [t for t in dev if t not in seen]
    unknown = [t for t in seen if t not in dev]
    if dupes:
        problems.append(f"duplicate tasks across batches: {dupes}")
    if missing:
        problems.append(f"dev tasks not in any batch: {missing}")
    if unknown:
        problems.append(f"batch tasks not in the dev set: {unknown}")

    print(f"total: {len(seen)} task slots across {len(batches)} batches")
    if problems:
        for p in problems:
            print(f"ERROR: {p}")
        return 1
    print("OK: batches cover the dev set exactly once; plan is consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
