"""Synthetic checks for the adopted encoder core; no dataset or optimizer updates."""
from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

import torch
from torch import nn

SEED = 20261123
ROOT = Path(__file__).resolve().parents[1]
CONFIG = dict(d_model=128, nhead=4, dim_feedforward=512, dropout=0.1,
              activation="relu", layer_norm_eps=1e-5, batch_first=True,
              norm_first=True, bias=True)


class EncoderProbe(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.ModuleList([nn.TransformerEncoderLayer(**CONFIG) for _ in range(3)])
        self.final_norm = nn.LayerNorm(128, eps=1e-5)
        self.score = nn.Linear(128, 1)
        for name, parameter in self.named_parameters():
            if parameter.ndim > 1:
                nn.init.xavier_uniform_(parameter, gain=1.0)
            elif name.endswith("bias"):
                nn.init.zeros_(parameter)
            else:  # LayerNorm scale.
                nn.init.ones_(parameter)

    def forward(self, vectors, record_mask, candidates, candidate_mask):
        hidden = vectors
        for layer in self.layers:
            hidden = layer(hidden, src_key_padding_mask=record_mask, is_causal=False)
        hidden = self.final_norm(hidden)
        selected = hidden.gather(1, candidates[..., None].expand(-1, -1, 128))
        return self.score(selected).squeeze(-1).masked_fill(candidate_mask, float("-inf"))


def max_error(a, b):
    a, b = a.detach().cpu(), b.detach().cpu()
    torch.testing.assert_close(a, b, atol=2e-5, rtol=2e-4)
    return float((a - b).abs().max().item())


def check_device(device, state, vectors, record_mask, candidates, candidate_mask):
    model = EncoderProbe().to(device)
    model.load_state_dict(state)
    model.eval()
    x, rm, cp, cm = [t.to(device) for t in (vectors, record_mask, candidates, candidate_mask)]
    live_candidates = ~candidate_mask  # All boolean result indexing below is on CPU.
    with torch.no_grad():
        logits = model(x, rm, cp, cm)
        baseline = logits.cpu()[live_candidates]
        repeat_error = max_error(baseline, model(x, rm, cp, cm).cpu()[live_candidates])
        changed = model(x.masked_fill(rm[..., None], 1000), rm, cp, cm)
        padding_error = max_error(baseline, changed.cpu()[live_candidates])
        altered = x.clone()
        altered[1] = altered[1] * -3 + 0.7
        other_logits = model(altered, rm, cp, cm).cpu()
        isolation_error = max(max_error(logits.cpu()[i, :n], other_logits[i, :n])
                              for i, n in ((0, 3), (2, 2)))
        assert (logits.cpu()[1, :4] - other_logits[1, :4]).abs().max().item() > 0
        # Preserve complete row vectors; move masks and candidate positions with rows.
        permutation = torch.arange(x.shape[1] - 1, -1, -1, device=device)
        inverse = torch.argsort(permutation)
        remapped = inverse[cp]
        shuffled = model(x.index_select(1, permutation), rm.index_select(1, permutation), remapped, cm)
        permutation_error = max_error(baseline, shuffled.cpu()[live_candidates])
        solo_errors = []
        for i, length in enumerate((11, 19, 8)):
            n = (3, 4, 2)[i]
            solo = model(x[i:i+1, :length], rm[i:i+1, :length], cp[i:i+1, :n], cm[i:i+1, :n])
            solo_errors.append(max_error(logits.cpu()[i, :n], solo.cpu()[0]))
        probabilities = logits.softmax(-1).cpu()
        torch.testing.assert_close(probabilities.sum(-1), torch.ones(3))
        assert torch.equal(probabilities[candidate_mask], torch.zeros_like(probabilities[candidate_mask]))
        # Audit the previously observed device boolean-index discrepancy separately.
        device_boolean_padding = logits.softmax(-1)[cm].cpu()
        host_boolean_padding = probabilities[candidate_mask]
        device_boolean_index_matches_host = torch.equal(device_boolean_padding, host_boolean_padding)

    model.train()
    torch.manual_seed(SEED)
    model.zero_grad(set_to_none=True)
    train_input = x.detach().clone().requires_grad_(True)
    training_logits = model(train_input, rm, cp, cm)
    input_gradient = torch.autograd.grad(training_logits[0, 0], train_input, retain_graph=True)[0]
    cross_decision_gradient = float(input_gradient[1:].abs().max().item())
    padding_gradient = float(input_gradient.masked_fill(~rm[..., None], 0).abs().max().item())
    assert cross_decision_gradient == 0 and padding_gradient == 0
    assert input_gradient[0].abs().max().item() > 0
    loss = nn.functional.cross_entropy(training_logits, torch.tensor([0, 1, 0], device=device))
    assert torch.isfinite(loss).item()
    loss.backward()
    assert all(p.grad is not None and torch.isfinite(p.grad).all().item() for p in model.parameters())
    assert not model.layers[0].self_attn.in_proj_weight.equal(model.layers[1].self_attn.in_proj_weight)
    assert model.layers[0].self_attn.in_proj_weight.data_ptr() != model.layers[1].self_attn.in_proj_weight.data_ptr()
    return dict(device=device, status="core_checks_passed" if device_boolean_index_matches_host else
                "core_checks_passed_with_boolean_index_issue", eval_logits=logits.cpu().tolist(),
                record_lengths=[11, 19, 8], candidates_per_decision=[3, 4, 2],
                eval_repeat_error=repeat_error, padding_value_error=padding_error,
                row_permutation_error=permutation_error, cross_decision_error=isolation_error,
                batch_vs_single_max_error=max(solo_errors), cross_decision_input_gradient=cross_decision_gradient,
                padding_input_gradient=padding_gradient, finite_training_gradients=True,
                independent_layer_parameters=True, dropout_training_probability=0.1,
                dropout_disabled_for_eval=True, device_boolean_index_matches_host=device_boolean_index_matches_host,
                device_boolean_padding_values=device_boolean_padding.tolist(),
                expected_padding_values=host_boolean_padding.tolist())


def main():
    torch.manual_seed(SEED)
    base = EncoderProbe()
    vectors = torch.randn(3, 19, 128)
    record_mask = torch.arange(19)[None] >= torch.tensor([11, 19, 8])[:, None]
    vectors = vectors.masked_fill(record_mask[..., None], 0)
    candidates = torch.tensor([[2, 5, 9, 0], [1, 4, 8, 15], [2, 6, 0, 0]])
    candidate_mask = torch.arange(4)[None] >= torch.tensor([3, 4, 2])[:, None]
    results = []
    for device in ["cpu"] + (["xpu"] if torch.xpu.is_available() else []):
        try:
            results.append(check_device(device, base.state_dict(), vectors, record_mask, candidates, candidate_mask))
        except Exception as exc:
            results.append(dict(device=device, status="failed", error=f"{type(exc).__name__}: {exc}"))
    cpu = next((r for r in results if r["device"] == "cpu" and "eval_logits" in r), None)
    cpu_logits = torch.tensor(cpu["eval_logits"]) if cpu else None
    for r in results:
        if r["device"] != "cpu" and cpu_logits is not None and "eval_logits" in r:
            try:
                r["cpu_eval_logit_max_error"] = max_error(
                    torch.tensor(r["eval_logits"])[~candidate_mask], cpu_logits[~candidate_mask])
            except AssertionError as exc:
                r["status"], r["cpu_comparison_error"] = "failed_cpu_comparison", str(exc)
        r.pop("eval_logits", None)
    output = dict(date="2026-11-23", seed=SEED, torch_version=torch.__version__,
                  python_version=platform.python_version(), platform=platform.platform(),
                  scope="Synthetic encoded rows and encoder/head only; no field/reference semantics, optimizer step, game or performance benchmark.",
                  command="uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_encoder_design.py",
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  adopted_core=dict(d_model=128, layers=3, heads=4, feedforward=512, pre_ln=True, positional_encoding=False),
                  auxiliary_settings_used=dict(activation="relu", dropout=0.1, final_layer_norm=True, eps=1e-5,
                                               matrix_init="xavier_uniform_gain1", bias_init=0, layernorm_scale_init=1),
                  results=results)
    path = ROOT / "docs/validation/2026-11-23-encoder-design-check.json"
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False))
    if any(r["status"].startswith("failed") for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
