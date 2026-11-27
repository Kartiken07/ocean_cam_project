import json
from typing import Any

from .config import Config
from .llm import LLMClient
from .prompts import get_prompt
from .schemas import validate_agent
from .util import new_id, safe_name, truncate


def _hard_rules(requirements: dict[str, Any], tools: list[dict[str, str]]) -> str:
    lines = ["Non-negotiable ForgeAI rules:"]
    lines.append("1. Use only the supplied context and attached tool outputs as factual evidence.")
    lines.append("2. Cite the document ID for every factual claim.")
    lines.append("3. If evidence is missing, say that the supplied documents do not cover the answer.")
    lines.append("4. Do not answer questions covered by the refusal rules.")
    lines.append(
        "5. Ask a concise clarifying question only when the question is genuinely vague "
        "(for example 'What is the policy?'); short but specific questions must be answered directly."
    )
    if tools:
        attached = ", ".join(item["id"] for item in tools)
        lines.append(f"6. Only these tools are attached: {attached}.")
    else:
        lines.append("6. No tools are attached; do not imply tool use.")
    return "\n".join(lines)


def build_system_prompt(requirements: dict[str, Any], tools: list[dict[str, str]]) -> str:
    lines = [get_prompt("agent_system_rules"), ""]
    lines.append(f"Audience: {requirements['audience']}")
    lines.append(f"Tone: {requirements['tone']}")
    lines.append("")
    lines.append("Must-answer topics:")
    for item in requirements["must_answer_topics"]:
        if item["status"] in {"supported", "partial"}:
            suffix = " (partially supported; state limits)" if item["status"] == "partial" else ""
            lines.append(f"- {item['topic']}{suffix}")
    lines.append("")
    lines.append("Must-refuse topics:")
    for item in requirements["must_refuse_topics"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append(_hard_rules(requirements, tools))
    return "\n".join(lines)


def generate_agent(
    requirements: dict[str, Any],
    tools: list[dict[str, str]],
    index: Any,
    llm: LLMClient,
    config: Config,
) -> dict[str, Any]:
    brief = requirements["brief"]
    doc_count = max(len(index.documents), 1)
    name = "forgeai-" + safe_name(" ".join(brief.split()[:5]))
    retrieval = {
        "strategy": "bm25",
        "chunk_size": 900,
        "overlap": 120,
        "top_k": 3 if doc_count <= 3 else 4,
        "score_threshold": 0.0,
        "query_hints": [item["topic"] for item in requirements["must_answer_topics"] if item["status"] == "supported"][:5],
        "document_count": doc_count,
    }
    fallback: dict[str, Any] = {
        "version": 1,
        "id": new_id("agent", brief),
        "name": name,
        "brief": brief,
        "requirements_ref": "requirements.json",
        "model": {
            "provider": config.llm_mode,
            "model_name": config.model,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        },
        "system_prompt": build_system_prompt(requirements, tools),
        "retrieval": retrieval,
        "tools": tools,
        "output_contract": {
            "format": "markdown",
            "required_sections": ["Answer", "Sources", "Confidence"],
            "must_cite_sources": True,
            "refusal_behavior": {
                "must_say_unsupported": True,
                "must_not_guess": True,
            },
        },
        "refusal_rules": requirements["must_refuse_topics"],
    }
    payload = {
        "requirements": requirements,
        "tools": tools,
        "document_types": sorted({document["doc_type"] for document in index.documents}),
        "fallback": fallback,
    }
    sentinel = {"_forgeai_fallback": True}
    result = llm.complete_json("agent_generation", get_prompt("agent_generation"), json.dumps(payload), lambda: sentinel)
    if isinstance(result, dict) and "_forgeai_fallback" not in result:
        if isinstance(result.get("system_prompt"), str) and len(result["system_prompt"]) > 80:
            fallback["system_prompt"] = result["system_prompt"] + "\n\n" + _hard_rules(requirements, tools)
        if isinstance(result.get("retrieval"), dict):
            for key in ["chunk_size", "overlap", "top_k"]:
                value = result["retrieval"].get(key)
                if isinstance(value, int) and value > 0:
                    fallback["retrieval"][key] = value
    fallback["tools"] = tools
    fallback["refusal_rules"] = requirements["must_refuse_topics"]
    fallback["system_prompt"] = truncate(fallback["system_prompt"], 12000)
    validate_agent(fallback)
    return fallback
