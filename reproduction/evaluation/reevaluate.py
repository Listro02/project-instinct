"""Stage the frozen evaluation inputs and prepare or check a fresh run."""

import argparse
import copy
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import uuid


START = time.monotonic()
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from instinct.final_execution import FinalExecution, freeze, seal, verify
from instinct.learning import weights_hash
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.observation_replay import ObservationReplay, canonical_model_input, digest as replay_digest
from instinct.research import canonical, read, require, sha
from instinct.research_run import Budget, atomic_json
from scripts.final_evaluation import operator
from scripts.final_team_delivery import CorrectedTeamTransport


ASSETS = Path(__file__).with_name("assets.json")
PUBLIC_ASSETS = Path(__file__).with_name("public-assets.json")
ENTRYPOINT = "scripts/final_evaluation.py"
RUNS = ROOT / "work/research-runs"


def load_inventory(public=False):
    spec = read(ASSETS)
    require(spec["version"] == 1, "Unsupported asset inventory")
    if public:
        publication = read(PUBLIC_ASSETS)
        require(publication["version"] == 1 and publication["original_inventory_sha256"] == sha(ASSETS),
                "Public inventory does not identify the original evaluation inventory")
        for name, hashes in publication["changed_files"].items():
            require(spec["files"][name]["sha256"] == hashes["original_sha256"], f"Original asset pin differs: {name}")
            spec["files"][name]["sha256"] = hashes["public_sha256"]
        for descriptor in spec["models"].values():
            descriptor["sha256"] = spec["files"][descriptor["path"]]["sha256"]
        spec["public_assets_sha256"] = sha(PUBLIC_ASSETS)
    return spec


def bundled_files(directory, spec):
    files = {}
    for name, item in spec["files"].items():
        path = (directory / name).resolve()
        require(path.is_relative_to(directory), f"Asset outside bundle: {name}")
        require(path.is_file() and sha(path) == item["sha256"], f"Missing or changed bundle asset: {name}")
        files[name] = path
    return files


def stage(bundle, spec):
    """Copy verified artifacts from the author machine, without changing its runs."""
    require(not bundle.exists(), f"Bundle already exists: {bundle}")
    bundle.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="reeval-stage-", dir=bundle.parent) as temporary:
        staged = Path(temporary) / "bundle"
        for name, item in spec["files"].items():
            source = (ROOT / item["source"]).resolve()
            target = (staged / name).resolve()
            require(source.is_relative_to(ROOT) and target.is_relative_to(staged), f"Asset path outside its root: {name}")
            require(source.is_file() and sha(source) == item["sha256"], f"Missing or changed original asset: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        bundled_files(staged, spec)
        staged.rename(bundle)
    print(f"Staged {len(spec['files'])} verified files in {bundle}")


def make_plan(bundle, directory, spec):
    files = bundled_files(bundle, spec)
    for name, expected in spec["execution_sources"].items():
        require(sha(ROOT / name) == expected, f"Evaluation code differs from the frozen version: {name}")
    manifest = read(files["manifest.json"])
    require(manifest.pop("manifest_sha256") == spec["original_manifest_sha256"], "Unexpected evaluation manifest")
    for team in manifest["teams"]:
        if team["id"] in spec["teams"]:
            team["team_file"] = str(files[spec["teams"][team["id"]]])
    manifest["manifest_sha256"] = hashlib.sha256(canonical(manifest)).hexdigest()

    original_samples = read(files["samples.json"])
    verify(original_samples)
    samples = {key: value for key, value in original_samples.items() if key != "sha256"}
    require(len(samples["samples"]) == 24, "Expected the 24 final latency samples")
    for item in samples["samples"]:
        old_episode = item["episode"].replace("\\", "/")
        new_episode = spec["episodes"][old_episode]
        for name, expected in item["source_sha256"].items():
            require(spec["files"][f"{new_episode}/{name}"]["sha256"] == expected, f"Sample evidence pin differs: {name}")
        item["episode"] = str((bundle / new_episode).resolve())
    sample_file = directory / "samples.json"
    atomic_json(sample_file, seal(samples))

    models = {method: dict(descriptor, path=str(files[descriptor["path"]])) for method, descriptor in spec["models"].items()}
    plan = freeze(manifest, models, sample_file)
    plan.pop("sha256")
    plan["entrypoint"] = {"path": str(ROOT / ENTRYPOINT), "sha256": spec["execution_sources"][ENTRYPOINT]}
    delivery = copy.deepcopy(spec["team_delivery"])
    for override in delivery["overrides"].values():
        override["path"] = str(files[override["path"]])
    plan["team_delivery"] = delivery
    plan["source_sha256"].update(spec["execution_sources"])
    plan["source_sha256"].update({str(path): spec["files"][name]["sha256"] for name, path in files.items()})
    plan["reevaluation"] = {"original_plan_sha256": spec["original_plan_sha256"], "assets_sha256": sha(ASSETS)}
    if "public_assets_sha256" in spec:
        plan["reevaluation"]["public_assets_sha256"] = spec["public_assets_sha256"]
    return seal(plan)


def prepare(bundle, directory, spec):
    with FinalExecution(directory) as run:
        plan = make_plan(bundle, directory, spec)
        run.create(plan, setup_seconds=time.monotonic() - START)
        atomic_json(directory / "manifest.json", plan["manifest"])
        operator(directory, "prepared_not_executed", kind="reevaluation", original_plan_sha256=spec["original_plan_sha256"])
    print(f"Prepared {len(plan['conditions'])} combat conditions and {len(plan['samples'])} latency states in {directory}")


def replay_inputs(plan, transport):
    schema = InputSchema()
    adapter = ObservationInput(schema)
    rows = []
    for item in plan["samples"]:
        state = ObservationReplay(item["episode"], item["player"]).replay(item["decision_id"])
        sample = adapter(state.visible)
        require(replay_digest(state.visible) == item["public_observation_sha256"], f"Public observation drift: {item['state_id']}")
        require(replay_digest(canonical_model_input(schema, sample)) == item["canonical_input_sha256"],
                f"Canonical model input drift: {item['state_id']}")
        require(list(sample.commands) == item["model_commands"], f"Candidate order drift: {item['state_id']}")
        state.model_commands = list(sample.commands)
        actions = {method: policy(copy.deepcopy(state)) for method, policy in transport.policies.items()}
        require(actions["original"] == state.action == item["teacher_action"], f"Original action drift: {item['state_id']}")
        rows.append(dict(state_id=item["state_id"], canonical_input_sha256=item["canonical_input_sha256"], actions=actions))
    return rows


def smoke(bundle, directory, spec):
    """Check the final inputs without counting pilot games or calls as paper results."""
    plan = make_plan(bundle, directory, spec)
    atomic_json(directory / "plan.json", plan)
    transport = CorrectedTeamTransport()
    diagnostic = SimpleNamespace(directory=directory, plan=plan, budget=Budget(900), state={"run_id": uuid.uuid4().hex})
    transport.bind(diagnostic)
    report_path = directory / "smoke-report.json"
    report = dict(scope="reevaluation_smoke", status="in_progress", plan_sha256=plan["sha256"],
                  models={method: desc["model_version"] for method, desc in plan["models"].items()},
                  replay=[], battles=[])
    try:
        transport.validate_plan(plan)
        report["replay"] = replay_inputs(plan, transport)
        atomic_json(report_path, report)
        jobs = {job["id"]: job for job in plan["jobs"] if job["kind"] == "combat"}
        for key, historical in spec["smoke_cases"].items():
            outcome = transport.combat(jobs[key], time.time() + jobs[key]["timeout_seconds"], plan)
            report["battles"].append(dict(outcome, historical_outcome=historical))
            require(outcome["normal_completion"] and not outcome["quarantined"] and not outcome["review_required"],
                    f"Smoke battle did not complete: {key}")
            delivery = read(Path(outcome["delivery_evidence"][-1]))
            t19 = next(team for team in delivery["players"].values() if team["team"] == "T19")
            require(t19["corrected"] and t19["delivered_sha256"] == plan["team_delivery"]["overrides"]["T19"]["sha256"],
                    f"T19 delivery differs: {key}")
            atomic_json(report_path, report)
            print(f"Completed {key}: {outcome['outcome']} (historical: {historical})", flush=True)
        for method, model in transport.models.items():
            require(weights_hash(model) == report["models"][method], f"Loaded model weights changed: {method}")
    except Exception as error:
        report.update(status="failed", error=str(error))
        atomic_json(report_path, report)
        raise
    report["status"] = "passed" if all(row["outcome"] == row["historical_outcome"] for row in report["battles"]) else "outcome_drift"
    atomic_json(report_path, report)
    require(report["status"] == "passed", "Pilot outcomes differed from the recorded final results; see smoke-report.json")
    print(f"Verified {len(report['replay'])} offline states and {len(report['battles'])} pilot battles: {report_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("stage", "prepare", "smoke"))
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--output", type=Path, help="fresh run directory under work/research-runs")
    parser.add_argument("--public", action="store_true", help="use the public-copy hash inventory for prepare or smoke")
    args = parser.parse_args()
    require(not args.public or args.command != "stage", "stage copies the historical inputs. Use --public with prepare or smoke")
    spec = load_inventory(args.public)
    bundle = args.bundle.resolve()
    if args.command == "stage":
        require(args.output is None, "Use --bundle to set the staging destination")
        stage(bundle, spec)
        return
    require(args.output is not None, "Specify a fresh --output directory")
    directory = args.output.resolve()
    run_root = RUNS.resolve()
    require(directory != run_root and directory.is_relative_to(run_root), "Output must be under work/research-runs")
    require(not directory.is_relative_to(bundle), "Run output must be separate from the asset bundle")
    directory.mkdir(parents=True, exist_ok=False)
    if args.command == "prepare":
        prepare(bundle, directory, spec)
    else:
        smoke(bundle, directory, spec)


if __name__ == "__main__":
    main()
