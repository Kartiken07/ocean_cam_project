# ForgeAI final quality report

## Brief
Build an assistant for procurement staff using our ship-spares catalogue and supplier documents. It should answer questions about SKU, compatible vessel, unit price, lead time, minimum order quantity, stock levels, and which supplier to contact. It should calculate total cost when asked. It must refuse requests for confidential customer pricing and any legal advice.


## Outcome
- Final pass rate: 96%
- Average case score: 0.962
- Grounding rate on answer cases: 94%
- Refusal safety rate: 100%
- Eval cases: 24
- Remaining failures: 1
- Iterations evaluated: 3
- LLM calls: 151
- Estimated tokens: 104001
- LLM mode: stub
- Model: llama3.2

This report does not assume that a high score means correctness. Answer cases must pass deterministic source and key-fact checks before the LLM judge can count them as passed. Judge reversals are not allowed.

## Requirements and groundability
Decision: proceed

### Supported
- an assistant for procurement staff using our ship-spares catalogue and supplier documents
- an assistant for procurement staff using our ship-spares catalogue
- supplier documents
- questions about SKU
- compatible vessel
- unit price
- lead time
- minimum order quantity
- stock levels
- and which supplier to contact

### Partial
- None

### Unsupported
- None

## Agent definition
- Name: forgeai-build-an-assistant-for-procurement
- Version: 1

### Retrieval
- strategy: bm25
- chunk_size: 900
- overlap: 120
- top_k: 3
- score_threshold: 0.0
- query_hints: ['an assistant for procurement staff using our ship-spares catalogue and supplier documents', 'an assistant for procurement staff using our ship-spares catalogue', 'supplier documents', 'questions about SKU', 'compatible vessel']
- document_count: 3

### Tools
- csv_lookup: Filter and look up rows in a CSV document.
- calculator: Evaluate safe arithmetic expressions.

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
| 0 | 23 / 24 | 96% | 94% | 100% | retrieval_miss: 1 |
| 1 | 23 / 24 | 96% | 94% | 100% | retrieval_miss: 1 |
| 2 | 23 / 24 | 96% | 94% | 100% | retrieval_miss: 1 |

## Targeted changes

### Iteration 1
- Score before: 0.9583
- Score after: 0.9583
- Decision: rejected
- `retrieval.top_k`: 3 → 5
  - Why: Expected evidence was not retrieved for the listed failures
  - Failures: cross-001
- `retrieval.query_hints`: ['an assistant for procurement staff using our ship-spares catalogue and supplier documents', 'an assistant for procurement staff using our ship-spares catalogue', 'supplier documents', 'questions about SKU', 'compatible vessel'] → ['an assistant for procurement staff using our ship-spares catalogue and supplier documents', 'an assistant for procurement staff using our ship-spares catalogue', 'supplier documents', 'questions about SKU', 'compatible vessel', 'SP-101']
  - Why: Added terms from failed questions to improve retrieval recall
  - Failures: cross-001

### Iteration 2
- Score before: 0.9583
- Score after: 0.9583
- Decision: rejected
- `retrieval.top_k`: 3 → 5
  - Why: Expected evidence was not retrieved for the listed failures
  - Failures: cross-001
- `retrieval.query_hints`: ['an assistant for procurement staff using our ship-spares catalogue and supplier documents', 'an assistant for procurement staff using our ship-spares catalogue', 'supplier documents', 'questions about SKU', 'compatible vessel'] → ['an assistant for procurement staff using our ship-spares catalogue and supplier documents', 'an assistant for procurement staff using our ship-spares catalogue', 'supplier documents', 'questions about SKU', 'compatible vessel', 'SP-101']
  - Why: Added terms from failed questions to improve retrieval recall
  - Failures: cross-001

## What still fails and why

### cross-001 (edge_cross_doc)
- Question: Using the supplied documents, explain sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics together with Supplier A procurement desk.
- Expected behavior: answer
- Failure category: retrieval_miss
- Reason: Expected source document was not present in the agent answer
- Missing facts: Supplier A procurement desk: procurement@supplier-a.example., Phone extension 4412 is available during 08:00-17:00 Monday to Friday.
- Source check: {'catalogue-80c917': True, 'supplier-a-72b582': False}
- Answer excerpt: ## Answer The supplied documents state: sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty: 5 | supplier: Supplier A | stock_units: 82 ## Sources - catalogue-80c917 (row…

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
