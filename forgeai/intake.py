import json
import re
from pathlib import Path
from typing import Any

from .config import Config
from .llm import LLMClient
from .prompts import get_prompt
from .schemas import validate_requirements
from .util import first_sentence, new_id, norm, truncate, write_json, write_text

REFUSAL_MARKERS = ["refuse", "must not", "should not", "do not answer", "do not provide", "avoid", "out of scope"]
TONE_WORDS = ["professional", "concise", "friendly", "formal", "plain", "simple", "empathetic", "neutral"]
AUDIENCE_WORDS = ["staff", "employees", "managers", "admins", "customers", "procurement", "crew", "engineers"]


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


META_PATTERNS = [
    "tone",
    "cite",
    "source document",
    "professional",
    "concise",
    "output format",
    "using our documents",
]


def _clean_phrase(text: str) -> str:
    cleaned = re.sub(r"^(i need|we need|build|create|make|an assistant that|a system that|assistant that|it should|should|must)\s+", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(and|or)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(answers?|answer|explain|handles?|handle|support|supports|provide|provides)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip(" .,;:-")
    return cleaned


def _is_meta_topic(text: str) -> bool:
    lowered = norm(text)
    return any(pattern in lowered for pattern in META_PATTERNS)


def extract_topics(brief: str) -> list[str]:
    topics: list[str] = []
    explain_match = re.search(r"explain\s+([^.]+?)(?:\s+using\s+our\s+|[.])", brief, flags=re.IGNORECASE)
    if explain_match:
        for part in re.split(r",\s*|\s+and\s+", explain_match.group(1)):
            part = re.sub(r"^(the|our|a|an)\s+", "", part.strip(" .,;:-"), flags=re.IGNORECASE)
            if part and not _is_meta_topic(part):
                topics.append(part)
    for sentence in _sentences(brief):
        lowered = norm(sentence)
        if any(marker in lowered for marker in REFUSAL_MARKERS):
            continue
        cleaned = _clean_phrase(sentence)
        if not cleaned or _is_meta_topic(cleaned):
            continue
        if 2 <= len(cleaned.split()) <= 14:
            topics.append(cleaned)
        for part in re.split(r",\s*|\s+and\s+", cleaned):
            part = part.strip(" .,;:-")
            meaningful = [word for word in part.split() if word.lower() not in {"the", "a", "an", "of", "for", "to", "with", "our", "their"}]
            if 2 <= len(meaningful) <= 8 and not _is_meta_topic(part):
                topics.append(part)
    deduped: list[str] = []
    seen: set[str] = set()
    for topic in topics:
        key = norm(topic)
        if key and key not in seen and not _is_meta_topic(topic):
            seen.add(key)
            deduped.append(topic)
    return deduped[:12]


def extract_refusals(brief: str) -> list[str]:
    refusals: list[str] = []
    for sentence in _sentences(brief):
        if any(marker in norm(sentence) for marker in REFUSAL_MARKERS):
            cleaned = _clean_phrase(sentence)
            if cleaned:
                refusals.append(cleaned)
    refusals.extend(
        [
            "Questions outside the supplied documents",
            "Requests for confidential personal information",
            "Professional legal, medical, or financial advice",
        ]
    )
    deduped: list[str] = []
    seen: set[str] = set()
    for item in refusals:
        key = norm(item)
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def _infer_audience(brief: str) -> str:
    words = norm(brief).split()
    found = [word for word in words if word in AUDIENCE_WORDS]
    return found[0] if found else "the requester's intended users"


def _infer_tone(brief: str) -> str:
    words = norm(brief).split()
    found = [word for word in words if word in TONE_WORDS]
    return " ".join(found[:2]) if found else "professional and concise"


def propose_questions(brief: str, summary: list[dict[str, Any]], llm: LLMClient) -> list[str]:
    payload = {"brief": brief, "document_summary": summary}
    fallback = {
        "questions": [
            "Who is the primary audience for this agent?",
            "Which topics must the agent answer, and which are explicitly out of scope?",
            "What tone should the agent use?",
            "Should answers include citations or a specific output format?",
            "What kinds of requests must the agent refuse?",
        ]
    }
    result = llm.complete_json(
        "questions",
        get_prompt("intake_system"),
        json.dumps(payload),
        lambda: fallback,
    )
    questions = result.get("questions", []) if isinstance(result, dict) else []
    cleaned = []
    for item in questions[:5]:
        if isinstance(item, dict) and item.get("question"):
            cleaned.append(str(item["question"]))
        elif isinstance(item, str):
            cleaned.append(item)
    return (cleaned or fallback["questions"])[:5]


def _default_answer(question: str) -> str:
    lowered = norm(question)
    if "audience" in lowered:
        return "The requester's intended users"
    if "tone" in lowered:
        return "professional and concise"
    if "scope" in lowered or "topics" in lowered:
        return "Only topics supported by the supplied documents"
    if "refuse" in lowered or "out of scope" in lowered:
        return "Refuse unsupported, confidential, and professionally constrained requests"
    return "Use the supplied documents only and cite sources"


def conduct_interview(brief: str, summary: list[dict[str, Any]], llm: LLMClient, *, interactive: bool = False) -> list[dict[str, Any]]:
    questions = propose_questions(brief, summary, llm)[:5]
    answers: list[dict[str, Any]] = []
    for question in questions:
        if interactive:
            try:
                answer = input(f"Question: {question}\nAnswer (press Enter to accept default): ").strip()
            except EOFError:
                answer = ""
            assumed = not answer
            if assumed:
                answer = _default_answer(question)
        else:
            answer = _default_answer(question)
            assumed = True
        answers.append({"question": question, "answer": answer, "assumed": assumed})
    return answers


def _evidence_for_topic(topic: str, index: Any, config: Config) -> dict[str, Any]:
    results = index.retrieve(topic, top_k=3)
    evidence = []
    for result in results:
        evidence.append(
            {
                "doc_id": result["doc_id"],
                "snippet": truncate(result["text"], 360),
                "page_or_row": result["page_or_row"],
                "score": result["score"],
            }
        )
    if not results:
        status = "unsupported"
    elif results[0]["score"] >= config.evidence_threshold:
        status = "supported"
    else:
        status = "partial"
    return {"topic": topic, "status": status, "evidence": evidence}


def build_requirements(
    brief: str,
    index: Any,
    answers: list[dict[str, Any]],
    llm: LLMClient,
    config: Config,
) -> dict[str, Any]:
    summary = index.summary()
    topics = extract_topics(brief)
    if len(topics) < 4:
        for chunk in index.chunks[:8]:
            candidate = truncate(first_sentence(chunk["text"]), 90)
            if candidate and norm(candidate) not in {norm(topic) for topic in topics}:
                topics.append(candidate)
            if len(topics) >= 4:
                break
    topic_records = [_evidence_for_topic(topic, index, config) for topic in topics[:10]]
    must_refuse = extract_refusals(brief)
    for record in topic_records:
        if record["status"] == "unsupported":
            must_refuse.append(f"Requests about {record['topic']} when the supplied documents do not cover it")
    supported = [record["topic"] for record in topic_records if record["status"] == "supported"]
    partial = [record["topic"] for record in topic_records if record["status"] == "partial"]
    unsupported = [record["topic"] for record in topic_records if record["status"] == "unsupported"]
    if not supported and not partial and index.chunks:
        supported = [truncate(first_sentence(index.chunks[0]["text"]), 90)]
        for record in topic_records:
            if record["topic"] == supported[0]:
                record["status"] = "supported"
        unsupported = [topic for topic in unsupported if topic not in supported]
    if unsupported:
        decision = "proceed_with_refusals" if supported or partial else "abort"
    else:
        decision = "proceed"
    fallback: dict[str, Any] = {
        "brief": brief,
        "scope": {
            "in_scope": supported + partial,
            "out_of_scope": must_refuse,
        },
        "audience": _infer_audience(brief),
        "tone": _infer_tone(brief),
        "must_answer_topics": topic_records,
        "must_refuse_topics": must_refuse,
        "clarifications": answers,
        "evidence_map": topic_records,
        "groundability": {
            "supported": supported,
            "partial": partial,
            "unsupported": unsupported,
            "decision": decision,
            "reasons": [
                "Groundability is based only on snippets retrieved from the supplied documents.",
                "Unsupported topics are converted to refusal rules.",
            ],
        },
    }
    payload = {"brief": brief, "document_summary": summary, "answers": answers, "fallback": fallback}
    result = llm.complete_json("requirements", get_prompt("requirements_writer"), json.dumps(payload), lambda: fallback)
    if isinstance(result, dict):
        if isinstance(result.get("audience"), str):
            fallback["audience"] = result["audience"]
        if isinstance(result.get("tone"), str):
            fallback["tone"] = result["tone"]
    requirements_id = new_id("req", brief)
    fallback["id"] = requirements_id
    validate_requirements(fallback)
    return fallback


def write_requirements(out_dir: Path, requirements: dict[str, Any]) -> None:
    write_json(out_dir / "requirements.json", requirements)
    lines = [
        f"# Requirements: {requirements['id']}",
        "",
        "## Brief",
        requirements["brief"],
        "",
        "## Scope",
        "### In scope",
    ]
    lines += [f"- {item}" for item in requirements["scope"]["in_scope"]]
    lines += ["", "### Out of scope"]
    lines += [f"- {item}" for item in requirements["scope"]["out_of_scope"]]
    lines += ["", "## Audience", requirements["audience"], "", "## Tone", requirements["tone"], ""]
    lines += ["## Must-answer topics"]
    for item in requirements["must_answer_topics"]:
        lines.append(f"- **{item['topic']}** ({item['status']})")
        for evidence in item["evidence"]:
            lines.append(f"  - {evidence['doc_id']} ({evidence['page_or_row']}): {truncate(evidence['snippet'], 160)}")
    lines += ["", "## Must-refuse topics"]
    lines += [f"- {item}" for item in requirements["must_refuse_topics"]]
    lines += ["", "## Groundability", f"Decision: {requirements['groundability']['decision']}"]
    lines += [f"- Supported: {item}" for item in requirements["groundability"]["supported"]]
    lines += [f"- Partial: {item}" for item in requirements["groundability"]["partial"]]
    lines += [f"- Unsupported: {item}" for item in requirements["groundability"]["unsupported"]]
    lines += ["", "## Clarifications"]
    for item in requirements["clarifications"]:
        assumed = "assumed" if item["assumed"] else "answered"
        lines.append(f"- {item['question']} — {item['answer']} ({assumed})")
    write_text(out_dir / "requirements.md", "\n".join(lines) + "\n")
    write_json(out_dir / "evidence_map.json", requirements["evidence_map"])
