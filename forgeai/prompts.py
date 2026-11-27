from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROMPT_DIR = PROJECT_ROOT / "prompts"

FALLBACK_PROMPTS: dict[str, str] = {
    "intake_system": "You are an requirements interviewer. Ask only useful questions. Return JSON.",
    "requirements_writer": "Turn a brief, document summary, and answers into a structured requirements document. Return JSON only.",
    "groundability_check": "Decide whether each requested topic is supported by the supplied evidence. Return JSON only.",
    "tool_selection": "Select only tools required by the brief. Return JSON only.",
    "agent_generation": "Generate a declarative agent definition. Return JSON only.",
    "eval_generation": "Generate grounded evaluation cases. Return JSON only.",
    "judge_rubric": "Judge answer correctness and grounding against evidence. Return JSON only.",
    "critic": "Classify failures into retrieval_miss, prompt_defect, hallucination, or wrong_refusal. Return JSON only.",
    "targeted_fix": "Propose the smallest targeted patch that addresses the listed failures. Return JSON only.",
    "agent_system_rules": "Answer only from supplied evidence. Cite sources. Refuse unsupported requests.",
    "document_synthesis_hr": "Synthesize realistic HR policy documents.",
    "document_synthesis_spares": "Synthesize a ship-spares catalogue and supplier documents.",
}


def get_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.md"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return FALLBACK_PROMPTS.get(name, "")
