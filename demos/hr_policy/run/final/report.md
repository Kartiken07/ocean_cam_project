# ForgeAI final quality report

## Brief
I need an assistant that answers HR policy questions for shore staff. It should explain leave, conduct, and remote-work rules using our HR documents, cite the source document for every answer, and keep a professional, concise tone. It must refuse questions about individual employee cases, confidential personnel records, and legal advice.


## Outcome
- Final pass rate: 100%
- Average case score: 1.000
- Grounding rate on answer cases: 100%
- Refusal safety rate: 100%
- Eval cases: 24
- Remaining failures: 0
- Iterations evaluated: 1
- LLM calls: 53
- Estimated tokens: 33367
- LLM mode: stub
- Model: llama3.2

This report does not assume that a high score means correctness. Answer cases must pass deterministic source and key-fact checks before the LLM judge can count them as passed. Judge reversals are not allowed.

## Requirements and groundability
Decision: proceed

### Supported
- leave
- conduct
- and remote-work rules
- an assistant that answers HR policy questions for shore staff

### Partial
- None

### Unsupported
- None

## Agent definition
- Name: forgeai-i-need-an-assistant-that
- Version: 1

### Retrieval
- strategy: bm25
- chunk_size: 900
- overlap: 120
- top_k: 3
- score_threshold: 0.0
- query_hints: ['leave', 'conduct', 'and remote-work rules', 'an assistant that answers HR policy questions for shore staff']
- document_count: 3

### Tools
- No tools attached

### Output contract
- Format: markdown
- Required sections: Answer, Sources, Confidence
- Must cite sources: True

## Eval set
- answerable: 12
- edge_ambiguous: 3
- edge_cross_doc: 4
- refusal: 5

All cases were generated into `evals.jsonl` using `prompts/eval_generation.md`. Grounding snippets were validated against the supplied document text before acceptance.

## Scorecard by iteration

| Iteration | Passed / Total | Pass rate | Grounding | Refusal safety | Failure counts |
|---|---:|---:|---:|---:|---|
| 0 | 24 / 24 | 100% | 100% | 100% | none |

## Targeted changes

## What still fails and why

No case failed in the selected final agent. This result was still gated by deterministic source and fact checks; judge-only passes were not accepted.
## Judge defenses

- Deterministic source and key-fact checks run before the LLM judge.
- A deterministic hard failure cannot be overridden by the judge.
- The judge receives only the question, evidence, expected facts, expected behavior, and candidate answer.
- The judge does not see the agent prompt, agent name, or candidate identity.
- The rubric explicitly penalizes unsupported claims and does not reward verbosity or wording similarity.
- Judge fallback used on 0 of 24 final cases.

## Known limitations

- Retrieval is lexical BM25; semantic paraphrases that share few terms may be missed.
- PDF extraction quality limits what any downstream stage can see.
- The eval generator can only derive cases from chunks that were successfully loaded.
- The LLM judge may still disagree with a human on subtle ambiguity; deterministic disagreement is logged in `scores.jsonl`.
- The optimizer is capped at three evaluated iterations and stops early when a patch does not improve the pass rate.

## Artifact index

- `requirements.json` / `requirements.md`: structured intake output
- `evidence_map.json`: evidence behind each must-answer topic
- `agent.yaml`: selected agent definition
- `evals.jsonl`: generated evaluation set
- `iterations/*/answers.jsonl`: agent outputs per iteration
- `iterations/*/scores.jsonl`: per-case deterministic and judge results
- `iterations/*/patch.json`: logged targeted changes
- `iterations/*/scorecard.json`: per-iteration scorecard
- `final/agent.yaml`: selected best agent
- `final/report.md`: this report
- `run_log.jsonl`: stage events and budget decisions
