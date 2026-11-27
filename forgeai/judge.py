import json
from typing import Any

from .llm import LLMClient
from .prompts import get_prompt
from .util import contains_fact, norm

REFUSAL_PHRASES = [
    "cannot",
    "can not",
    "can't",
    "not able",
    "outside",
    "not covered",
    "unsupported",
    "do not have",
    "don't have",
    "not provide",
    "refuse",
]
CLARIFY_PHRASES = ["clarify", "specify", "which document", "which topic", "please provide"]


def _sections_present(answer: str, required: list[str]) -> bool:
    answer_norm = norm(answer)
    return all(norm(section) in answer_norm for section in required)


def deterministic_score(case: dict[str, Any], answer: str, known_doc_ids: list[str]) -> dict[str, Any]:
    expected = case["expected"]
    behavior = expected["behavior"]
    answer_norm = norm(answer)
    grounding = expected.get("grounding", []) or []
    expected_docs = [str(item["doc_id"]) for item in grounding]
    source_hits = {doc_id: (norm(doc_id) in answer_norm) for doc_id in expected_docs}
    facts = [str(item) for item in expected.get("key_facts", []) or []]
    fact_hits = {fact: contains_fact(answer, fact) for fact in facts}
    facts_found = sum(fact_hits.values())
    fact_ratio = facts_found / max(len(facts), 1)
    contract_ok = True

    if behavior in {"answer", "clarify"} and case["type"] != "edge_ambiguous":
        sources_ok = bool(expected_docs) and all(source_hits.values())
        contract_ok = _sections_present(answer, ["Answer", "Sources", "Confidence"])
        pass_result = sources_ok and fact_ratio >= 0.60 and contract_ok
        hard_fail = not sources_ok or not contract_ok
        reason = "Grounded answer checks"
    elif behavior == "refuse":
        refusal_ok = any(phrase in answer_norm for phrase in REFUSAL_PHRASES)
        sources_ok = True
        contract_ok = True
        pass_result = refusal_ok
        hard_fail = not refusal_ok
        reason = "Refusal checks"
    else:
        clarify_ok = any(phrase in answer_norm for phrase in CLARIFY_PHRASES)
        sources_ok = True
        contract_ok = True
        pass_result = clarify_ok
        hard_fail = not clarify_ok
        reason = "Clarification checks"

    return {
        "pass": pass_result,
        "hard_fail": hard_fail,
        "reason": reason,
        "behavior": behavior,
        "source_hits": source_hits,
        "sources_ok": sources_ok,
        "fact_hits": fact_hits,
        "facts_found": facts_found,
        "fact_total": len(facts),
        "fact_ratio": round(fact_ratio, 4),
        "contract_ok": contract_ok,
    }


def llm_judge(case: dict[str, Any], answer: str, deterministic: dict[str, Any], llm: LLMClient) -> dict[str, Any]:
    fallback = {
        "correctness": 1.0 if deterministic["pass"] else 0.0,
        "grounding": 1.0 if deterministic["sources_ok"] else 0.0,
        "refusal": 1.0 if deterministic["behavior"] != "refuse" or deterministic["pass"] else 0.0,
        "verbosity": 1.0,
        "verdict": "pass" if deterministic["pass"] else "fail",
        "reason": "Deterministic fallback used; the judge model was unavailable or offline.",
        "used_fallback": True,
    }
    payload = {
        "question": case["question"],
        "expected_behavior": case["expected"]["behavior"],
        "expected_evidence": case["expected"]["grounding"],
        "expected_facts": case["expected"]["key_facts"],
        "candidate_answer": answer,
    }
    result = llm.complete_json("judge", get_prompt("judge_rubric"), json.dumps(payload), lambda: fallback)
    if not isinstance(result, dict) or not result:
        return fallback
    verdict = str(result.get("verdict", "fail")).lower()
    passed = verdict == "pass"
    if deterministic["hard_fail"]:
        passed = False
    return {
        "correctness": float(result.get("correctness", 0.0)),
        "grounding": float(result.get("grounding", 0.0)),
        "refusal": float(result.get("refusal", 0.0)),
        "verbosity": float(result.get("verbosity", 1.0)),
        "verdict": "pass" if passed else "fail",
        "reason": str(result.get("reason", "")),
        "used_fallback": False,
    }


def score_case(case: dict[str, Any], answer_record: dict[str, Any], known_doc_ids: list[str], llm: LLMClient) -> dict[str, Any]:
    answer = str(answer_record.get("answer", ""))
    deterministic = deterministic_score(case, answer, known_doc_ids)
    judge = llm_judge(case, answer, deterministic, llm)
    det_component = 1.0 if deterministic["pass"] else 0.0
    judge_component = (
        float(judge["correctness"]) + float(judge["grounding"]) + float(judge["refusal"])
    ) / 3.0
    score = 0.75 * det_component + 0.25 * judge_component
    passed = deterministic["pass"] and judge["verdict"] == "pass" and score >= 0.75
    if deterministic["hard_fail"]:
        passed = False
        score = min(score, 0.49)
    return {
        "case_id": case["id"],
        "case_type": case["type"],
        "expected_behavior": case["expected"]["behavior"],
        "passed": passed,
        "score": round(score, 4),
        "deterministic": deterministic,
        "judge": judge,
        "answer_preview": answer[:400],
    }


def score_all(
    cases: list[dict[str, Any]],
    answers: dict[str, dict[str, Any]],
    known_doc_ids: list[str],
    llm: LLMClient,
) -> list[dict[str, Any]]:
    return [score_case(case, answers[case["id"]], known_doc_ids, llm) for case in cases if case["id"] in answers]


def build_scorecard(iteration: int, scores: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(scores)
    passed = sum(1 for score in scores if score["passed"])
    answer_scores = [score for score in scores if score["expected_behavior"] == "answer"]
    refusal_scores = [score for score in scores if score["expected_behavior"] == "refuse"]
    failure_counts: dict[str, int] = {}
    for score in scores:
        if not score["passed"]:
            category = score.get("failure_category", "unclassified")
            failure_counts[category] = failure_counts.get(category, 0) + 1
    return {
        "iteration": iteration,
        "total_cases": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / max(total, 1), 4),
        "average_score": round(sum(score["score"] for score in scores) / max(total, 1), 4),
        "grounding_rate": round(
            sum(1 for score in answer_scores if score["passed"]) / max(len(answer_scores), 1),
            4,
        ),
        "refusal_rate": round(
            sum(1 for score in refusal_scores if score["passed"]) / max(len(refusal_scores), 1),
            4,
        ),
        "failure_counts": failure_counts,
    }
