"""Check installed runtimes and execute tiny workloads; not a benchmark."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import platform
from datetime import datetime

import numpy as np

from instinct.server import ROOT


def torch_checks() -> dict:
    if importlib.util.find_spec("torch") is None:
        return {"status": "not_installed", "install": "uv sync --extra learning --locked"}
    try:
        import torch

        result = {"version": torch.__version__, "devices": {}}
        for device in ["cpu", "xpu"]:
            if device == "xpu" and not torch.xpu.is_available():
                result["devices"][device] = {"status": "unavailable"}
                continue
            try:
                torch.manual_seed(42)
                model = torch.nn.Linear(8, 4).to(device)
                x = torch.ones((2, 8), device=device)
                optimizer = torch.optim.SGD(model.parameters(), lr=0.01)
                before = model(x).square().mean()
                optimizer.zero_grad()
                before.backward()
                optimizer.step()
                after = model(x).square().mean()
                first, last = before.item(), after.item()
                if not np.isfinite(last) or not last < first:
                    raise AssertionError("Tiny optimization step did not reduce loss")
                result["devices"][device] = {
                    "status": "passed", "loss_before": first, "loss_after": last,
                    "name": torch.xpu.get_device_name(0) if device == "xpu" else platform.processor(),
                    "check": "Linear forward, backward and SGD step",
                }
            except Exception as error:
                result["devices"][device] = {"status": "failed", "error": str(error)}
        return result
    except Exception as error:
        return {"status": "failed", "error": str(error)}


def openvino_checks() -> dict:
    if importlib.util.find_spec("openvino") is None:
        return {"status": "not_installed", "install": "uv sync --extra npu --locked"}
    try:
        import openvino as ov
        from openvino import opset13 as ops

        core = ov.Core()
        devices = core.available_devices
        parameter = ops.parameter([1, 8], np.float32, name="state")
        weights = np.arange(32, dtype=np.float32).reshape(8, 4) / 32
        output = ops.relu(ops.matmul(parameter, ops.constant(weights), False, False))
        model = ov.Model([output], [parameter], "instinct_device_check")
        x = np.arange(8, dtype=np.float32).reshape(1, 8) / 8
        reference = np.maximum(x @ weights, 0)
        result = {"version": ov.__version__, "available_devices": devices, "devices": {}}
        for device in ["CPU", "GPU", "NPU"]:
            if not any(d.split(".")[0] == device for d in devices):
                result["devices"][device] = {"status": "unavailable"}
                continue
            try:
                compiled = core.compile_model(model, device, {"PERFORMANCE_HINT": "LATENCY"})
                actual = compiled([x])[0]
                np.testing.assert_allclose(actual, reference, rtol=0.01, atol=0.01)
                result["devices"][device] = {
                    "status": "passed", "name": core.get_property(device, "FULL_DEVICE_NAME"),
                    "max_absolute_error": float(np.max(np.abs(actual - reference))),
                    "check": "Static MatMul and ReLU, explicit target, compared to NumPy",
                }
            except Exception as error:
                result["devices"][device] = {"status": "failed", "error": str(error)}
        return result
    except Exception as error:
        return {"status": "failed", "error": str(error)}


def main():
    report = {
        "checked_at": datetime.now().astimezone().isoformat(),
        "python": platform.python_version(), "os": platform.platform(),
        "poke_env": importlib.metadata.version("poke-env"),
        "numpy": np.__version__, "pytorch": torch_checks(), "openvino": openvino_checks(),
        "limitations": "Tiny runtime checks only; no Transformer support, latency or power claim",
    }
    path = ROOT / "work/environment-check.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report: {path}")


if __name__ == "__main__":
    main()
