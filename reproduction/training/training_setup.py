"""Stage verified training inputs and initialize collection from original teams."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TEAM_REGISTRY = ROOT / "config/research/teams-v1.json"
INVENTORY = Path(__file__).with_name("assets.json")
PUBLIC_INVENTORY = Path(__file__).with_name("public-assets.json")
HISTORICAL_DATA = ROOT / "work/learning-runs/bc-formal-20261125"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inside(root, path):
    root = root.resolve()
    path = (root / path).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError(f"Expected a path below {root}: {path}")
    return path


def verify(path, expected):
    if file_hash(path) != expected:
        raise ValueError(f"SHA256 mismatch: {path}")


def input_files(teams_only, *, public=False):
    inventory = read_json(INVENTORY)
    if public and not teams_only:
        publication = read_json(PUBLIC_INVENTORY)
        if publication["version"] != 1 or publication["original_inventory_sha256"] != file_hash(INVENTORY):
            raise ValueError("Public inventory does not identify the original training inventory")
        for path, hashes in publication["changed_files"].items():
            if inventory["frozen_bc"][path] != hashes["original_sha256"]:
                raise ValueError(f"Original training asset pin differs: {path}")
            inventory["frozen_bc"][path] = hashes["public_sha256"]
    teams = read_json(TEAM_REGISTRY)["teams"]
    for team in teams:
        yield Path("teams") / f"{team['id']}.txt", inside(ROOT, team["team_file"]), team["sha256"]
    for path, expected in inventory["team_catalogs"].items():
        yield Path("catalogs") / Path(path).name, inside(ROOT, path), expected
    if not teams_only:
        for path, expected in inventory["frozen_bc"].items():
            yield Path("frozen-bc") / path, inside(HISTORICAL_DATA, path), expected


def copy_verified(source, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as original, target.open("xb") as copied:
        shutil.copyfileobj(original, copied)
    verify(target, expected)


def stage(bundle, teams_only):
    files = list(input_files(teams_only))
    for _, source, expected in files:
        verify(source, expected)
    bundle.mkdir(parents=True, exist_ok=False)
    for relative, source, expected in files:
        copy_verified(source, inside(bundle, relative), expected)
    return {"status": "staged", "files_verified": len(files), "bundle": str(bundle)}


def restore(bundle, teams_only, *, public=False):
    files = list(input_files(teams_only, public=public))
    for relative, original, expected in files:
        verify(inside(bundle, relative), expected)
        if relative.parts[0] != "frozen-bc" and original.exists():
            verify(original, expected)
    copied = 0
    for relative, target, expected in files:
        if relative.parts[0] != "frozen-bc" and not target.exists():
            copy_verified(inside(bundle, relative), target, expected)
            copied += 1
    return {"status": "verified", "files_verified": len(files), "team_files_restored": copied}


def prepare_collection(base, data):
    from instinct.learning_data import digest
    from instinct.research import build_manifest
    from instinct.research_run import atomic_json

    base = inside(ROOT / "work/research-runs", base.resolve())
    data = inside(ROOT / "work/learning-runs", data.resolve())
    if base.exists() or data.exists():
        raise FileExistsError("Choose new --base and --data paths")

    manifest = build_manifest()
    schedule = manifest["schedule"]
    stages = [
        dict(phase=phase, repeat_one=first_repeat, ids=[
            game["id"] for game in schedule[phase] if (game["repeat"] == 1) == first_repeat
        ])
        for first_repeat in (True, False)
        for phase in ("bc_train", "bc_development")
    ]
    plan = dict(
        version="bc-formal-plan-1",
        manifest=manifest,
        reused={},
        stages=stages,
        excluded_duplicates=[],
        reused_source_sha256={},
        historical_collection_seconds=0,
        historical_runs={},
        script_sha256=file_hash(ROOT / "scripts/collect_bc_formal.py"),
        collection_mode="all_conditions_new",
        collection_data_path=data.relative_to(ROOT).as_posix(),
    )
    plan["sha256"] = digest(plan)
    state = dict(status="prepared", plan_sha256=plan["sha256"], completed={}, pending=None,
                 consumed_seconds=0, exports={}, events=[])
    base.mkdir(parents=True, exist_ok=False)
    atomic_json(base / "plan.json", plan)
    atomic_json(base / "state.json", state)
    stage_counts = [len(stage["ids"]) for stage in stages]
    return {"status": "prepared", "planned_conditions": sum(stage_counts), "stage_counts": stage_counts,
            "base": str(base), "data": str(data), "reused": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("stage", "restore"):
        options = commands.add_parser(command)
        options.add_argument("--bundle", required=True, type=Path)
        options.add_argument("--teams-only", action="store_true")
        if command == "restore":
            options.add_argument("--public", action="store_true", help="verify the public Release copy")
    prepare = commands.add_parser("prepare-collection")
    prepare.add_argument("--base", required=True, type=Path)
    prepare.add_argument("--data", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare-collection":
            result = prepare_collection(args.base, args.data)
        elif args.command == "stage":
            result = stage(args.bundle.resolve(), args.teams_only)
        else:
            result = restore(args.bundle.resolve(), args.teams_only, public=args.public)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
