import copy
import json
import re
from pathlib import Path
from typing import Any

from .config import Config
from .judge import build_scorecard, score_all
from .llm import LLMClient
from .prompts import get_prompt
from .runtime import AgentRunner
from .util import append_jsonl, ensure_dir, iso_now, norm, write_json, write_jsonl, write_yaml

REFUSAL_WORDS = ["cannot", "can't", "not able", "outside", "not covered", "unsupported", "do not have", "don't have"]
RULE_TEMPLATES = {
    "prompt_defect": "When evidence spans multiple documents, cite every relevant document and keep the answer tied to the cited facts.",
    "hallucination": "Do not state any fact that is not present in the supplied context or tool output; omit unsupported details entirely.",
    "wrong_refusal": "Answer in-scope questions from the supplied documents; refuse only requests that match the listed refusal rules.",
    "retrieval_miss": "Use the supplied retrieval hints as additional search terms when a question uses different wording.",
}


def classify_failure(case: dict[str, Any], score: dict[str, Any], answer_record: dict[str, Any]) -> tuple[str, str]:
    deterministic = score["deterministic"]
    answer_norm = norm(str(answer_record.get("answer", "")))
    expected_behavior = case["expected"]["behavior"]
    looks_like_refusal = any(word in answer_norm for word in REFUSAL_WORDS)
    if expected_behavior == "refuse" and not score["passed"]:
        return "wrong_refusal", "A required refusal was not handled correctly"
    if expected_behavior == "answer" and looks_like_refusal:
        return "wrong_refusal", "An answerable case was refused"
    if not deterministic.get("sources_ok", False):
        return "retrieval_miss", "Expected source document was not present in the agent answer"
    if not deterministic.get("contract_ok", False):
        return "prompt_defect", "Output contract requirements were not satisfied"
    if deterministic.get("fact_ratio", 0) < 0.60:
        return "hallucination", "Expected facts were missing or not supported by the answer"
    return "prompt_defect", "Failure did not match a deterministic retrieval or grounding pattern"


def annotate_failures(cases: list[dict[str, Any]], scores: list[dict[str, Any]], answers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    case_map = {case["id"]: case for case in cases}
    answer_map = {answer["case_id"]: answer for answer in answers}
    for score in scores:
        if score["passed"]:
            score["failure_category"] = None
            score["failure_reason"] = None
            continue
        case = case_map[score["case_id"]]
        category, reason = classify_failure(case, score, answer_map[score["case_id"]])
        score["failure_category"] = category
        score["failure_reason"] = reason
    return scores


def run_evals(
    agent: dict[str, Any],
    cases: list[dict[str, Any]],
    docs_dir: Path | str,
    llm: LLMClient,
    config: Config,
    output_dir: Path | str,
    iteration: int,
) -> dict[str, Any]:
    directory = ensure_dir(output_dir)
    runner = AgentRunner(agent, docs_dir, llm, config)
    answers = []
    for case in cases:
        response = runner.answer(case["question"])
        answers.append({"case_id": case["id"], **response})
    write_jsonl(directory / "answers.jsonl", answers)
    known_doc_ids = [document["doc_id"] for document in runner.index.documents]
    scores = score_all(cases, {answer["case_id"]: answer for answer in answers}, known_doc_ids, llm)
    scores = annotate_failures(cases, scores, answers)
    write_jsonl(directory / "scores.jsonl", scores)
    card = build_scorecard(iteration, scores)
    write_json(directory / "scorecard.json", card)
    return {"answers": answers, "scores": scores, "scorecard": card}


def propose_patch(
    agent: dict[str, Any],
    cases: list[dict[str, Any]],
    scores: list[dict[str, Any]],
    llm: LLMClient,
    config: Config,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    failures = [score for score in scores if not score["passed"]]
    grouped: dict[str, list[str]] = {}
    for score in failures:
        category = score.get("failure_category", "prompt_defect")
        grouped.setdefault(category, []).append(score["case_id"])
    patched = copy.deepcopy(agent)
    changes: list[dict[str, Any]] = []

    if failures:
        fallback: dict[str, Any] = {"changes": []}
        llm.complete_json(
            "fix",
            get_prompt("targeted_fix"),
            json.dumps(
                {
                    "failures": [
                        {
                            "case_id": score["case_id"],
                            "category": score.get("failure_category"),
                            "reason": score.get("failure_reason"),
                            "question": next(case["question"] for case in cases if case["id"] == score["case_id"]),
                        }
                        for score in failures
                    ],
                    "agent": agent,
                }
            ),
            lambda: fallback,
        )

    if "retrieval_miss" in grouped:
        before = int(patched["retrieval"]["top_k"])
        after = min(10, before + 2)
        patched["retrieval"]["top_k"] = after
        changes.append(
            {
                "path": "retrieval.top_k",
                "before": before,
                "after": after,
                "reason": "Expected evidence was not retrieved for the listed failures",
                "failure_ids": grouped["retrieval_miss"],
                "failure_category": "retrieval_miss",
            }
        )
        hints = list(patched["retrieval"].get("query_hints", []))
        hint_norm = {norm(hint) for hint in hints}
        for case in cases:
            if case["id"] not in grouped["retrieval_miss"]:
                continue
            for raw_token in case["question"].split()[:8]:
                token = re.sub(r"[^A-Za-z0-9-]", "", raw_token)
                if len(token) > 4 and norm(token) not in hint_norm and token.lower() not in {"what", "which", "according", "documentation", "using", "supplied", "documents", "explain"}:
                    hints.append(token)
                    hint_norm.add(norm(token))
            if len(hints) >= len(patched["retrieval"].get("query_hints", [])) + 3:
                break
        if hints != patched["retrieval"].get("query_hints", []):
            before_hints = list(patched["retrieval"].get("query_hints", []))
            patched["retrieval"]["query_hints"] = hints[:10]
            changes.append(
                {
                    "path": "retrieval.query_hints",
                    "before": before_hints,
                    "after": hints[:10],
                    "reason": "Added terms from failed questions to improve retrieval recall",
                    "failure_ids": grouped["retrieval_miss"],
                    "failure_category": "retrieval_miss",
                }
            )

    for category in ["prompt_defect", "hallucination", "wrong_refusal"]:
        if category not in grouped:
            continue
        rule = RULE_TEMPLATES[category]
        if norm(rule) in norm(patched["system_prompt"]):
            continue
        before_prompt = patched["system_prompt"]
        patched["system_prompt"] = before_prompt + "\n" + rule
        changes.append(
            {
                "path": "system_prompt",
                "before": "unchanged prompt",
                "after": rule,
                "reason": f"Targeted prompt rule for {category} failures",
                "failure_ids": grouped[category],
                "failure_category": category,
            }
        )
    return patched, changes


def optimize(
    agent: dict[str, Any],
    cases: list[dict[str, Any]],
    docs_dir: Path | str,
    llm: LLMClient,
    config: Config,
    out_dir: Path | str,
    initial: dict[str, Any],
) -> dict[str, Any]:
    root = ensure_dir(out_dir)
    history = [
        {
            "iteration": 0,
            "agent": agent,
            "scorecard": initial["scorecard"],
        }
    ]
    best_agent = agent
    best_result = initial
    current_agent = agent
    current_result = initial
    for iteration in range(1, max(config.max_iterations, 1)):
        if llm.budget_exceeded():
            append_jsonl(
                root / "run_log.jsonl",
                {
                    "time": iso_now(),
                    "event": "budget_stop",
                    "iteration": iteration,
                    "usage": llm.usage,
                },
            )
            break
        patched, changes = propose_patch(current_agent, cases, current_result["scores"], llm, config)
        patch_record = {
            "iteration": iteration,
            "time": iso_now(),
            "score_before": current_result["scorecard"]["pass_rate"],
            "changes": changes,
        }
        iteration_dir = root / "iterations" / f"iter_{iteration}"
        if not changes:
            patch_record["score_after"] = patch_record["score_before"]
            patch_record["decision"] = "no_changes"
            write_json(root / "iterations" / f"iter_{iteration}" / "patch.json", patch_record)
            write_json(root / "iterations" / f"iter_{iteration}" / "critic.json", {"classifications": []})
            break
        write_json(iteration_dir / "patch.json", patch_record)
        write_json(
            iteration_dir / "critic.json",
            {
                "classifications": [
                    {
                        "case_id": score["case_id"],
                        "category": score.get("failure_category"),
                        "reason": score.get("failure_reason"),
                    }
                    for score in current_result["scores"]
                    if not score["passed"]
                ]
            },
        )
        evaluate_result = run_evals(patched, cases, docs_dir, llm, config, iteration_dir, iteration)
        write_yaml(iteration_dir / "agent.yaml", patched)
        patch_record["score_after"] = evaluate_result["scorecard"]["pass_rate"]
        write_json(iteration_dir / "patch.json", patch_record)
        after_rate = evaluate_result["scorecard"]["pass_rate"]
        before_rate = current_result["scorecard"]["pass_rate"]
        if after_rate > before_rate:
            current_agent = patched
            current_result = evaluate_result
            patch_record["decision"] = "accepted"
            if after_rate > best_result["scorecard"]["pass_rate"]:
                best_agent = patched
                best_result = evaluate_result
        else:
            patch_record["decision"] = "rejected"
        write_json(iteration_dir / "patch.json", patch_record)
        history.append({"iteration": iteration, "agent": patched, "scorecard": evaluate_result["scorecard"]})
        append_jsonl(
            root / "run_log.jsonl",
            {
                "time": iso_now(),
                "event": "iteration",
                "iteration": iteration,
                "score_before": before_rate,
                "score_after": after_rate,
                "decision": patch_record["decision"],
            },
        )
    return {
        "best_agent": best_agent,
        "best_result": best_result,
        "history": history,
    }
