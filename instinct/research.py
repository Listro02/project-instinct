"""Build and validate a research plan manifest; never execute battles or training."""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import json
from itertools import combinations
from pathlib import Path
import platform
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path("config/research/run-v7.json")
SPLITS = {
    "train": ["T01", "T26", "T10", "T18", "T03", "T15", "T11", "T27"],
    "development": ["T09", "T29", "T16", "T04"],
    "final": ["T22", "T02", "T19", "T08"],
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def local(root, name):
    path = (root / name).resolve()
    require(path.is_relative_to(root.resolve()), f"Path outside repository: {name}")
    require(path.is_file(), f"Missing file: {name}")
    return path


def pinned(root, entry):
    require(set(entry) == {"path", "sha256", "version_key", "version"}, "Invalid component pin")
    path = local(root, entry["path"])
    require(sha(path) == entry["sha256"], f"SHA256 mismatch: {entry['path']}")
    value = read(path)
    require(value[entry["version_key"]] == entry["version"], f"Version mismatch: {path.name}")
    return value


def derive_seed(root_seed, domain, *identity, engine=False):
    """Typed JSON + SHA256 avoids Python hash randomization and ambiguous joins."""
    raw = hashlib.sha256(canonical(["instinct-seed-v1", root_seed, domain, list(identity)])).digest()
    if engine:
        return [int.from_bytes(raw[i:i + 2], "big") for i in range(0, 8, 2)]
    return int.from_bytes(raw[:8], "big") & ((1 << 63) - 1)


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", f"safe.directory={root.as_posix()}", *args], cwd=root,
        text=True, stderr=subprocess.DEVNULL, timeout=20,
    ).strip()


def runtime_versions(root, engine):
    server = root / engine["directory"]
    require(git(server, "rev-parse", "HEAD") == engine["revision"], "Installed Showdown revision mismatch")
    require(not git(server, "status", "--porcelain", "--untracked-files=no"), "Modified tracked Showdown files")
    require(importlib.metadata.version("poke-env") == "0.16.1", "Expected poke-env 0.16.1")
    require(platform.python_version_tuple()[:2] == ("3", "12"), "Expected Python 3.12")
    dist = importlib.metadata.distribution("poke-env")
    baseline = Path(dist.locate_file("poke_env/player/baselines.py"))
    try:
        commit = git(root, "rev-parse", "HEAD")
    except subprocess.CalledProcessError:
        commit = None
    return {
        "python": platform.python_version(), "poke_env": dist.version,
        "torch": importlib.metadata.version("torch"),
        "node": subprocess.check_output(["node", "--version"], text=True, timeout=10).strip(),
        "showdown_revision": engine["revision"], "showdown_tracked_clean": True,
        "original_baselines_sha256": sha(baseline),
        "project_commit": commit,
        "project_status": git(root, "status", "--porcelain", "--untracked-files=normal").splitlines(),
        "note": "Observed package versions and source hashes; not a device or model readiness check",
    }


def check_teacher(root):
    tree = ast.parse(local(root, "instinct/arena.py").read_text(encoding="utf-8"))
    wrappers = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "RecordedHeuristics"]
    require(len(wrappers) == 1 and [ast.unparse(b) for b in wrappers[0].bases] ==
            ["RecordedPolicy", "SimpleHeuristicsPlayer"], "Original teacher wrapper mismatch")
    require(all(isinstance(n, (ast.Pass, ast.Expr)) for n in wrappers[0].body), "Teacher wrapper overrides upstream behavior")
    registries = [n.value for n in tree.body if isinstance(n, ast.Assign) and
                  any(isinstance(t, ast.Name) and t.id == "POLICIES" for t in n.targets)]
    require(len(registries) == 1 and isinstance(registries[0], ast.Dict), "Missing policy registry")
    aliases = {ast.literal_eval(k): ast.unparse(v) for k, v in zip(registries[0].keys, registries[0].values)}
    require(aliases.get("simple_heuristics") == "RecordedHeuristics", "Original teacher alias mismatch")


def check_teams(root, registry):
    require(registry["version"] == "research-teams-1" and registry["splits"] == SPLITS, "Adopted split mismatch")
    teams = registry["teams"]
    expected = {t for split in SPLITS.values() for t in split}
    require(len(teams) == 16 and {t["id"] for t in teams} == expected, "Expected 16 unique selected teams")
    groups = {"A": ["T01", "T26", "T09", "T22"], "B": ["T10", "T18", "T29", "T02"],
              "C": ["T03", "T15", "T16", "T19"], "D": ["T11", "T27", "T04", "T08"]}
    for team in teams:
        require(team["group"] in groups and team["id"] in groups[team["group"]], "Team group mismatch")
        require(team["split"] in SPLITS and team["id"] in SPLITS[team["split"]], "Team split mismatch")
        path = local(root, team["team_file"])
        require(sha(path) == team["sha256"], f"Team bytes changed: {team['id']}")
        catalog = read(local(root, team["catalog"]))
        source = next(t for t in catalog["candidates"] if t["id"] == team["id"])
        for key in ("team_file", "sha256", "roster", "source"):
            require(team[key] == source[key], f"Catalog mismatch: {team['id']}/{key}")
        require(source["validator"]["status"] == "passed" and source["original_sets_modified"] is False,
                f"Unvalidated or modified source: {team['id']}")
        headers = [block.splitlines()[0].strip() for block in path.read_text(encoding="utf-8-sig").strip().split("\n\n") if block.strip()]
        require(len(headers) == 6 and headers == team["ordered_set_headers"], f"Team order mismatch: {team['id']}")
        require(team["lead_slot"] == 1 and team["lead"] == team["roster"][0], "Initial lead mismatch")
    return teams


def final_conditions(root_seed, repeats):
    """Paired final conditions; method/weights never enter shared opponent seeds."""
    games = []
    for a in SPLITS['final']:
        for b in SPLITS['final']:
            if a == b:
                continue
            for repeat in range(1, repeats+1):
                identity = (a,b,repeat)
                common = dict(engine=derive_seed(root_seed,'final_engine',*identity,engine=True),
                              p2_policy=derive_seed(root_seed,'final_teacher',*identity,'p2'))
                for method, checkpoint in [('original',None),('bc','bc-selected'),('bc_rl','rl-selected')]:
                    original = method == 'original'
                    games.append(dict(id=f'final_combat/{method}/{a}-{b}/r{repeat}',phase='final_combat',
                        evaluation_method=method,cycle=0,batch=0,repeat=repeat,
                        p1=dict(team=a,policy='simple_heuristics' if original else 'candidate_transformer'),
                        p2=dict(team=b,policy='simple_heuristics'),collect_sides=[],checkpoint=checkpoint,
                        selection='upstream_original' if original else 'argmax',
                        seeds=dict(common,p1_policy=derive_seed(root_seed,'final_teacher',*identity,'p1') if original else None)))
    return games


def schedules(root_seed, *, development_repeats=2, final_repeats=0):
    def battle(phase, first, second, repeat, *, cycle=0, batch=0, checkpoint=None):
        identity = (phase, cycle, first, second, repeat)
        teacher_both = phase.startswith("bc_")
        training = phase == "rl_train"
        return {
            "id": f"{phase}/c{cycle}/{first}-{second}/r{repeat}", "phase": phase,
            "cycle": cycle, "batch": batch, "repeat": repeat,
            "p1": {"team": first, "policy": "simple_heuristics" if teacher_both else "candidate_transformer"},
            "p2": {"team": second, "policy": "simple_heuristics"},
            "collect_sides": ["p1", "p2"] if teacher_both else (["p1"] if training else []),
            "checkpoint": checkpoint,
            "selection": "upstream_original" if teacher_both else ("categorical" if training else "argmax"),
            "seeds": {
                "engine": derive_seed(root_seed, "engine", *identity, engine=True),
                "p1_policy": derive_seed(root_seed, "teacher", *identity, "p1") if teacher_both else
                             (derive_seed(root_seed, "model_action", *identity, "p1") if training else None),
                "p2_policy": derive_seed(root_seed, "teacher", *identity, "p2"),
            },
        }

    def bc(phase, split):
        return [battle(phase, a, b, repeat) for a, b in combinations(SPLITS[split], 2) for repeat in range(1, 6)]

    train, development = bc("bc_train", "train"), bc("bc_development", "development")
    # A shared condition set, referenced by every checkpoint, is intentional.
    evaluation = [battle("development_combat", a, b, r) for a in SPLITS["development"]
                  for b in SPLITS["development"] if a != b for r in range(1,development_repeats+1)]
    batches, events = [], [{"kind": "evaluate", "checkpoint": "bc-selected", "conditions": "development_combat"}]
    checkpoint = "bc-selected"
    for cycle in range(1, 6):
        for offset in range(1, 8):
            output = f"rl-c{cycle:02d}-b{offset:02d}"
            games = [battle("rl_train", a, SPLITS["train"][(i + offset) % 8], 1,
                            cycle=cycle, batch=offset, checkpoint=checkpoint)
                     for i, a in enumerate(SPLITS["train"])]
            batches.append({"cycle": cycle, "batch": offset, "checkpoint_in": checkpoint, "checkpoint_out": output,
                            "update_epochs": 2, "battles": games,
                            "shuffle_seeds": [derive_seed(root_seed, "rl_shuffle", cycle, offset, e) for e in (1, 2)]})
            events.append({"kind": "collect_then_update", "cycle": cycle, "batch": offset})
            checkpoint = output
        events.append({"kind": "evaluate", "checkpoint": checkpoint, "conditions": "development_combat"})
    result = {"bc_train": train, "bc_development": development, "rl_batches": batches,
              "development_combat": evaluation, "rl_events": events,
              "learning_seeds": {domain: derive_seed(root_seed, domain) for domain in
                                 ("actor_initialization", "bc_shuffle", "bc_dropout")}}
    if final_repeats:
        result['final_combat'] = final_conditions(root_seed,final_repeats)
    validate_schedule(result,development_repeats=development_repeats,final_repeats=final_repeats,root_seed=root_seed)
    return result


def validate_schedule(schedule, *, development_repeats=2, final_repeats=0, root_seed=None):
    require(len(schedule["bc_train"]) == 140 and len(schedule["bc_development"]) == 30, "BC counts mismatch")
    for phase, split in (("bc_train", "train"), ("bc_development", "development")):
        expected = {(a, b, r) for a, b in combinations(SPLITS[split], 2) for r in range(1, 6)}
        actual = {(g["p1"]["team"], g["p2"]["team"], g["repeat"]) for g in schedule[phase]}
        require(actual == expected, f"Missing/duplicate/unexpected unordered BC condition: {phase}")
        require(all(g["collect_sides"] == ["p1", "p2"] and
                    all(g[s]["policy"] == "simple_heuristics" for s in ("p1", "p2"))
                    for g in schedule[phase]), "BC must collect both original teacher sides")
    batches = schedule["rl_batches"]
    require(len(batches) == 35, "RL batch count mismatch")
    checkpoint = "bc-selected"
    expected_events = [{"kind": "evaluate", "checkpoint": checkpoint, "conditions": "development_combat"}]
    for cycle in range(1, 6):
        selected = [b for b in batches if b["cycle"] == cycle]
        require(len(selected) == 7, "RL cycle must have seven batches")
        pairs = []
        require([b["batch"] for b in selected] == list(range(1, 8)), "RL batch order mismatch")
        for batch in selected:
            games = batch["battles"]
            require(len(games) == 8 and batch["update_epochs"] == 2, "RL batch size or epoch mismatch")
            require(batch["checkpoint_in"] == checkpoint and all(g["checkpoint"] == checkpoint for g in games),
                    "Collection checkpoint chain mismatch")
            require(all(g["collect_sides"] == ["p1"] and g["p1"]["policy"] == "candidate_transformer" and
                        g["p2"]["policy"] == "simple_heuristics" and g["selection"] == "categorical" for g in games),
                    "RL role or collection selection mismatch")
            checkpoint = batch["checkpoint_out"]
            expected_events.append({"kind": "collect_then_update", "cycle": cycle, "batch": batch["batch"]})
            for side in ("p1", "p2"):
                require(sorted(g[side]["team"] for g in games) == sorted(SPLITS["train"]), "RL role imbalance")
            pairs.extend((g["p1"]["team"], g["p2"]["team"]) for g in games)
        require(len(set(pairs)) == 56 and all(a != b for a, b in pairs), "RL duplicate/self role")
        expected_events.append({"kind": "evaluate", "checkpoint": checkpoint, "conditions": "development_combat"})
    require(schedule["rl_events"] == expected_events, "RL evaluation/update event order mismatch")
    eval_games = schedule["development_combat"]
    require(len(eval_games) == 12*development_repeats and len({(g["p1"]["team"], g["p2"]["team"], g["repeat"]) for g in eval_games}) == 12*development_repeats,
            "Development combat condition mismatch")
    require({(g["p1"]["team"], g["p2"]["team"], g["repeat"]) for g in eval_games} ==
            {(a, b, r) for a in SPLITS["development"] for b in SPLITS["development"] if a != b for r in range(1,development_repeats+1)},
            "Development roles/repeats mismatch")
    require(all(g["collect_sides"] == [] and g["selection"] == "argmax" and g["checkpoint"] is None
                for g in eval_games), "Evaluation conditions must be reusable and excluded from learning")
    all_games = schedule["bc_train"] + schedule["bc_development"] + eval_games + [g for b in batches for g in b["battles"]]
    require(len({g["id"] for g in all_games}) == len(all_games), "Duplicate battle ID")
    require(len({tuple(g["seeds"]["engine"]) for g in all_games}) == len(all_games), "Engine seed collision")
    scalar_seeds = [s for g in all_games for k, s in g["seeds"].items() if k != "engine" and s is not None]
    scalar_seeds += list(schedule["learning_seeds"].values()) + [s for b in batches for s in b["shuffle_seeds"]]
    require(len(set(scalar_seeds)) == len(scalar_seeds), "Scalar seed collision")
    for game in all_games:
        require(len(game["seeds"]["engine"]) == 4 and all(type(v) is int and 0 <= v < 65536
                for v in game["seeds"]["engine"]), "Invalid four-word engine seed")
        split = "development" if game["phase"] in ("bc_development", "development_combat") else "train"
        require(all(game[s]["team"] in SPLITS[split] for s in ("p1", "p2")), "Split leakage in schedule")
    if final_repeats:
        require(root_seed is not None and schedule.get('final_combat') == final_conditions(root_seed,final_repeats),
                'Final roles/policies/shared seeds differ')
        final = schedule['final_combat']
        require(len(final)==36*final_repeats and len({g['id'] for g in final})==len(final), 'Final count/IDs differ')
        require(len({tuple(g['seeds']['engine']) for g in final})==12*final_repeats, 'Final role engine collision')
        require(not ({g['id'] for g in final} & {g['id'] for g in all_games}), 'Final ID leakage')
        require(not ({tuple(g['seeds']['engine']) for g in final} &
                     {tuple(g['seeds']['engine']) for g in all_games}), 'Final engine seed leakage')
        final_scalar={s for g in final for k,s in g['seeds'].items() if k!='engine' and s is not None}
        require(len(final_scalar)==24*final_repeats, 'Final role teacher collision')
        require(not final_scalar.intersection(scalar_seeds), 'Final teacher seed leakage')
    else:
        require(not schedule.get('final_combat'), 'Unexpected final conditions')


def validate_evaluation_protocol(method):
    """Fail closed on drift from the adopted reporting/latency specification."""
    reporting = method['evaluation_reporting']
    require(reporting['primary']=='win_rate_W_over_N' and
            reporting['secondary']=='mean_battle_result_W_minus_L_over_N' and
            reporting['counts']==['wins','losses','draws','normal_completed','planned'],
            'Adopted battle metrics differ')
    require(reporting['per_role']==['wins','losses','draws','mean_battle_result'] and
            reporting['incomplete']=='preserve_partial_exclude_from_complete_headline' and
            reporting['headline_requires_all_conditions'] is True, 'Reporting aggregation differs')
    require(reporting['uncertainty']==dict(method='wilson',confidence=0.95,scope='overall_win_rate_only',
              interpretation='exploratory_fixed_model_fixed_schedule_binomial_approximation') and
            reporting['hypothesis_testing'] is False and reporting['bootstrap'] is False,
            'Uncertainty reporting differs')
    latency = method['latency_evaluation']
    require((latency['max_states'],latency['states_per_role_max'],latency['preparation_calls_per_state_method'],
             latency['measured_calls_per_state_method'])==(24,2,1,3), 'Adopted latency counts differ')
    require(latency['source_phase']=='bc_development' and latency['source_repeat']==1 and
            latency['source_policies']=='original_teacher_both_sides' and
            latency['minimum_candidates']==2 and latency['accepted_choices_only'] is True and
            latency['selection_indices']==['first','len//2'] and
            latency['deduplicate']=='same_decision_within_role' and
            latency['missing_states']=='report_count_and_reason_no_new_battles', 'Latency selection differs')
    require(latency['primary_summary']=='median_of_state_medians' and
            latency['secondary_summaries']==['p95_all_measured_calls_per_method','max_all_measured_calls_per_method'] and
            latency['quantile_method']=='linear' and
            latency['clock']=='perf_counter_ns' and latency['unit']=='milliseconds', 'Latency summaries differ')
    require(latency['boundary']=='public_state_and_candidates_ready_to_normalized_action_return_including_policy_preprocessing' and
            latency['excluded']==['state_replay_and_reset','network_and_server_wait','disk_logging','initial_model_load','preparation_calls'] and
            latency['learning_prepared_cache'] is False and latency['reset_state_and_rng_each_call'] is True and
            latency['freeze_samples_before_timing'] is True and latency['automatic_expansion'] is False,
            'Latency timing boundary differs')


def build_manifest(config_path=DEFAULT, *, root=ROOT, verify_runtime=True):
    root = root.resolve()
    config_path = local(root, config_path)
    config = read(config_path)
    require(set(config) == {"version", "purpose", "seed", "teacher", "components", "design_authority", "pending"}, "Unknown research option")
    require(config["version"] in {"research-run-1","research-run-2","research-run-3","research-run-4","research-run-5","research-run-6","research-run-7"} and config["purpose"] == "research_plan_only", "Invalid research profile")
    require(config["teacher"] == {"alias": "simple_heuristics", "package": "poke-env", "version": "0.16.1",
                                  "class": "poke_env.player.baselines.SimpleHeuristicsPlayer"}, "Original teacher required")
    require(set(config["seed"]) == {"root", "algorithm", "status"} and type(config["seed"]["root"]) is int and
            0 <= config["seed"]["root"] < 2 ** 63 and config["seed"]["algorithm"] == "sha256-json-v1", "Invalid seed definition")
    expected_components = {"teams", "method", "input", "effect_schema", "effects", "vectorization", "encoder"}
    require(set(config["components"]) in (expected_components, expected_components | {"runtime"}), "Missing/extra component")
    components = {key: pinned(root, entry) for key, entry in config["components"].items()}
    if "runtime" in components:
        for name, expected in components["runtime"]["source_sha256"].items():
            require(sha(local(root, name)) == expected, f"Runtime component dependency mismatch: {name}")
    method = components["method"]
    require(method["version"] in {"research-method-1","research-method-2","research-method-3","research-method-4","research-method-5","research-method-6","research-method-7"}, "Unknown method version")
    final_budget = method['version'] == 'research-method-7'
    protocol = method['version'] in {'research-method-6','research-method-7'}
    shortened_bc = method['version'] in {'research-method-5','research-method-6','research-method-7'}
    reduced = method['version'] in {'research-method-4','research-method-5','research-method-6','research-method-7'}
    if method['version'] in {'research-method-3','research-method-4','research-method-5','research-method-6','research-method-7'}:
        require(method['execution'] == dict(device='cpu', dtype='float32', cpu_threads=2,
                                            accelerator_validation='deferred'), 'CPU execution profile differs')
        limits = method['limits']
        require((limits['bc_training_review_seconds'], limits['rl_cumulative_seconds'],
                 limits['new_bc_rl_artifacts_limit_gib'], limits['new_lineage_artifacts_planning_gib']) ==
                (21600 if shortened_bc else 108000, 21600, 35, 25), 'Adopted CPU budget differs')
        require(limits['artifact_total_roots'] == ['work/learning-runs', 'work/research-runs'],
                'Shared artifact roots differ')
    for role, key in (("input", "contract"), ("effect_schema", "effects"), ("effects", "effects"),
                      ("vectorization", "vectorization"), ("encoder", "encoder")):
        require(config["components"][role]["version"] == method["input"][key], f"Method component version mismatch: {role}")
    require(method["schedule"] == {"bc_train_repeats": 5, "bc_development_repeats": 5, "rl_cycles_max": 5,
                                   "rl_completed_battles_per_batch": 8, "rl_update_epochs": 2,
                                   "development_role_repeats": 1 if reduced else 2}, "Schedule differs from adopted design")
    if reduced:
        require(method['replication']['training_lineages']==1 and method['final_evaluation']['role_repeats']==3,
                'Adopted repetition counts differ')
        require(method['final_evaluation']['methods']==['original','bc','bc_rl'] and
                method['final_evaluation']['evaluated_side']=='p1' and
                method['final_evaluation']['opponent']=='simple_heuristics', 'Final comparison differs')
    if shortened_bc:
        require(method['bc']['max_epochs']==6, 'Adopted BC epoch cap differs')
    if protocol:
        validate_evaluation_protocol(method)
    if final_budget:
        require(method['limits']['final_cumulative_seconds']==3600 and
                method['limits']['final_budget_includes']==[
                    'final_checkpoint_load_and_setup','public_state_replay_and_sample_freezing',
                    'final_combat','latency_preparation_and_measurement','aggregation_and_storage','resume_setup'],
                'Adopted final cumulative budget differs')
    teams = check_teams(root, components["teams"])
    check_teacher(root)
    engine = read(local(root, "config/showdown.json"))
    require(engine["format"] == "gen4ou" and engine["revision"] == components["effect_schema"]["revision"], "Engine/definition mismatch")
    require(components["effects"]["schema_sha256"] == config["components"]["effect_schema"]["sha256"], "Effect schema link mismatch")
    for path, expected in components["vectorization"]["source_files"].items():
        require(sha(local(root, path)) == expected, f"Vectorization dependency mismatch: {path}")
    require(components["encoder"]["input_vectorization"] == config["components"]["vectorization"]["path"], "Encoder vectorization mismatch")
    require(components["input"]["revision"] == engine["revision"], "Input contract engine mismatch")
    for key, value in method["input"]["dimensions"].items():
        require(components["vectorization"]["dimensions"][key] == value, f"Vector dimension mismatch: {key}")
    require(components["encoder"]["d_model"] == components["vectorization"]["dimensions"]["record"] and
            components["encoder"]["positional_encoding"] is False and method["input"]["position_encoding"] is False,
            "Encoder width or position convention mismatch")
    evidence = {config_path.relative_to(root).as_posix(): sha(config_path), "config/showdown.json": sha(root / "config/showdown.json")}
    for entry in config["components"].values():
        evidence[entry["path"]] = entry["sha256"]
    for team in teams:
        for key in ("team_file", "catalog"):
            evidence[team[key]] = sha(local(root, team[key]))
    for directory in ("instinct", "tests"):
        for path in sorted((root / directory).glob("*")):
            if path.suffix in (".py", ".cjs"):
                evidence[path.relative_to(root).as_posix()] = sha(path)
    for name in ("pyproject.toml", "uv.lock", "config/showdown-local.cjs"):
        evidence[name] = sha(local(root, name))
    for name in set(config["design_authority"] + method["authorities"]):
        evidence[name] = sha(local(root, name))
    schedule = schedules(config["seed"]["root"],development_repeats=1 if reduced else 2,final_repeats=3 if reduced else 0)
    manifest = {
        "version": "research-manifest-1", "status": "CONFIGURATION_VALIDATED_NOT_EXECUTABLE",
        "plan_id": f"research-v{config['version'].rsplit('-',1)[-1]}-seed{config['seed']['root']}",
        "purpose": config["purpose"], "config": config, "teams": teams, "method": method,
        "engine": engine, "schedule": schedule, "source_sha256": evidence,
        "versions": runtime_versions(root, engine) if verify_runtime else {"runtime_check": "skipped_for_unit_tests"},
        "counts": {"teams": 16, "train_teams": 8, "development_teams": 4, "final_teams": 4,
                   "bc_train_battles": 140, "bc_development_battles": 30, "rl_roles_per_cycle": 56,
                   "rl_batches": 35, "rl_training_battles_max": 280, "development_battles_per_round": len(schedule['development_combat']),
                   "development_rounds_max": 6, "development_battles_max": 6*len(schedule['development_combat'])},
        "pending": config["pending"],
    }
    if reduced:
        manifest['counts'].update(training_lineages=1,final_roles=12,final_repeats_per_role=3,
                                  final_battles_per_method=36,final_battles_total=len(schedule['final_combat']))
    if protocol:
        latency=method['latency_evaluation']
        count=latency['max_states']*len(method['final_evaluation']['methods'])
        manifest['counts'].update(latency_states_max=latency['max_states'],
            latency_measured_calls_max=count*latency['measured_calls_per_state_method'],
            latency_total_calls_max=count*(latency['measured_calls_per_state_method']+latency['preparation_calls_per_state_method']))
    manifest["manifest_sha256"] = hashlib.sha256(canonical(manifest)).hexdigest()
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT)
    parser.add_argument("--output", type=Path, help="Optional manifest path; existing files are never overwritten")
    args = parser.parse_args()
    try:
        manifest = build_manifest(args.config)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        print(json.dumps({"status": manifest["status"], "counts": manifest["counts"],
                          "manifest_sha256": manifest["manifest_sha256"], "output": str(args.output) if args.output else None,
                          "pending": manifest["pending"]}, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, importlib.metadata.PackageNotFoundError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
