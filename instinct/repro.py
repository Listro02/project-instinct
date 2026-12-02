"""Compare semantic battle traces; timing, room/account IDs and batch boundaries vary."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from instinct.control import audit, rows


def signature(root):
    evidence = sorted((json.loads(p.read_text(encoding="utf-8")) for p in (root / "engine").glob("battle-*.json")),
                      key=lambda e: e["index"])
    if not evidence:
        raise ValueError("Comparison requires verified seeded runs")
    names = {}
    for entry in evidence:
        for line in entry["input_log"]:
            if line.startswith(">player "):
                _, side, payload = line.split(" ", 2)
                name = json.loads(payload).get("name")
                if name:
                    names[name] = side

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if k not in {"batch_sequence", "message_index", "rqid"}}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str):
            for name, side in names.items():
                value = value.replace(name, side)
        return value

    observations, decisions = rows(root, "observations.jsonl"), rows(root, "decisions.jsonl")
    result = []
    for entry in evidence:
        tag = entry["battle_id"]
        per_side = {}
        for side in ("p1", "p2"):
            snapshots = [clean(o["observation"]) for o in observations if o["battle_id"] == tag and o["player"] == side]
            choices = [dict(turn=d["turn"], action=d["action"], forced_switch=d["forced_switch"])
                       for d in decisions if d["kind"] == "selected" and d["battle_id"] == tag and d["player"] == side]
            # Flatten public events in processing order; network frame grouping is not game state.
            excluded = {"init", "title", "player", "j", "l", "join", "leave", "t:", "request", "deinit"}
            events = [clean(m) for batch in rows(root, f"protocol-{side}.jsonl")
                      if batch["kind"] == "battle_batch" and batch["battle_id"] == tag
                      for m in batch["messages"][1:] if len(m) > 1 and m[1] not in excluded]
            per_side[side] = dict(observations=snapshots, choices=choices, public_events=events)
        result.append(dict(index=entry["index"], seed=entry["engine_seed"], turns=entry["turns"],
                           winner=clean(entry["winner"]), players=per_side))
    return result


def compare(left: Path, right: Path):
    audits = [audit(root) for root in (left, right)]
    if any(a["status"] != "passed" for a in audits):
        return dict(status="failed", reason="Run audit failed", audits=audits)
    if any(a["observation_checks"] != a["observations"] for a in audits):
        return dict(status="failed", reason="Comparison requires all observations audited against public evidence")
    configs = [json.loads((root / "config.resolved.json").read_text(encoding="utf-8")) for root in (left, right)]
    manifests = [json.loads((root / "manifest.json").read_text(encoding="utf-8")) for root in (left, right)]
    if configs[0] != configs[1] or any(manifests[0][k] != manifests[1][k] for k in
                                    ("source_sha256", "showdown_revision", "python", "poke_env", "node")):
        return dict(status="failed", reason="Config/source/runtime conditions differ")
    a, b = signature(left), signature(right)
    differences = []
    if len(a) != len(b):
        differences.append("Battle counts differ")
    for first, second in zip(a, b):
        if first != second:
            differences.append(f"Battle {first['index']} differs")
    return dict(status="passed" if not differences else "failed", battles=len(a), differences=differences,
                scope="Same source/config/runtime: per-player observations, choices, public events, winner and turns",
                excluded="Wall-clock timing, room/account IDs, network batch grouping and request IDs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    args = parser.parse_args()
    result = compare(args.left, args.right)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
