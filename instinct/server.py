"""Install the pinned server or run it on loopback only."""

from __future__ import annotations

import argparse
import json
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "config/showdown.json").read_text(encoding="utf-8"))
SERVER = ROOT / CONFIG["directory"]


def revision() -> str:
    return subprocess.check_output(
        ["git", "-c", f"safe.directory={SERVER.as_posix()}", "rev-parse", "HEAD"],
        cwd=SERVER, text=True,
    ).strip()


def command() -> list[str]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is not installed or not on PATH")
    if revision() != CONFIG["revision"]:
        raise RuntimeError("Showdown revision differs from config/showdown.json")
    if not (SERVER / "dist/server/index.js").exists():
        raise RuntimeError("Server is not built. Run: uv run python -m instinct.server setup")
    expected = (ROOT / "config/showdown-local.cjs").read_bytes()
    if (SERVER / "config/config.js").read_bytes() != expected:
        raise RuntimeError("Local server configuration differs from the tracked template")
    # Run the compiled entry point to avoid an unnecessary build on every launch.
    return [node, "dist/server/index.js", "--no-security"]


def port_open() -> bool:
    try:
        with socket.create_connection((CONFIG["host"], CONFIG["port"]), timeout=0.3):
            return True
    except OSError:
        return False


@contextmanager
def running_server(log_path: Path, seed_plan: Path | None = None):
    if port_open():
        raise RuntimeError("Port 8000 is already in use; stop the existing server first")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    launch = command()
    ready_path = None
    if seed_plan is not None:
        plan = json.loads(seed_plan.read_text(encoding="utf-8"))
        ready_path = Path(plan["output_dir"]) / "ready.json"
        launch = [launch[0], str(ROOT / "instinct/seeded-server.cjs"), str(seed_plan.resolve()), "--no-security"]
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            launch, cwd=SERVER, stdout=log, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            deadline = time.monotonic() + 60
            while not port_open() or (ready_path is not None and not ready_path.exists()):
                if process.poll() is not None:
                    raise RuntimeError(f"Server exited; inspect {log_path}")
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Server did not start; inspect {log_path}")
                time.sleep(0.2)
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def setup() -> None:
    SERVER.parent.mkdir(parents=True, exist_ok=True)
    if not SERVER.exists():
        subprocess.run(["git", "clone", "--no-checkout", CONFIG["repository"], str(SERVER)], check=True)
        subprocess.run(["git", "checkout", "--detach", CONFIG["revision"]], cwd=SERVER, check=True)
    if revision() != CONFIG["revision"]:
        raise RuntimeError("Existing checkout has a different revision; it was not changed")
    npm = shutil.which("npm.cmd" if __import__("os").name == "nt" else "npm")
    if not npm:
        raise RuntimeError("npm is not installed or not on PATH")
    subprocess.run(
        [npm, "ci", "--omit=optional", "--no-audit", "--no-fund", "--cache", str(ROOT / "work/npm-cache")],
        cwd=SERVER, check=True,
    )
    shutil.copyfile(ROOT / "config/showdown-local.cjs", SERVER / "config/config.js")
    subprocess.run([shutil.which("node"), "build"], cwd=SERVER, check=True)
    print(f"Showdown ready: {revision()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "start"])
    args = parser.parse_args()
    if args.action == "setup":
        setup()
    else:
        if port_open():
            raise RuntimeError("Port 8000 is already in use")
        try:
            subprocess.run(command(), cwd=SERVER, check=True)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
