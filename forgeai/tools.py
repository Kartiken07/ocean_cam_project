import ast
import csv
import json
import operator
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import urlopen

from .llm import LLMClient
from .prompts import get_prompt
from .util import norm

TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "csv_lookup": {
        "description": "Filter and look up rows in a CSV document.",
        "triggers": ["catalogue", "catalog", "inventory", "sku", "supplier", "spares", "spare part", "spreadsheet", "csv", "parts list"],
        "doc_types": ["csv"],
    },
    "calculator": {
        "description": "Evaluate safe arithmetic expressions.",
        "triggers": ["calculate", "calculation", "total cost", "total price", "percentage", "discount", "quantity", "budget", "sum", "multiply", "subtract"],
        "doc_types": ["csv", "pdf", "text"],
    },
    "http_get": {
        "description": "Call an allowlisted keyless public HTTP API.",
        "triggers": ["weather", "forecast", "open meteo", "live api", "exchange rate", "stock price"],
        "doc_types": [],
    },
    "current_date": {
        "description": "Return the current date and timezone.",
        "triggers": ["current date", "today", "this year", "deadline", "expiry", "expires", "leave year", "time sensitive"],
        "doc_types": ["csv", "pdf", "text"],
    },
}


def _rule_based_tools(brief: str, doc_types: set[str]) -> set[str]:
    lowered = norm(brief)
    selected: set[str] = set()
    for tool_id, spec in TOOL_REGISTRY.items():
        if any(trigger in lowered for trigger in spec["triggers"]):
            if tool_id == "csv_lookup" and "csv" not in doc_types:
                continue
            if tool_id == "http_get" and not any(trigger in lowered for trigger in ["weather", "forecast", "open meteo", "live api"]):
                continue
            selected.add(tool_id)
    return selected


def validate_tools(proposed: list[str], brief: str, doc_types: set[str]) -> list[str]:
    allowed = _rule_based_tools(brief, doc_types)
    seen: set[str] = set()
    result: list[str] = []
    for tool_id in proposed:
        if tool_id in TOOL_REGISTRY and tool_id in allowed and tool_id not in seen:
            seen.add(tool_id)
            result.append(tool_id)
    for tool_id in _rule_based_tools(brief, doc_types):
        if tool_id not in seen:
            result.append(tool_id)
    order = list(TOOL_REGISTRY.keys())
    return sorted(result, key=order.index)


def select_tools(brief: str, requirements: dict[str, Any], index: Any, llm: LLMClient) -> list[dict[str, str]]:
    doc_types = {document["doc_type"] for document in index.documents}
    payload = {
        "brief": brief,
        "document_types": sorted(doc_types),
        "must_refuse_topics": requirements["must_refuse_topics"],
        "registry": TOOL_REGISTRY,
    }
    fallback = {"tools": [{"id": tool_id, "reason": "Required by the brief and document types"} for tool_id in sorted(_rule_based_tools(brief, doc_types))]}
    result = llm.complete_json("tool_selection", get_prompt("tool_selection"), json.dumps(payload), lambda: fallback)
    proposed: list[str] = []
    if isinstance(result, dict):
        for item in result.get("tools", []) or []:
            if isinstance(item, dict) and item.get("id"):
                proposed.append(str(item["id"]))
            elif isinstance(item, str):
                proposed.append(item)
    selected = validate_tools(proposed, brief, doc_types)
    return [
        {
            "id": tool_id,
            "reason": TOOL_REGISTRY[tool_id]["description"],
        }
        for tool_id in selected
    ]


_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
        return _BINARY_OPERATORS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    raise ValueError("Unsupported expression")


def calculator(expression: str) -> str:
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval_node(tree)
        return str(round(value, 6))
    except Exception as exc:
        return f"calculator error: {exc}"


def csv_lookup(query: str, docs_dir: Path | str, path: str | None = None) -> str:
    directory = Path(docs_dir)
    candidates = [Path(path)] if path and Path(path).is_file() else sorted(directory.rglob("*.csv"))
    if not candidates:
        return "csv_lookup error: no CSV document found"
    query_terms = [term for term in norm(query).split() if len(term) > 2]
    rows: list[str] = []
    for candidate in candidates:
        with candidate.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            reader = csv.DictReader(handle)
            for row_number, row in enumerate(reader, start=2):
                haystack = norm(" ".join(str(value) for value in row.values()))
                if not query_terms or any(term in haystack for term in query_terms):
                    rows.append(f"row {row_number}: " + json.dumps(row, sort_keys=False))
                if len(rows) >= 8:
                    break
        if len(rows) >= 8:
            break
    return "\n".join(rows) if rows else "csv_lookup: no matching rows"


def http_get(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not (host == "open-meteo.com" or host.endswith(".open-meteo.com")):
        return "http_get error: domain not allowlisted"
    try:
        with urlopen(url, timeout=5) as response:
            return response.read(4000).decode("utf-8", errors="replace")
    except Exception as exc:
        return f"http_get error: {exc}"


def execute_tool(tool_id: str, arguments: dict[str, Any], docs_dir: Path | str) -> str:
    if tool_id == "current_date":
        return datetime.now().astimezone().isoformat()
    if tool_id == "calculator":
        return calculator(str(arguments.get("expression", "")))
    if tool_id == "csv_lookup":
        return csv_lookup(str(arguments.get("query", "")), docs_dir, arguments.get("path"))
    if tool_id == "http_get":
        return http_get(str(arguments.get("url", "")))
    return f"unknown tool: {tool_id}"


def tool_arguments(tool_id: str, question: str) -> dict[str, Any]:
    if tool_id == "csv_lookup":
        return {"query": question}
    if tool_id == "calculator":
        expression = question.strip().strip("?")
        for prefix in ["calculate", "what is", "how much is"]:
            if expression.lower().startswith(prefix):
                expression = expression[len(prefix) :].strip()
        expression = expression.replace("x", "*").replace("×", "*")
        return {"expression": expression}
    if tool_id == "http_get":
        return {"url": "https://api.open-meteo.com/v1/forecast?latitude=0&longitude=0&current=temperature_2m"}
    return {}
