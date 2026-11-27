import os
from dataclasses import dataclass
from typing import Any


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass
class Config:
    llm_mode: str = "stub"
    model: str = "llama3.2"
    timeout_seconds: int = 120
    seed: int = 17
    max_iterations: int = 3
    temperature: float = 0.0
    max_tokens: int = 900
    pass_threshold: float = 0.90
    grounding_threshold: float = 0.95
    refusal_threshold: float = 1.00
    evidence_threshold: float = 0.06
    token_budget: int | None = None
    time_budget_seconds: int | None = None

    @classmethod
    def from_env(cls, **overrides: Any) -> "Config":
        values: dict[str, Any] = {
            "llm_mode": os.getenv("FORGEAI_LLM_MODE", "stub"),
            "model": os.getenv("FORGEAI_MODEL", "llama3.2"),
            "timeout_seconds": _int("FORGEAI_TIMEOUT", 120),
            "seed": _int("FORGEAI_SEED", 17),
            "max_iterations": _int("FORGEAI_MAX_ITERATIONS", 3),
            "temperature": _float("FORGEAI_TEMPERATURE", 0.0),
            "max_tokens": _int("FORGEAI_MAX_TOKENS", 900),
            "pass_threshold": _float("FORGEAI_PASS_THRESHOLD", 0.90),
            "grounding_threshold": _float("FORGEAI_GROUNDING_THRESHOLD", 0.95),
            "refusal_threshold": _float("FORGEAI_REFUSAL_THRESHOLD", 1.00),
            "evidence_threshold": _float("FORGEAI_EVIDENCE_THRESHOLD", 0.06),
        }
        token_budget = os.getenv("FORGEAI_TOKEN_BUDGET")
        time_budget = os.getenv("FORGEAI_TIME_BUDGET")
        if token_budget:
            values["token_budget"] = int(token_budget)
        if time_budget:
            values["time_budget_seconds"] = int(time_budget)
        values.update(overrides)
        return cls(**values)

    def as_dict(self) -> dict[str, Any]:
        return {
            "llm_mode": self.llm_mode,
            "model": self.model,
            "seed": self.seed,
            "max_iterations": self.max_iterations,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "pass_threshold": self.pass_threshold,
            "grounding_threshold": self.grounding_threshold,
            "refusal_threshold": self.refusal_threshold,
            "evidence_threshold": self.evidence_threshold,
            "token_budget": self.token_budget,
            "time_budget_seconds": self.time_budget_seconds,
        }
