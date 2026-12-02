"""Synthetic variable-length encoder/readout probe, not the research model."""

from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

import torch
from torch import nn
from torch.nn.utils.rnn import pad_sequence


WIDTHS = {"entity": 5, "action": 4, "effect": 8}
CASES = [(2, 2, 3), (3, 3, 5), (2, 4, 3)]


class Probe(nn.Module):
    def __init__(self):
        super().__init__()
        self.projections = nn.ModuleDict({k: nn.Linear(v, 16) for k, v in WIDTHS.items()})
        self.kinds = nn.Embedding(3, 16)
        layer = nn.TransformerEncoderLayer(
            d_model=16, nhead=2, dim_feedforward=32, dropout=0,
            batch_first=True, norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=1, enable_nested_tensor=False)
        self.score = nn.Linear(16, 1, bias=False)

    def project(self, records):
        return torch.cat([
            self.projections[kind](values) + self.kinds.weight[index]
            for index, (kind, values) in enumerate(records.items())
        ])

    def forward(self, vectors, padding_mask, candidates):
        hidden = self.encoder(vectors, src_key_padding_mask=padding_mask)
        rows = []
        for index, positions in enumerate(candidates):
            if not positions or any(p < 0 or p >= vectors.shape[1] for p in positions):
                raise ValueError("Invalid synthetic candidate mapping")
            if any(padding_mask[index, p].item() for p in positions):
                raise ValueError("Candidate points to padding")
            rows.append(self.score(hidden[index, positions]).squeeze(-1))
        return pad_sequence(rows, batch_first=True, padding_value=float("-inf"))


def check_device(device):
    torch.manual_seed(0)
    model = Probe().to(device)
    records, candidates, lengths = [], [], []
    for counts in CASES:
        records.append({
            kind: torch.randn(count, WIDTHS[kind]).to(device)
            for kind, count in zip(WIDTHS, counts, strict=True)
        })
        entity_count, action_count, _ = counts
        candidates.append(list(range(entity_count, entity_count + action_count)))
        lengths.append(sum(counts))
    lengths_tensor = torch.tensor(lengths, device=device)
    padding_mask = torch.arange(max(lengths), device=device)[None, :] >= lengths_tensor[:, None]
    candidate_mask = torch.arange(max(map(len, candidates)), device=device)[None, :] >= torch.tensor(
        list(map(len, candidates)), device=device
    )[:, None]

    model.eval()
    with torch.no_grad():
        vectors = [model.project(r) for r in records]
        padded = pad_sequence(vectors, batch_first=True)
        logits = model(padded, padding_mask, candidates)
        probabilities = logits.softmax(dim=-1)
        # Check against host-side indexing, independently of device bool-index kernels.
        logits_host = logits.cpu()
        probabilities_host = probabilities.cpu()
        candidate_mask_host = candidate_mask.cpu()
        torch.testing.assert_close(probabilities_host.sum(-1), torch.ones(3))
        expected_padding = probabilities_host[candidate_mask_host]
        assert torch.equal(expected_padding, torch.zeros_like(expected_padding))
        device_boolean_index_matches_host = torch.equal(
            probabilities[candidate_mask].cpu(), expected_padding
        )

        # Change decision B only; A and C must not see its records.
        other_decision = torch.cat([padded[0:1], -2 * padded[1:2] + 0.7, padded[2:3]], dim=0)
        other_logits_host = model(other_decision, padding_mask, candidates).cpu()
        isolation_error = 0.0
        for index in (0, 2):
            count = len(candidates[index])
            torch.testing.assert_close(logits_host[index, :count], other_logits_host[index, :count])
            isolation_error = max(isolation_error, float(
                (logits_host[index, :count] - other_logits_host[index, :count]).abs().max().item()
            ))
        changed_decision_delta = float(
            (logits_host[1, :3] - other_logits_host[1, :3]).abs().max().item()
        )
        assert changed_decision_delta > 1e-6
        solo_errors = []
        for index, sequence in enumerate(vectors):
            solo = model(
                sequence.unsqueeze(0),
                torch.zeros((1, lengths[index]), dtype=torch.bool, device=device),
                [candidates[index]],
            )
            count = len(candidates[index])
            torch.testing.assert_close(logits_host[index, :count], solo[0].cpu(), atol=1e-5, rtol=1e-4)
            solo_errors.append(float((logits_host[index, :count] - solo[0].cpu()).abs().max().item()))

        perturbed = padded.masked_fill(padding_mask.unsqueeze(-1), 100)
        padded_host, perturbed_host, record_mask_host = padded.cpu(), perturbed.cpu(), padding_mask.cpu()
        assert (perturbed_host[record_mask_host] == 100).all().item()
        assert torch.equal(perturbed_host[~record_mask_host], padded_host[~record_mask_host])
        changed = model(perturbed, padding_mask, candidates)
        changed_host = changed.cpu()
        torch.testing.assert_close(
            logits_host[~candidate_mask_host], changed_host[~candidate_mask_host], atol=1e-5, rtol=1e-4
        )
        padding_error = float((logits_host[~candidate_mask_host] - changed_host[~candidate_mask_host]).abs().max().item())

        # The same parameters also accept a later, longer decision input.
        longer = {
            kind: torch.randn(count, WIDTHS[kind]).to(device)
            for kind, count in zip(WIDTHS, (4, 5, 8), strict=True)
        }
        sequence = model.project(longer)
        longer_logits = model(
            sequence.unsqueeze(0), torch.zeros((1, 17), dtype=torch.bool, device=device),
            [list(range(4, 9))],
        )
        assert longer_logits.shape == (1, 5) and torch.isfinite(longer_logits).all().item()

    model.train()
    model.zero_grad(set_to_none=True)
    padded = pad_sequence([model.project(r) for r in records], batch_first=True)
    training_logits = model(padded, padding_mask, candidates)
    input_gradient = torch.autograd.grad(training_logits[0, 0], padded, retain_graph=True)[0]
    cross_decision_gradient = float(input_gradient[1:].abs().max().item())
    assert cross_decision_gradient == 0.0 and input_gradient[0].abs().max().item() > 0
    with torch.no_grad():
        altered = torch.cat([padded[0:1], -2 * padded[1:2] + 0.7, padded[2:3]], dim=0)
        altered_training_host = model(altered, padding_mask, candidates).cpu()
        training_host = training_logits.detach().cpu()
        train_isolation_error = 0.0
        for index in (0, 2):
            count = len(candidates[index])
            torch.testing.assert_close(training_host[index, :count], altered_training_host[index, :count])
            train_isolation_error = max(train_isolation_error, float(
                (training_host[index, :count] - altered_training_host[index, :count]).abs().max().item()
            ))
    loss = nn.functional.cross_entropy(training_logits, torch.tensor([0, 1, 2], device=device))
    assert torch.isfinite(loss).item()
    loss.backward()
    for name, parameter in model.named_parameters():
        assert parameter.grad is not None, name
        assert torch.isfinite(parameter.grad).all().item(), name
    assert model.score.weight.grad.abs().sum().item() > 0
    return {
        "device": str(device),
        "device_name": torch.xpu.get_device_name(device) if device.type == "xpu" else platform.processor(),
        "status": "core_checks_passed" if device_boolean_index_matches_host else "core_checks_passed_with_backend_issue",
        "record_lengths": lengths, "candidate_counts": list(map(len, candidates)),
        "batch_input_shape": list(padded.shape), "batch_logits_shape": list(training_logits.shape),
        "separate_vs_batched_max_abs_error": max(solo_errors),
        "padding_perturbation_max_abs_error": padding_error,
        "other_decision_perturbation_max_abs_error_eval": isolation_error,
        "other_decision_perturbation_max_abs_error_train": train_isolation_error,
        "changed_decision_own_logits_max_abs_delta": changed_decision_delta,
        "output_A_gradient_wrt_other_decision_inputs_max_abs": cross_decision_gradient,
        "valid_logits_for_device_comparison": [
            logits_host[i, :len(c)].tolist() for i, c in enumerate(candidates)
        ],
        "device_boolean_index_matches_host": device_boolean_index_matches_host,
        "expected_padding_values": expected_padding.tolist(),
        "device_boolean_index_values": probabilities[candidate_mask].cpu().tolist(),
        "later_input_shape": [1, 17, 16], "later_logits_shape": list(longer_logits.shape),
        "checks": ["type_specific_projection", "variable_length_forward",
                   "separate_vs_padded_batch", "padding_ignored", "candidate_padding_zero_probability",
                   "probabilities_sum_to_one", "same_weights_new_length", "finite_loss_and_gradients",
                   "cross_decision_isolation_eval_and_train", "cross_decision_input_gradient_zero"],
    }


def main():
    torch.set_num_threads(1)
    devices = [torch.device("cpu")]
    if torch.xpu.is_available():
        devices.append(torch.device("xpu"))
    results = [check_device(device) for device in devices]
    for other in results[1:]:
        for expected, actual in zip(
            results[0]["valid_logits_for_device_comparison"],
            other["valid_logits_for_device_comparison"], strict=True,
        ):
            torch.testing.assert_close(torch.tensor(actual), torch.tensor(expected), atol=1e-5, rtol=1e-4)
    result = {
        "date": "2026-11-22", "scope": "synthetic tensor/API feasibility only",
        "torch_version": torch.__version__, "seed": 0,
        "python_version": platform.python_version(), "platform": platform.platform(),
        "command": "uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_variable_length_model.py",
        "probe_configuration_not_adopted": {
            "d_model": 16, "heads": 2, "layers": 1, "feedforward": 32,
            "dropout": 0, "norm_first": True, "raw_field_widths": WIDTHS,
            "positional_encoding": "not tested", "nested_tensor": False,
        },
        "results": results,
        "cpu_vs_other_device_logits_close": True,
        "backend_observation": "A false device_boolean_index_matches_host indicates a local backend "
                               "boolean advanced-index discrepancy; core mask checks use host references. "
                               "It is not a claim that all device operators are validated.",
        "limitations": "Not real battle records, full field/ref encoding, training convergence, "
                        "RL, performance/latency, maximum length, or NPU/export validation.",
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    output = Path(__file__).resolve().parents[1] / "docs/validation/2026-11-22-variable-length-model.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
