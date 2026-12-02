"""Import/exit and mock-only diagnostics; never collect battles or train models.

Run with the project's locked uv environment. Each case runs in a fresh Python
process, with separate stdout/stderr files and its actual OS return code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "stdlib": ["-c", "print('normal-exit', flush=True)"],
    "torch_import_only": ["-c", "import torch; print(torch.__version__, flush=True)"],
    "collector_import_only": ["-c", "import sys; import scripts.collect_bc_formal_safe; "
                              "print({k: k in sys.modules for k in ['torch', 'torch.xpu', 'poke_env']}, flush=True)"],
    "frozen_cli_mock": ["-c", "import sys; from unittest.mock import patch; "
                        "import scripts.collect_bc_formal_safe as s; "
                        "p=patch.object(s, 'run_collection', return_value={'status':'frozen'}); p.start(); "
                        "sys.argv=['collect_bc_formal_safe.py','resume']; "
                        "code=s.main(); assert code == 0, code; raise SystemExit(code)"],
    "mock_stop_tests": ["-m", "unittest", "tests.test_bc_formal_safe_stop"],
}


def protected_hashes():
    paths = [ROOT / "scripts/collect_bc_formal.py", ROOT / "scripts/collect_bc_formal_safe.py"]
    base = ROOT / "work/research-runs/bc-formal-v2-20261125"
    paths.extend(base / name for name in ("plan.json", "state.json", "active-run.json", "safe-controller-revision.json"))
    data = ROOT / "work/learning-runs/bc-formal-20261125"
    paths.append(data / "dataset-selection.json")
    for split in ("train", "development"):
        directory = data / split
        paths.extend(p for p in directory.iterdir() if p.is_file())
    result = {}
    for path in paths:
        h = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        result[str(path.relative_to(ROOT))] = h.hexdigest()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New diagnostics directory")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 5:
        parser.error("repeats must be between 1 and 5")
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / "work/diagnostics").resolve()):
        parser.error("output must stay under work/diagnostics")
    output.mkdir(parents=True, exist_ok=False)
    before = protected_hashes()
    results = []
    for name, arguments in CASES.items():
        for repeat in range(1, args.repeats + 1):
            command = [sys.executable, *arguments]
            started = time.monotonic()
            with (output / f"{name}-{repeat}.stdout.log").open("wb") as stdout, \
                 (output / f"{name}-{repeat}.stderr.log").open("wb") as stderr:
                try:
                    process = subprocess.run(command, cwd=ROOT, stdout=stdout, stderr=stderr, timeout=60)
                    code = process.returncode
                    result = dict(returncode=code, windows_code_hex=f"0x{code & 0xffffffff:08x}")
                except subprocess.TimeoutExpired:
                    result = dict(returncode=None, status="timeout")
            row = dict(case=name, repeat=repeat, command=command,
                       seconds=time.monotonic() - started, **result)
            results.append(row)
            print(json.dumps(row), flush=True)
    after = protected_hashes()
    report = dict(python=sys.version, executable=sys.executable, results=results,
                  protected_before=before, protected_after=after, protected_unchanged=before == after,
                  scope="imports, mocked CLI result, temporary fake collection fixtures only; no real resume or training")
    (output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if before == after and all(r.get("returncode") == 0 for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
