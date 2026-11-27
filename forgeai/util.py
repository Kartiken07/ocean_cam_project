import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def ensure_dir(path: Path | str) -> Path:
    result = Path(path)
    result.mkdir(parents=True, exist_ok=True)
    return result


def read_text(path: Path | str) -> str:
    return Path(path).read_text(encoding="utf-8")


def write_text(path: Path | str, text: str) -> Path:
    target = Path(path)
    ensure_dir(target.parent)
    target.write_text(text, encoding="utf-8")
    return target


def read_json(path: Path | str) -> Any:
    return json.loads(read_text(path))


def write_json(path: Path | str, value: Any) -> Path:
    return write_text(path, json.dumps(value, indent=2, sort_keys=False) + "\n")


def write_jsonl(path: Path | str, rows: Iterable[Any]) -> Path:
    body = "".join(json.dumps(row, sort_keys=False) + "\n" for row in rows)
    return write_text(path, body)


def append_jsonl(path: Path | str, row: Any) -> Path:
    target = Path(path)
    ensure_dir(target.parent)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=False) + "\n")
    return target


def write_yaml(path: Path | str, value: Any) -> Path:
    yaml_module: Any = __import__("yaml")
    return write_text(path, yaml_module.safe_dump(value, sort_keys=False, allow_unicode=True))


def read_yaml(path: Path | str) -> Any:
    yaml_module: Any = __import__("yaml")
    return yaml_module.safe_load(read_text(path))


def new_id(prefix: str, text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(text).lower())).strip()


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text).lower())


AMBIGUOUS_PHRASES = ["what is the policy", "tell me about it", "what should i do here"]
GREETINGS = {"bye", "good afternoon", "good evening", "good morning", "hello", "hey", "hi"}
THANKS = {"bye bye", "goodbye", "thanks", "thank you", "thankyou"}


def smalltalk_response(question: str) -> str | None:
    lowered = norm(question)
    if lowered in GREETINGS:
        return "Hello! I can answer questions about the supplied documents. What would you like to know?"
    if lowered in THANKS:
        return "You're welcome."
    return None


def contains_fact(answer: str, fact: str) -> bool:
    answer_norm = norm(answer)
    fact_norm = norm(fact)
    if not fact_norm:
        return True
    if fact_norm in answer_norm:
        return True
    fact_tokens = tokens(fact)
    answer_tokens = set(tokens(answer))
    if len(fact_tokens) >= 4:
        overlap = sum(1 for token in fact_tokens if token in answer_tokens) / len(fact_tokens)
        return overlap >= 0.85
    return False


def truncate(text: str, limit: int = 240) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"


def bm25_score(query_tokens: list[str], doc_tokens: list[str], avg_len: float, k1: float = 1.5, b: float = 0.75) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    counts = Counter(doc_tokens)
    length = len(doc_tokens)
    score = 0.0
    for token in set(query_tokens):
        frequency = counts.get(token, 0)
        if not frequency:
            continue
        denominator = frequency + k1 * (1 - b + b * length / max(avg_len, 1.0))
        score += math.log(1.0 + frequency) * (1.0 / denominator)
    return score


def first_sentence(text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+|\n+", re.sub(r"\s+", " ", text).strip())
    for part in parts:
        if len(norm(part)) >= 3:
            return part.strip()
    return truncate(text, 160)


def key_sentences(text: str, limit: int = 3) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", re.sub(r"\s+", " ", text).strip())
    results: list[str] = []
    for part in parts:
        cleaned = part.strip()
        if cleaned.startswith("#") or len(cleaned.split()) < 5:
            continue
        if len(norm(cleaned)) >= 4:
            results.append(cleaned)
        if len(results) >= limit:
            break
    return results or [truncate(text, 160)]


def safe_name(text: str) -> str:
    result = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return result or "item"
