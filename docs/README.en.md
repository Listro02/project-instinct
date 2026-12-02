# Project Instinct

[한국어](../README.md) · [Documentation index](README.md)

Project Instinct studies the feasibility of using a compact Transformer action-selection model as game AI in Pokémon Generation 4 OU singles. We compared the original rule-based policy, a behavior cloning model, and a model trained with reinforcement learning after behavior cloning against the same rule-based opponent.

## Paper and key results

[Paper (PDF)](../output/Project_Instinct_paper.pdf) · [Reproduction materials](../reproduction/README.md) · [Data availability](../reproduction/data-availability.md)

Across the 108 battles in the final evaluation, the three policies achieved win rates of 50.00%, 11.11%, and 8.33%, respectively. On a fixed CPU setup using the same 24 samples, their representative decision latencies were 0.0838 ms, 21.5192 ms, and 21.6719 ms, respectively. Both learned models handled action-selection requests from the battle engine. Under the experimental conditions, neither model showed a performance advantage that would justify replacing the original rule-based policy. The paper and the [final experiment report](final-training-and-evaluation-report-2026-11-27.md) describe training and evaluation times and the scope of the findings.

## Reproduction procedures

| Goal | Where to start | Required inputs |
|---|---|---|
| Regenerate Tables VI–XII from the paper | [Table reproduction](../reproduction/tables/README.md) | Aggregation inputs and script in the table directory |
| Load the final models and run inference on a synthetic input | [Model check](../reproduction/evaluation/README.md) | The two inference checkpoints and synthetic input in the repository |
| Repeat the evaluation from the paper | [Full reevaluation](../reproduction/evaluation/README.md#보존-입력으로-정식-재평가) | Full input bundle, including separately obtained original team files and replay records |
| Rerun training | [Training rerun](../reproduction/training/README.md) | Separately obtained team files and validation catalog, plus inputs specific to the chosen training path |

Follow the [environment setup guide](environment-setup.md) to install the pinned Showdown revision and Python dependencies. Table reproduction uses only the Python standard library. The original team files, raw replay records, and frozen training ZIP archive are retained locally. [Data availability](../reproduction/data-availability.md)

## Repository structure

```text
project-instinct/
├── README.md                       # Project overview and key results
├── pyproject.toml                  # Python project configuration
├── uv.lock                         # Locked Python dependencies
├── instinct/                       # Battle integration, action selection, and training
├── config/                         # Experiment and battle server settings
├── scripts/                        # Data collection, evaluation, and verification scripts
├── tests/                          # Tests for code and experiment procedures
├── fixtures/                       # Synthetic input and smoke-test teams
├── docs/                           # Experimental evidence and project history
│   ├── README.md                   # Index of key documents and project history
│   └── README.en.md                # English version of the root README
├── reproduction/                   # Materials for reproducing the paper's experiments
│   ├── README.md                   # Reproduction procedures, team sources, and seeds
│   ├── tables/                     # Inputs and scripts for regenerating paper tables
│   ├── evaluation/                 # Model weights, checks, and reevaluation
│   └── training/                   # Training rerun guide and input manifest
└── output/                         # Paper artifacts
    └── Project_Instinct_paper.pdf  # Final paper PDF
```

Results from new runs are saved locally under `work/`.

## License

Source code written for Project Instinct is licensed under the [MIT License](../LICENSE). External code and tools are subject to the [third-party notices](../THIRD_PARTY.md) and their respective licenses. Availability and reuse of the paper, model weights, original team files, replay records, and training materials are governed by the notices that apply to each item.
