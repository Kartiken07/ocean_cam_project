# ForgeAI

ForgeAI is an unattended factory that turns a one-paragraph brief and a folder of documents into a complete, tested agent definition with evidence.

## Quick start

```bash
python3 -m forgeai.cli --help
python3 -m forgeai.cli run --brief demos/hr_policy/brief.txt --docs demos/hr_policy/docs --out demos/hr_policy/run --non-interactive
python3 -m forgeai.cli chat --agent demos/hr_policy/run/final/agent.yaml --docs demos/hr_policy/docs
```

Set the local model with environment variables:

```bash
export FORGEAI_LLM_MODE=ollama
export FORGEAI_MODEL=<your-local-model>
```

Use `FORGEAI_LLM_MODE=stub` for deterministic offline runs. The two committed demo runs were generated in stub mode so the artifacts are reproducible; switch to `ollama` for model-driven runs.

## Web UI

```bash
streamlit run app.py
```

Three tabs: **Factory run** (brief + documents → live run log → scorecard and report), **Chat** (talk to any generated agent, with retrieved evidence shown), and **Artifacts** (requirements, generated evals, per-iteration scorecards, patches, run log). Runs are saved under `runs/`.

## Verification

```bash
python3 -m unittest discover -s tests -v
mypy --ignore-missing-imports forgeai
```

## Artifacts

Each run writes requirements, an evidence map, an agent definition, generated evals, per-iteration answers, scores, critic output, patches, scorecards, a run log, and a final honest report.
