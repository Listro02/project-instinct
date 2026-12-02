"""Check padding effects on synthetic decision losses/gradients, not game training."""

from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

import torch
from torch import nn
from torch.nn.utils.rnn import pad_sequence

from check_variable_length_model import CASES, WIDTHS, Probe


ATOL, RTOL = 5e-6, 2e-4


def snapshot_gradients(model):
    result = {}
    for name, parameter in model.named_parameters():
        assert parameter.grad is not None and torch.isfinite(parameter.grad).all().item(), name
        result[name] = parameter.grad.detach().cpu().clone()
    return result


def max_gradient_difference(left, right):
    return max(float((left[name] - right[name]).abs().max().item()) for name in left)


def check_device(device):
    torch.manual_seed(0)
    model = Probe().to(device).train()  # Probe dropout=0: isolate padding, not RNG changes.
    records, candidates, lengths = [], [], []
    for counts in CASES:
        records.append({
            kind: torch.randn(count, WIDTHS[kind]).to(device)
            for kind, count in zip(WIDTHS, counts, strict=True)
        })
        candidates.append(list(range(counts[0], counts[0] + counts[1])))
        lengths.append(sum(counts))
    labels = [0, 1, 2]

    # Reference: three independent decisions with equal decision weights.
    model.zero_grad(set_to_none=True)
    losses = []
    for index, raw in enumerate(records):
        sequence = model.project(raw).unsqueeze(0)
        mask = torch.zeros((1, lengths[index]), dtype=torch.bool, device=device)
        logits = model(sequence, mask, [candidates[index]])
        losses.append(nn.functional.cross_entropy(logits, torch.tensor([labels[index]], device=device)))
    reference_loss = torch.stack(losses).mean()
    reference_loss.backward()
    reference_value = float(reference_loss.item())
    reference_gradients = snapshot_gradients(model)

    def batched(*, extra_rows=0, padding_value=0.0, use_mask=True):
        model.zero_grad(set_to_none=True)
        batch = pad_sequence([model.project(raw) for raw in records], batch_first=True)
        if extra_rows:
            batch = nn.functional.pad(batch, (0, 0, 0, extra_rows))
        mask = torch.arange(batch.shape[1], device=device)[None, :] >= torch.tensor(lengths, device=device)[:, None]
        batch = batch.masked_fill(mask.unsqueeze(-1), padding_value)
        supplied_mask = mask if use_mask else torch.zeros_like(mask)
        logits = model(batch, supplied_mask, candidates)
        loss = nn.functional.cross_entropy(logits, torch.tensor(labels, device=device))
        assert torch.isfinite(loss).item()
        input_gradients = torch.autograd.grad(loss, batch, retain_graph=True)[0].detach().cpu()
        # Host boolean indexing avoids the separately recorded local XPU index discrepancy.
        padding_gradients = input_gradients[mask.cpu()]
        padding_gradient_max = float(padding_gradients.abs().max().item())
        loss.backward()
        return float(loss.item()), snapshot_gradients(model), padding_gradient_max

    padded_loss, padded_gradients, padded_input_gradient = batched()
    extended_loss, extended_gradients, extended_input_gradient = batched(extra_rows=5, padding_value=100.0)
    for name in reference_gradients:
        torch.testing.assert_close(padded_gradients[name], reference_gradients[name], atol=ATOL, rtol=RTOL)
        torch.testing.assert_close(extended_gradients[name], reference_gradients[name], atol=ATOL, rtol=RTOL)
    torch.testing.assert_close(torch.tensor(padded_loss), torch.tensor(reference_value), atol=ATOL, rtol=RTOL)
    torch.testing.assert_close(torch.tensor(extended_loss), torch.tensor(reference_value), atol=ATOL, rtol=RTOL)
    assert padded_input_gradient == 0.0 and extended_input_gradient == 0.0

    # Negative control: omitting the attention padding mask should change this example.
    unmasked_loss, unmasked_gradients, unmasked_input_gradient = batched(use_mask=False)
    unmasked_gradient_difference = max_gradient_difference(reference_gradients, unmasked_gradients)
    assert unmasked_gradient_difference > ATOL and unmasked_input_gradient > 0
    return {
        "device": str(device),
        "device_name": torch.xpu.get_device_name(device) if device.type == "xpu" else platform.processor(),
        "status": "targeted_padding_learning_checks_passed",
        "reference_mean_individual_loss": reference_value,
        "padded_batch_loss": padded_loss,
        "extended_padding_value_100_loss": extended_loss,
        "padded_vs_reference_gradient_max_abs": max_gradient_difference(reference_gradients, padded_gradients),
        "extended_vs_reference_gradient_max_abs": max_gradient_difference(reference_gradients, extended_gradients),
        "padded_input_gradient_max_abs": padded_input_gradient,
        "extended_padded_input_gradient_max_abs": extended_input_gradient,
        "unmasked_negative_control": {
            "loss": unmasked_loss,
            "parameter_gradient_max_abs_difference": unmasked_gradient_difference,
            "padded_input_gradient_max_abs": unmasked_input_gradient,
        },
    }


def main():
    torch.set_num_threads(1)
    devices = [torch.device("cpu")]
    if torch.xpu.is_available():
        devices.append(torch.device("xpu"))
    root = Path(__file__).resolve().parents[1]
    result = {
        "date": "2026-11-23", "scope": "synthetic padding loss/gradient equivalence only",
        "command": "uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_padding_learning.py",
        "python": platform.python_version(), "platform": platform.platform(),
        "torch": torch.__version__, "seed": 0,
        "tolerance": {"atol": ATOL, "rtol": RTOL},
        "probe_configuration_not_adopted": {
            "record_lengths": [sum(c) for c in CASES], "candidate_counts": [c[1] for c in CASES],
            "d_model": 16, "heads": 2, "layers": 1, "feedforward": 32, "dropout": 0,
            "norm_first": True, "positions_refs_real_records": "not included",
        },
        "results": [check_device(device) for device in devices],
        "source_sha256": {
            name: hashlib.sha256((root / "scripts" / name).read_bytes()).hexdigest()
            for name in ("check_padding_learning.py", "check_variable_length_model.py")
        },
        "limitations": "No optimizer update/convergence, battle/RL training, real observation/ref pipeline, "
                        "dropout behavior, length/latency limits, or NPU/export validation. "
                        "Prior local XPU boolean-index discrepancy remains unresolved and is avoided in validation.",
    }
    output = root / "docs/validation/2026-11-23-padding-learning.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
