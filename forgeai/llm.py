import json
import re
import subprocess
import time
from typing import Any, Callable

from .config import Config
from .util import AMBIGUOUS_PHRASES, key_sentences, norm, smalltalk_response, truncate


ANSI_PATTERN = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")


class LLMError(RuntimeError):
    pass


def extract_json(text: str) -> Any:
    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character not in "{[":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
            return value
        except json.JSONDecodeError:
            continue
    raise LLMError("No JSON object found in model output")


def _stop_words() -> set[str]:
    return {
        "a",
        "about",
        "an",
        "and",
        "are",
        "for",
        "from",
        "is",
        "of",
        "on",
        "or",
        "questions",
        "request",
        "requests",
        "should",
        "the",
        "to",
        "what",
    }


def _matches_refusal(question: str, rules: list[str]) -> bool:
    question_tokens = set(norm(question).split())
    stops = _stop_words()
    for rule in rules:
        rule_tokens = [token for token in norm(rule).split() if token not in stops]
        if len(rule_tokens) >= 2 and all(token in question_tokens for token in rule_tokens):
            return True
    explicit = [
        "legal advice",
        "personal employee",
        "employee case",
        "confidential",
        "private employee",
        "medical record",
        "salary record",
        "weather forecast",
    ]
    question_norm = norm(question)
    return any(phrase in question_norm for phrase in explicit)


def _stub_answer(payload: dict[str, Any]) -> dict[str, Any]:
    question = str(payload.get("question", ""))
    context = payload.get("context", []) or []
    refusal_rules = [str(item) for item in payload.get("refusal_rules", []) or []]
    greeting = smalltalk_response(question)
    if greeting:
        return {"answer": greeting, "meta": {"behavior": "smalltalk"}}
    if not context:
        text = "I cannot answer from the supplied documents because no supporting evidence was retrieved."
        return {"answer": text, "meta": {"behavior": "refusal"}}
    if _matches_refusal(question, refusal_rules):
        text = "I cannot answer that. The request is outside the supported scope of the supplied documents."
        return {"answer": text, "meta": {"behavior": "refusal"}}
    question_norm = norm(question)
    ambiguous = any(phrase in question_norm for phrase in AMBIGUOUS_PHRASES)
    if ambiguous:
        text = "Please clarify which specific topic or document you want answered."
        return {"answer": text, "meta": {"behavior": "clarify"}}
    statements = []
    source_lines = []
    seen: set[str] = set()
    for item in context:
        doc_id = str(item.get("doc_id", "unknown"))
        if doc_id in seen:
            continue
        seen.add(doc_id)
        statements.extend(key_sentences(str(item.get("text", "")), 3))
        location = item.get("page_or_row", "")
        source_lines.append(f"- {doc_id} ({location})" if location else f"- {doc_id}")
        if len(seen) >= 2:
            break
    answer = "## Answer\nThe supplied documents state: " + " ".join(statements)
    answer += "\n\n## Sources\n" + "\n".join(source_lines)
    answer += "\n\n## Confidence\nmedium"
    return {
        "answer": answer,
        "meta": {"behavior": "answer", "used_documents": sorted(seen)},
    }


class LLMClient:
    def __init__(self, config: Config):
        self.config = config
        self.call_count = 0
        self.estimated_tokens = 0

    @property
    def usage(self) -> dict[str, int]:
        return {
            "calls": self.call_count,
            "estimated_tokens": self.estimated_tokens,
        }

    def budget_exceeded(self) -> bool:
        if self.config.token_budget and self.estimated_tokens >= self.config.token_budget:
            return True
        return False

    def complete(
        self,
        task: str,
        system: str,
        user: str,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        self.call_count += 1
        self.estimated_tokens += int(len(system.split()) * 1.3 + len(user.split()) * 1.3)
        if self.config.llm_mode == "stub":
            if task == "agent_answer":
                payload = _load_payload(user)
                return json.dumps(_stub_answer(payload))
            return ""
        if self.config.llm_mode == "ollama":
            prompt = f"{system}\n\n{user}"
            started = time.monotonic()
            result = subprocess.run(
                ["ollama", "run", self.config.model],
                input=prompt,
                text=True,
                capture_output=True,
                timeout=self.config.timeout_seconds,
                check=False,
            )
            if result.returncode != 0:
                raise LLMError(truncate(result.stderr or "Ollama call failed", 500))
            elapsed = time.monotonic() - started
            if self.config.time_budget_seconds and elapsed > self.config.time_budget_seconds:
                raise LLMError("Time budget exceeded")
            return ANSI_PATTERN.sub("", result.stdout).strip()
        raise LLMError(f"Unsupported LLM mode: {self.config.llm_mode}")

    def complete_json(
        self,
        task: str,
        system: str,
        user: str,
        fallback: Callable[[], Any],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Any:
        try:
            raw = self.complete(task, system, user, temperature=temperature, max_tokens=max_tokens)
            if not raw.strip():
                return fallback()
            value = extract_json(raw)
            if isinstance(value, dict) and not value:
                return fallback()
            return value
        except Exception:
            return fallback()


def _load_payload(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}
