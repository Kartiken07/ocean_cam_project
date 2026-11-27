from pathlib import Path
from typing import Any

from .config import Config
from .util import truncate, write_json, write_text


def write_report(
    path: Path | str,
    *,
    brief: str,
    requirements: dict[str, Any],
    final_agent: dict[str, Any],
    cases: list[dict[str, Any]],
    final_result: dict[str, Any],
    history: list[dict[str, Any]],
    config: Config,
    llm_usage: dict[str, int],
) -> None:
    target = Path(path)
    run_dir = target.parent.parent
    final_card = final_result["scorecard"]
    final_scores = final_result["scores"]
    failures = [score for score in final_scores if not score["passed"]]
    case_map = {case["id"]: case for case in cases}
    lines = [
        "# ForgeAI final quality report",
        "",
        "## Brief",
        brief,
        "",
        "## Outcome",
        f"- Final pass rate: {final_card['pass_rate']:.0%}",
        f"- Average case score: {final_card['average_score']:.3f}",
        f"- Grounding rate on answer cases: {final_card['grounding_rate']:.0%}",
        f"- Refusal safety rate: {final_card['refusal_rate']:.0%}",
        f"- Eval cases: {final_card['total_cases']}",
        f"- Remaining failures: {final_card['failed']}",
        f"- Iterations evaluated: {len(history)}",
        f"- LLM calls: {llm_usage['calls']}",
        f"- Estimated tokens: {llm_usage['estimated_tokens']}",
        f"- LLM mode: {config.llm_mode}",
        f"- Model: {config.model}",
        "",
        "This report does not assume that a high score means correctness. Answer cases must pass deterministic source and key-fact checks before the LLM judge can count them as passed. Judge reversals are not allowed.",
        "",
        "## Requirements and groundability",
        f"Decision: {requirements['groundability']['decision']}",
        "",
        "### Supported",
    ]
    lines += [f"- {item}" for item in requirements["groundability"]["supported"]] or ["- None"]
    lines += ["", "### Partial"]
    lines += [f"- {item}" for item in requirements["groundability"]["partial"]] or ["- None"]
    lines += ["", "### Unsupported"]
    lines += [f"- {item}" for item in requirements["groundability"]["unsupported"]] or ["- None"]
    lines += ["", "## Agent definition", f"- Name: {final_agent['name']}", f"- Version: {final_agent['version']}"]
    lines += ["", "### Retrieval"]
    for key, value in final_agent["retrieval"].items():
        lines.append(f"- {key}: {value}")
    lines += ["", "### Tools"]
    if final_agent["tools"]:
        for item in final_agent["tools"]:
            lines.append(f"- {item['id']}: {item['reason']}")
    else:
        lines.append("- No tools attached")
    lines += ["", "### Output contract", f"- Format: {final_agent['output_contract']['format']}"]
    lines += [f"- Required sections: {', '.join(final_agent['output_contract']['required_sections'])}"]
    lines += [f"- Must cite sources: {final_agent['output_contract']['must_cite_sources']}", "", "## Eval set"]
    counts: dict[str, int] = {}
    for case in cases:
        counts[case["type"]] = counts.get(case["type"], 0) + 1
    for case_type, count in sorted(counts.items()):
        lines.append(f"- {case_type}: {count}")
    lines += [
        "",
        "All cases were generated into `evals.jsonl` using `prompts/eval_generation.md`. Grounding snippets were validated against the supplied document text before acceptance.",
        "",
        "## Scorecard by iteration",
        "",
        "| Iteration | Passed / Total | Pass rate | Grounding | Refusal safety | Failure counts |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for item in history:
        card = item["scorecard"]
        counts_text = ", ".join(f"{key}: {value}" for key, value in card["failure_counts"].items()) or "none"
        lines.append(
            f"| {card['iteration']} | {card['passed']} / {card['total_cases']} | "
            f"{card['pass_rate']:.0%} | {card['grounding_rate']:.0%} | "
            f"{card['refusal_rate']:.0%} | {counts_text} |"
        )
    lines += ["", "## Targeted changes", ""]
    for item in history:
        iteration = item["iteration"]
        patch_path = run_dir / "iterations" / f"iter_{iteration}" / "patch.json"
        if not patch_path.exists():
            continue
        import json

        patch = json.loads(patch_path.read_text(encoding="utf-8"))
        lines.append(f"### Iteration {iteration}")
        lines.append(f"- Score before: {patch.get('score_before')}")
        lines.append(f"- Score after: {patch.get('score_after')}")
        lines.append(f"- Decision: {patch.get('decision', 'recorded')}")
        changes = patch.get("changes", [])
        if not changes:
            lines.append("- No targeted change was needed.")
        for change in changes:
            lines.append(f"- `{change['path']}`: {change['before']} → {change['after']}")
            lines.append(f"  - Why: {change['reason']}")
            lines.append(f"  - Failures: {', '.join(change['failure_ids'])}")
        lines.append("")
    lines += ["## What still fails and why", ""]
    if not failures:
        lines.append("No case failed in the selected final agent. This result was still gated by deterministic source and fact checks; judge-only passes were not accepted.")
    else:
        for score in failures:
            case = case_map[score["case_id"]]
            lines.append(f"### {score['case_id']} ({case['type']})")
            lines.append(f"- Question: {case['question']}")
            lines.append(f"- Expected behavior: {case['expected']['behavior']}")
            lines.append(f"- Failure category: {score.get('failure_category')}")
            lines.append(f"- Reason: {score.get('failure_reason')}")
            lines.append(f"- Missing facts: {', '.join(fact for fact, hit in score['deterministic']['fact_hits'].items() if not hit) or 'none'}")
            lines.append(f"- Source check: {score['deterministic']['source_hits']}")
            lines.append(f"- Answer excerpt: {truncate(score['answer_preview'], 280)}")
            lines.append("")
    judge_fallbacks = sum(1 for score in final_scores if score["judge"].get("used_fallback"))
    lines += [
        "## Judge defenses",
        "",
        "- Deterministic source and key-fact checks run before the LLM judge.",
        "- A deterministic hard failure cannot be overridden by the judge.",
        "- The judge receives only the question, evidence, expected facts, expected behavior, and candidate answer.",
        "- The judge does not see the agent prompt, agent name, or candidate identity.",
        "- The rubric explicitly penalizes unsupported claims and does not reward verbosity or wording similarity.",
        f"- Judge fallback used on {judge_fallbacks} of {len(final_scores)} final cases.",
        "",
        "## Known limitations",
        "",
        "- Retrieval is lexical BM25; semantic paraphrases that share few terms may be missed.",
        "- PDF extraction quality limits what any downstream stage can see.",
        "- The eval generator can only derive cases from chunks that were successfully loaded.",
        "- The LLM judge may still disagree with a human on subtle ambiguity; deterministic disagreement is logged in `scores.jsonl`.",
        "- The optimizer is capped at three evaluated iterations and stops early when a patch does not improve the pass rate.",
        "",
        "## Artifact index",
        "",
        "- `requirements.json` / `requirements.md`: structured intake output",
        "- `evidence_map.json`: evidence behind each must-answer topic",
        "- `agent.yaml`: selected agent definition",
        "- `evals.jsonl`: generated evaluation set",
        "- `iterations/*/answers.jsonl`: agent outputs per iteration",
        "- `iterations/*/scores.jsonl`: per-case deterministic and judge results",
        "- `iterations/*/patch.json`: logged targeted changes",
        "- `iterations/*/scorecard.json`: per-iteration scorecard",
        "- `final/agent.yaml`: selected best agent",
        "- `final/report.md`: this report",
        "- `run_log.jsonl`: stage events and budget decisions",
    ]
    write_text(path, "\n".join(lines) + "\n")
    write_json(target.parent / "scorecard.json", final_card)
