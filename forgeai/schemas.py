from typing import Any


class SchemaError(ValueError):
    pass


def require_keys(value: Any, keys: list[str], name: str) -> None:
    if not isinstance(value, dict):
        raise SchemaError(f"{name} must be an object")
    missing = [key for key in keys if key not in value]
    if missing:
        raise SchemaError(f"{name} missing keys: {', '.join(missing)}")


def validate_requirements(value: Any) -> None:
    require_keys(
        value,
        [
            "brief",
            "scope",
            "audience",
            "tone",
            "must_answer_topics",
            "must_refuse_topics",
            "clarifications",
            "evidence_map",
            "groundability",
        ],
        "requirements",
    )
    require_keys(value["scope"], ["in_scope", "out_of_scope"], "requirements.scope")
    require_keys(
        value["groundability"],
        ["supported", "partial", "unsupported", "decision"],
        "requirements.groundability",
    )
    if not isinstance(value["must_answer_topics"], list):
        raise SchemaError("requirements.must_answer_topics must be a list")
    for topic in value["must_answer_topics"]:
        require_keys(topic, ["topic", "status", "evidence"], "must_answer_topic")


def validate_agent(value: Any) -> None:
    require_keys(
        value,
        [
            "version",
            "name",
            "brief",
            "requirements_ref",
            "model",
            "system_prompt",
            "retrieval",
            "tools",
            "output_contract",
            "refusal_rules",
        ],
        "agent",
    )
    require_keys(
        value["retrieval"],
        ["strategy", "chunk_size", "overlap", "top_k", "score_threshold", "query_hints"],
        "agent.retrieval",
    )
    require_keys(value["model"], ["provider", "model_name", "temperature", "max_tokens"], "agent.model")
    require_keys(
        value["output_contract"],
        ["format", "required_sections", "must_cite_sources", "refusal_behavior"],
        "agent.output_contract",
    )
    if not isinstance(value["tools"], list):
        raise SchemaError("agent.tools must be a list")


def validate_eval_case(value: Any) -> None:
    require_keys(value, ["id", "type", "question", "expected", "generated_from"], "eval_case")
    require_keys(value["expected"], ["behavior", "grounding", "key_facts"], "eval_case.expected")
    if value["type"] not in {"answerable", "refusal", "edge_cross_doc", "edge_ambiguous"}:
        raise SchemaError(f"unknown eval type: {value['type']}")
    if not isinstance(value["expected"]["grounding"], list):
        raise SchemaError("eval_case.expected.grounding must be a list")
    for item in value["expected"]["grounding"]:
        require_keys(item, ["doc_id", "snippet", "page_or_row"], "eval grounding")


def validate_scorecard(value: Any) -> None:
    require_keys(
        value,
        [
            "iteration",
            "total_cases",
            "passed",
            "failed",
            "pass_rate",
            "average_score",
            "grounding_rate",
            "refusal_rate",
            "failure_counts",
        ],
        "scorecard",
    )
