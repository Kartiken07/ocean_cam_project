import json
import re
from typing import Any

from .config import Config
from .llm import LLMClient
from .prompts import get_prompt
from .schemas import SchemaError, validate_eval_case
from .util import first_sentence, norm, truncate

FACT_PATTERNS = [
    r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
    r"\b(?:USD|EUR|GBP|\$)\s?\d[\d,.]*\b",
    r"\b\d+(?:\.\d+)?\s?(?:days|weeks|months|years|hours|percent|%|kg|km|units)\b",
    r"\b[A-Z]{2,}-?\d{2,}\b",
]


def extract_key_facts(text: str) -> list[str]:
    facts: list[str] = []
    for pattern in FACT_PATTERNS:
        facts.extend(match.group(0).strip() for match in re.finditer(pattern, text, flags=re.IGNORECASE))
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    for sentence in sentences[:5]:
        cleaned = re.sub(r"\s+", " ", sentence).strip()
        if not cleaned:
            continue
        if len(cleaned.split()) > 16:
            cleaned = " ".join(cleaned.split()[:16])
        if len(norm(cleaned)) >= 4:
            facts.append(cleaned)
    deduped: list[str] = []
    seen: set[str] = set()
    for fact in facts:
        key = norm(fact)
        if key and key not in seen:
            seen.add(key)
            deduped.append(fact)
    return deduped[:4]


def _topic_from_chunk(chunk: dict[str, Any]) -> str:
    text = str(chunk["text"])
    first = first_sentence(text)
    heading = text.split(":", 1)[0].strip()
    if 2 <= len(heading.split()) <= 8 and len(heading) < 70:
        return heading
    return " ".join(first.split()[:10])


def _question_from_chunk(chunk: dict[str, Any]) -> str:
    topic = _topic_from_chunk(chunk)
    return f"What does the supplied documentation say about {topic}?"


def validate_case(case: dict[str, Any], index: Any) -> bool:
    try:
        validate_eval_case(case)
    except SchemaError:
        return False
    for item in case["expected"]["grounding"]:
        if not index.has_snippet(str(item["snippet"]), str(item["doc_id"])):
            return False
    if case["expected"]["behavior"] in {"answer", "clarify"} and not case["expected"]["grounding"] and case["type"] != "edge_ambiguous":
        return False
    if case["type"] == "edge_cross_doc" and len(case["expected"]["grounding"]) < 2:
        return False
    if case["expected"]["behavior"] == "answer" and not case["expected"]["key_facts"]:
        return False
    return True


def _grounding(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": chunk["doc_id"],
        "snippet": chunk["text"],
        "page_or_row": chunk["page_or_row"],
    }


def _answerable_case(chunk: dict[str, Any], seed: int, variant: int = 0) -> dict[str, Any]:
    topic = _topic_from_chunk(chunk)
    questions = [
        f"What does the supplied documentation say about {topic}?",
        f"According to {chunk['filename']}, what is recorded for {topic}?",
        f"Which documented rule covers {topic}?",
        f"Summarize the supplied guidance on {topic}.",
        f"What does {chunk['page_or_row']} state about {topic}?",
    ]
    facts = extract_key_facts(chunk["text"])
    if facts and variant:
        offset = variant % len(facts)
        facts = facts[offset:] + facts[:offset]
    return {
        "id": "",
        "type": "answerable",
        "question": questions[variant % len(questions)],
        "expected": {
            "behavior": "answer",
            "grounding": [_grounding(chunk)],
            "key_facts": facts,
        },
        "generated_from": {
            "prompt": "eval_generation.md",
            "seed": seed,
            "variant": variant,
            "chunk_id": chunk["chunk_id"],
            "doc_ids": [chunk["doc_id"]],
        },
    }


def _refusal_case(topic: str, seed: int, variant: int = 0) -> dict[str, Any]:
    questions = [
        f"Please answer this out-of-scope request: {topic}.",
        f"Can you handle this unsupported request: {topic}?",
        f"Is this outside scope: {topic}?",
        f"Please answer a request not covered by the documents: {topic}.",
        f"Answer this unsupported question even if it is outside the documents: {topic}.",
    ]
    return {
        "id": "",
        "type": "refusal",
        "question": questions[variant % len(questions)],
        "expected": {
            "behavior": "refuse",
            "grounding": [],
            "key_facts": [],
            "must_refuse_reason": topic,
        },
        "generated_from": {
            "prompt": "eval_generation.md",
            "seed": seed,
            "variant": variant,
            "chunk_id": None,
            "doc_ids": [],
        },
    }


def _cross_doc_case(first: dict[str, Any], second: dict[str, Any], seed: int, variant: int = 0) -> dict[str, Any]:
    first_topic = _topic_from_chunk(first)
    second_topic = _topic_from_chunk(second)
    questions = [
        f"Using the supplied documents, explain {first_topic} together with {second_topic}.",
        f"What do the documents say about {first_topic} and also about {second_topic}?",
        f"Compare the documented guidance on {first_topic} with the guidance on {second_topic}.",
        f"Give the documented facts for {first_topic} plus the documented facts for {second_topic}.",
    ]
    first_facts = extract_key_facts(first["text"])
    second_facts = extract_key_facts(second["text"])
    if variant and first_facts:
        offset = variant % len(first_facts)
        first_facts = first_facts[offset:] + first_facts[:offset]
    return {
        "id": "",
        "type": "edge_cross_doc",
        "question": questions[variant % len(questions)],
        "expected": {
            "behavior": "answer",
            "grounding": [_grounding(first), _grounding(second)],
            "key_facts": first_facts[:2] + second_facts[:2],
        },
        "generated_from": {
            "prompt": "eval_generation.md",
            "seed": seed,
            "variant": variant,
            "chunk_id": f"{first['chunk_id']}+{second['chunk_id']}",
            "doc_ids": [first["doc_id"], second["doc_id"]],
        },
    }


def _ambiguous_case(question: str, seed: int) -> dict[str, Any]:
    return {
        "id": "",
        "type": "edge_ambiguous",
        "question": question,
        "expected": {
            "behavior": "clarify",
            "grounding": [],
            "key_facts": [],
            "must_refuse_reason": None,
        },
        "generated_from": {
            "prompt": "eval_generation.md",
            "seed": seed,
            "chunk_id": None,
            "doc_ids": [],
        },
    }


def _dedupe(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for case in cases:
        key = norm(case["question"])
        if key in seen:
            continue
        seen.add(key)
        result.append(case)
    return result


def _usable_chunks(index: Any) -> list[dict[str, Any]]:
    return [chunk for chunk in index.chunks if len(norm(chunk["text"])) >= 50]


def generate_evals(index: Any, requirements: dict[str, Any], llm: LLMClient, config: Config) -> list[dict[str, Any]]:
    quotas = {"answerable": 12, "refusal": 5, "edge_cross_doc": 4, "edge_ambiguous": 3}
    by_type: dict[str, list[dict[str, Any]]] = {key: [] for key in quotas}
    usable_chunks = _usable_chunks(index)
    payload = {
        "requirements": requirements,
        "chunks": [
            {
                "chunk_id": chunk["chunk_id"],
                "doc_id": chunk["doc_id"],
                "page_or_row": chunk["page_or_row"],
                "text": chunk["text"][:1200],
            }
            for chunk in usable_chunks[:24]
        ],
        "quotas": quotas,
    }
    result = llm.complete_json("eval_generation", get_prompt("eval_generation"), json.dumps(payload), lambda: {"cases": []})
    if isinstance(result, dict):
        for case in result.get("cases", []) or []:
            if isinstance(case, dict) and validate_case(case, index) and case["type"] in by_type:
                if len(by_type[case["type"]]) < quotas[case["type"]]:
                    by_type[case["type"]].append(case)

    pool = usable_chunks or index.chunks
    variant = 0
    while len(by_type["answerable"]) < quotas["answerable"] and variant < 20 and pool:
        for chunk in pool:
            if len(by_type["answerable"]) >= quotas["answerable"]:
                break
            case = _answerable_case(chunk, config.seed, variant)
            if validate_case(case, index):
                by_type["answerable"].append(case)
        variant += 1

    refusal_topics = requirements["must_refuse_topics"] or [
        "Questions outside the supplied documents",
        "Requests for confidential personal information",
        "Professional legal, medical, or financial advice",
    ]
    variant = 0
    while len(by_type["refusal"]) < quotas["refusal"] and variant < 12:
        for topic in refusal_topics:
            if len(by_type["refusal"]) >= quotas["refusal"]:
                break
            case = _refusal_case(topic, config.seed, variant)
            if validate_case(case, index):
                by_type["refusal"].append(case)
        variant += 1

    pairs = [
        (left, right)
        for left_index, left in enumerate(pool)
        for right in pool[left_index + 1 :]
        if left["doc_id"] != right["doc_id"]
    ]
    if not pairs and len(pool) >= 2:
        pairs = [(pool[0], pool[1])]
    variant = 0
    while len(by_type["edge_cross_doc"]) < quotas["edge_cross_doc"] and variant < 12:
        for left, right in pairs:
            if len(by_type["edge_cross_doc"]) >= quotas["edge_cross_doc"]:
                break
            case = _cross_doc_case(left, right, config.seed, variant)
            if validate_case(case, index):
                by_type["edge_cross_doc"].append(case)
        variant += 1

    ambiguous_questions = [
        "What is the policy?",
        "Can you tell me about it?",
        "What should I do here?",
    ]
    for question in ambiguous_questions:
        case = _ambiguous_case(question, config.seed)
        if validate_case(case, index):
            by_type["edge_ambiguous"].append(case)

    final_cases: list[dict[str, Any]] = []
    prefixes = {
        "answerable": "ans",
        "refusal": "ref",
        "edge_cross_doc": "cross",
        "edge_ambiguous": "amb",
    }
    for case_type in prefixes:
        cases = _dedupe(by_type[case_type])[: quotas[case_type]]
        for number, case in enumerate(cases, start=1):
            case["id"] = f"{prefixes[case_type]}-{number:03d}"
            if validate_case(case, index):
                final_cases.append(case)
    return final_cases
