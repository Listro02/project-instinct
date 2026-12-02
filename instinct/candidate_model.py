"""Adopted field embeddings -> 128-wide encoder -> shared candidate scores."""
from __future__ import annotations

import torch
from torch import nn

from instinct.model_input import InputSchema, KINDS, KNOWN
from instinct.prepared_input import prepared_for


class DeviceEmbedding(nn.Embedding):
    """Keep the same table/keys; avoid the faulty native XPU embedding backward."""
    def forward(self, indices):
        if self.weight.device.type != 'xpu':
            return super().forward(indices)
        if self.padding_idx is not None or self.max_norm is not None or self.sparse or self.scale_grad_by_freq:
            raise ValueError('XPU index_select embedding supports adopted default options only')
        return self.weight.index_select(0, indices.reshape(-1)).reshape(*indices.shape, self.embedding_dim)


class CandidateTransformer(nn.Module):
    def __init__(self, schema=None):
        super().__init__()
        self.schema = schema or InputSchema()
        self.categories = nn.ModuleDict()
        self.states = nn.ModuleDict()
        self.references = nn.ModuleDict({n: DeviceEmbedding(count, 32) for n, count in self.schema.capacities.items()})
        self.projections = nn.ModuleDict()
        for kind, specs in self.schema.layouts.items():
            self.projections[kind] = nn.Linear(self.schema.vector["records"][kind]["content_width"], 128, bias=False)
            for f in specs:
                key = self.field_key(kind, f["name"])
                self.states[key] = DeviceEmbedding(3, 4)
                if f["type"] == "category":
                    self.categories[key] = DeviceEmbedding(len(self.schema.dictionaries[f["dictionary"]]), 32)
        self.kinds = DeviceEmbedding(8, 128)
        c = self.schema.encoder
        self.layers = nn.ModuleList([nn.TransformerEncoderLayer(
            d_model=c["d_model"], nhead=c["nhead"], dim_feedforward=c["dim_feedforward"], dropout=c["dropout"],
            activation=c["activation"], layer_norm_eps=c["layer_norm_eps"], batch_first=True,
            norm_first=c["norm_first"], bias=True) for _ in range(c["num_layers"])])
        self.final_norm = nn.LayerNorm(128, eps=c["layer_norm_eps"])
        self.score = nn.Linear(128, 1)
        self.value = nn.Linear(128, 1)
        for name, p in self.named_parameters():
            if p.ndim > 1: nn.init.xavier_uniform_(p, gain=1)
            elif name.endswith("bias"): nn.init.zeros_(p)
            else: nn.init.ones_(p)
        nn.init.zeros_(self.value.weight)
        nn.init.zeros_(self.value.bias)

    @staticmethod
    def field_key(kind, field):
        return kind + "__" + field

    @property
    def device(self):
        return self.kinds.weight.device

    def tensor(self, values, *, dtype=torch.long):
        return torch.tensor(values, dtype=dtype, device=self.device)

    def field_vectors(self, kind, spec, values):
        """Unknown/NA never look up a dummy category/reference; reasons remain explicit."""
        key = self.field_key(kind, spec["name"])
        width = 32 if spec["type"] in {"category", "reference"} else len(spec["columns"]) if spec["type"] == "vector" else 1
        result = torch.zeros((len(values), width), device=self.device)
        selected = [i for i, v in enumerate(values) if v.state == KNOWN]
        if selected:
            if spec["type"] == "category":
                payload = self.categories[key](self.tensor([values[i].value for i in selected]))
                result = result.index_copy(0, self.tensor(selected), payload)
            elif spec["type"] == "reference":
                # Integer index_copy/gather, never boolean advanced indexing (known XPU issue).
                for namespace in self.references:
                    subset = [i for i in selected if values[i].value.namespace == namespace]
                    if subset:
                        payload = self.references[namespace](self.tensor([values[i].value.index for i in subset]))
                        result = result.index_copy(0, self.tensor(subset), payload)
            else:
                payload = [values[i].value if spec["type"] == "vector" else [values[i].value] for i in selected]
                result = result.index_copy(0, self.tensor(selected), self.tensor(payload, dtype=torch.float32))
        state = self.states[key](self.tensor([v.state for v in values]))
        reasons = self.tensor([v.reasons for v in values], dtype=torch.float32)
        return torch.cat([result, state, reasons], dim=-1)

    def encode_records(self, samples, extra_padding=0):
        if not samples: raise ValueError("Empty decision batch")
        for sample in samples:
            if not prepared_for(sample, self.schema):self.schema.validate(sample)
        length = max(len(s.records) for s in samples) + extra_padding
        if extra_padding < 0: raise ValueError("Negative padding")
        vectors = torch.zeros((len(samples) * length, 128), device=self.device)
        for kind in KINDS:
            selected = [(b * length + i, r) for b, s in enumerate(samples) for i, r in enumerate(s.records) if r.kind == kind]
            if not selected: continue
            blocks = [self.field_vectors(kind, f, [r.fields[f["name"]] for _, r in selected]) for f in self.schema.layouts[kind]]
            content = torch.cat(blocks, dim=-1)
            expected = self.schema.vector["records"][kind]["content_width"]
            if content.shape[-1] != expected: raise ValueError(f"Content width changed: {kind}")
            hidden = self.projections[kind](content) + self.kinds.weight[KINDS.index(kind)]
            vectors = vectors.index_copy(0, self.tensor([i for i, _ in selected]), hidden)
        mask = self.tensor([[i >= len(s.records) for i in range(length)] for s in samples], dtype=torch.bool)
        return vectors.reshape(len(samples), length, 128), mask

    def forward(self, samples, *, extra_padding=0):
        vectors, record_mask = self.encode_records(samples, extra_padding)
        hidden = vectors
        for layer in self.layers:
            hidden = layer(hidden, src_key_padding_mask=record_mask, is_causal=False)
        hidden = self.final_norm(hidden)
        positions = [{r.fields["self_ref"].value: i for i, r in enumerate(s.records)} for s in samples]
        count = max(len(s.commands) for s in samples)
        candidate_positions = [[pos[r] for r in s.action_refs] + [0] * (count-len(s.commands)) for s, pos in zip(samples, positions)]
        candidate_mask = self.tensor([[j >= len(s.commands) for j in range(count)] for s in samples], dtype=torch.bool)
        selected = hidden.gather(1, self.tensor(candidate_positions)[..., None].expand(-1, -1, 128))
        logits = self.score(selected).squeeze(-1).masked_fill(candidate_mask, float("-inf"))
        context_positions = [[positions[b][s.registry["CONTEXT"][0]]] for b, s in enumerate(samples)]
        context = hidden.gather(1, self.tensor(context_positions)[..., None].expand(-1, -1, 128)).squeeze(1)
        value = self.value(context.detach()).squeeze(-1)
        return dict(logits=logits, probabilities=logits.softmax(-1), value=value,
                    candidate_mask=candidate_mask, record_mask=record_mask)

    def parameter_counts(self):
        return dict(total=sum(p.numel() for p in self.parameters()),
                    actor=sum(p.numel() for n, p in self.named_parameters() if not n.startswith("value.")),
                    value=sum(p.numel() for p in self.value.parameters()),
                    encoder=sum(p.numel() for p in self.layers.parameters()) + sum(p.numel() for p in self.final_norm.parameters()))


class ModelSelector:
    """Public observation callback used at the common P2 decision boundary."""
    def __init__(self, model, adapter, *, generator=None, stochastic=False):
        self.model, self.adapter = model, adapter
        self.generator, self.stochastic = generator, stochastic
        self.last = None

    def __call__(self, observation):
        sample = self.adapter(observation)
        self.model.eval()  # BC evaluation and RL collection: dropout off.
        with torch.no_grad():
            output = self.model([sample])
            if self.stochastic:
                if self.generator is None: raise ValueError("Explicit action RNG required")
                index = torch.multinomial(output["probabilities"][0], 1, generator=self.generator).item()
            else:
                index = output["logits"][0].argmax().item()
        self.last = dict(sample=sample, output=output, candidate_index=index)
        return sample.commands[index]
