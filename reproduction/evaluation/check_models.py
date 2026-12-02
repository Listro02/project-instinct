"""Verify the released model copies and run inference on a synthetic input."""

import json
from pathlib import Path

import torch

from instinct.evaluation_inference import load_evaluation_snapshot
from instinct.model_input import InputSchema
from instinct.research import ROOT, pinned, read, require, schedules, sha
from reproduction.evaluation.reevaluate import load_inventory


MODELS = Path(__file__).with_name("models") / "paper-v1"
FIXTURE = ROOT / "fixtures/model-check-input.json"


def main():
    torch.set_num_threads(2)
    spec = load_inventory(public=True)
    evidence = read(MODELS / "source-pins.json")
    require(evidence["original_manifest_sha256"] == spec["original_manifest_sha256"],
            "Model source pins do not identify the original run")
    require(sha(FIXTURE) == evidence["synthetic_input_sha256"], "Synthetic input changed")

    config = read(ROOT / "config/research/run-v7.json")
    method = pinned(ROOT, config["components"]["method"])
    registry = pinned(ROOT, config["components"]["teams"])
    schedule = schedules(config["seed"]["root"],
                         development_repeats=method["schedule"]["development_role_repeats"],
                         final_repeats=method["final_evaluation"]["role_repeats"])
    manifest = {"method": method, "schedule": schedule, "teams": registry["teams"], "config": config,
                "source_sha256": evidence["source_sha256"]}
    schema = InputSchema()
    sample = schema.deserialize(read(FIXTURE))
    require(len(sample.commands) >= 2, "Synthetic input must offer a choice")

    results = {}
    for name, descriptor in spec["models"].items():
        path = MODELS / Path(descriptor["path"]).name
        model, metadata = load_evaluation_snapshot(path, manifest, schema,
                                                   expected_sha256=descriptor["sha256"], method=name)
        require(metadata["model_version"] == descriptor["model_version"], "Expected model weight hash differs")
        with torch.inference_mode():
            scores = model([sample])["logits"][0]
        require(len(scores) == len(sample.commands) and bool(torch.isfinite(scores).all()), "Invalid model scores")
        results[name] = {"weight_sha256": metadata["model_version"], "action": sample.commands[int(scores.argmax())]}
    print(json.dumps({"status": "passed", "scope": "synthetic_input", "candidate_actions": len(sample.commands),
                      "models": results}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
