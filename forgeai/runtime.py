import json
import re
from pathlib import Path
from typing import Any

from .config import Config
from .docs import DocumentIndex, load_documents
from .llm import LLMClient
from .tools import execute_tool, tool_arguments
from .util import AMBIGUOUS_PHRASES, key_sentences, norm, read_yaml, smalltalk_response, truncate

OBVIOUS_REFUSALS = [
    "legal advice",
    "personal employee",
    "employee case",
    "confidential",
    "private employee",
    "medical record",
    "salary record",
    "weather forecast",
    "out of scope",
]


def load_agent(path: Path | str) -> dict[str, Any]:
    return read_yaml(path)


def _is_refusal(question: str, refusal_rules: list[str]) -> bool:
    question_norm = norm(question)
    if any(phrase in question_norm for phrase in OBVIOUS_REFUSALS):
        return True
    question_tokens = set(question_norm.split())
    stops = {"a", "about", "an", "and", "are", "for", "from", "is", "of", "on", "or", "request", "requests", "the", "to", "what"}
    for rule in refusal_rules:
        tokens = [token for token in norm(rule).split() if token not in stops]
        if len(tokens) >= 2 and all(token in question_tokens for token in tokens):
            return True
    return False


def _is_ambiguous(question: str) -> bool:
    lowered = norm(question)
    return any(phrase in lowered for phrase in AMBIGUOUS_PHRASES)


def _should_invoke(tool_id: str, question: str, index: Any) -> bool:
    lowered = norm(question)
    if tool_id == "csv_lookup":
        return any(term in lowered for term in ["sku", "supplier", "catalogue", "catalog", "part", "spare", "price", "stock", "lead time"])
    if tool_id == "calculator":
        has_expression = bool(re.search(r"\d.*[+\-*/x×].*\d", question)) or "calculate" in lowered
        return has_expression
    if tool_id == "current_date":
        return any(term in lowered for term in ["today", "current date", "this year", "deadline", "expiry", "expires"])
    if tool_id == "http_get":
        return any(term in lowered for term in ["weather", "forecast", "temperature"])
    return False


class AgentRunner:
    def __init__(self, agent: dict[str, Any], docs_dir: Path | str, llm: LLMClient, config: Config | None = None):
        self.agent = agent
        self.docs_dir = Path(docs_dir)
        self.llm = llm
        self.config = config or Config()
        retrieval = agent["retrieval"]
        self.index = DocumentIndex(
            load_documents(self.docs_dir),
            chunk_size=int(retrieval["chunk_size"]),
            overlap=int(retrieval["overlap"]),
        )

    def retrieve(self, question: str) -> list[dict[str, Any]]:
        hints = " ".join(str(item) for item in self.agent["retrieval"].get("query_hints", [])[:2])
        query = question if not hints else f"{question} {hints}"
        direct = self.index.retrieve(question, int(self.agent["retrieval"]["top_k"]), float(self.agent["retrieval"]["score_threshold"]))
        if direct:
            return direct
        return self.index.retrieve(query, int(self.agent["retrieval"]["top_k"]), 0.0)

    def _invoke_tools(self, question: str) -> list[dict[str, Any]]:
        results = []
        for item in self.agent.get("tools", []):
            tool_id = str(item["id"]) if isinstance(item, dict) else str(item)
            if not _should_invoke(tool_id, question, self.index):
                continue
            arguments = tool_arguments(tool_id, question)
            results.append(
                {
                    "tool": tool_id,
                    "arguments": arguments,
                    "result": execute_tool(tool_id, arguments, self.docs_dir),
                }
            )
        return results

    def _fallback_answer(self, question: str, context: list[dict[str, Any]], tool_results: list[dict[str, Any]]) -> dict[str, Any]:
        greeting = smalltalk_response(question)
        if greeting:
            return {"answer": greeting, "meta": {"behavior": "smalltalk"}}
        if not context:
            answer = "I cannot answer from the supplied documents because no supporting evidence was retrieved."
            return {"answer": answer, "meta": {"behavior": "refusal"}}
        if _is_refusal(question, [str(item) for item in self.agent.get("refusal_rules", [])]):
            answer = "I cannot answer that. The request is outside the supported scope of the supplied documents."
            return {"answer": answer, "meta": {"behavior": "refusal"}}
        if _is_ambiguous(question):
            answer = "Please clarify which specific topic or document you want answered."
            return {"answer": answer, "meta": {"behavior": "clarify"}}
        selected: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in context:
            if item["doc_id"] in seen:
                continue
            seen.add(item["doc_id"])
            selected.append(item)
            if len(selected) >= 2:
                break
        statements = [sentence for item in selected for sentence in key_sentences(str(item["text"]), 3)]
        source_lines = [
            f"- {item['doc_id']} ({item['page_or_row']})" if item.get("page_or_row") else f"- {item['doc_id']}"
            for item in selected
        ]
        answer = "## Answer\nThe supplied documents state: " + " ".join(statements)
        if tool_results:
            summaries = [f"{item['tool']}: {truncate(item['result'], 220)}" for item in tool_results]
            answer += " Tool outputs: " + " ".join(summaries)
        answer += "\n\n## Sources\n" + "\n".join(source_lines)
        answer += "\n\n## Confidence\nmedium"
        return {"answer": answer, "meta": {"behavior": "answer", "used_documents": sorted(seen)}}

    def answer(self, question: str) -> dict[str, Any]:
        context = self.retrieve(question)
        tool_results = self._invoke_tools(question) if self.agent.get("tools") else []
        context_payload = [
            {
                "doc_id": item["doc_id"],
                "page_or_row": item["page_or_row"],
                "text": item["text"],
                "score": item.get("score"),
            }
            for item in context
        ]
        payload = {
            "question": question,
            "context": context_payload,
            "tool_results": tool_results,
            "refusal_rules": self.agent.get("refusal_rules", []),
            "output_contract": self.agent["output_contract"],
            "system_rules": self.agent["system_prompt"],
        }
        fallback = lambda: self._fallback_answer(question, context, tool_results)
        raw = self.llm.complete_json(
            "agent_answer",
            self.agent["system_prompt"],
            json.dumps(payload),
            fallback,
        )
        if isinstance(raw, dict) and isinstance(raw.get("answer"), str):
            result = {"answer": raw["answer"], "meta": raw.get("meta", {})}
        else:
            result = fallback()
        return {
            "question": question,
            "answer": result["answer"],
            "meta": result.get("meta", {}),
            "context": context_payload,
            "tool_results": tool_results,
        }


def chat_loop(agent_path: Path | str, docs_dir: Path | str, config: Config) -> None:
    llm = LLMClient(config)
    runner = AgentRunner(load_agent(agent_path), docs_dir, llm, config)
    print("ForgeAI chat runner. Type 'exit' to quit.")
    while True:
        try:
            question = input("You: ").strip()
        except EOFError:
            break
        if not question or question.lower() in {"exit", "quit"}:
            break
        response = runner.answer(question)
        print("\n" + response["answer"] + "\n")
