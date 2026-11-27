import argparse
import json
from pathlib import Path
from typing import Any

from .config import Config
from .docs import DocumentIndex, load_documents
from .evals import generate_evals
from .generator import generate_agent
from .intake import build_requirements, conduct_interview, write_requirements
from .llm import LLMClient
from .loop import optimize, run_evals
from .prompts import FALLBACK_PROMPTS, PROMPT_DIR, get_prompt
from .reporting import write_report
from .runtime import AgentRunner, chat_loop, load_agent
from .tools import select_tools
from .util import append_jsonl, ensure_dir, iso_now, read_json, read_text, write_jsonl, write_text, write_yaml


def _config_from_args(args: argparse.Namespace) -> Config:
    overrides: dict[str, Any] = {}
    for name in ["llm_mode", "model", "seed", "max_iterations", "pass_threshold"]:
        value = getattr(args, name, None)
        if value is not None:
            overrides[name] = value
    return Config.from_env(**overrides)


def _add_model_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--llm-mode", choices=["stub", "ollama"], default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--seed", type=int, default=None)


def _event(log_path: Path, event: str, **details: Any) -> None:
    append_jsonl(log_path, {"time": iso_now(), "event": event, **details})


def cmd_run(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    out = ensure_dir(args.out)
    log_path = out / "run_log.jsonl"
    brief = read_text(args.brief)
    documents = load_documents(args.docs)
    if not documents:
        raise SystemExit(f"No supported documents found in {args.docs}")
    index = DocumentIndex(documents, chunk_size=900, overlap=120)
    llm = LLMClient(config)
    _event(log_path, "start", config=config.as_dict(), document_count=len(documents))

    answers = conduct_interview(brief, index.summary(), llm, interactive=args.interactive)
    requirements = build_requirements(brief, index, answers, llm, config)
    write_requirements(out, requirements)
    _event(log_path, "requirements", decision=requirements["groundability"]["decision"])

    if requirements["groundability"]["decision"] == "abort":
        message = (
            "# ForgeAI final quality report\n\n"
            "## Aborted\n\n"
            "The brief has no must-answer topic supported by the supplied documents. "
            "ForgeAI did not generate an agent because doing so would require hallucinating the missing knowledge.\n\n"
            f"Unsupported topics: {', '.join(requirements['groundability']['unsupported'])}\n"
        )
        write_text(out / "final" / "report.md", message)
        _event(log_path, "abort", reason="unsupported_requirements")
        print("Aborted: no supported must-answer topics. See final/report.md.")
        return 2

    tools = select_tools(brief, requirements, index, llm)
    agent = generate_agent(requirements, tools, index, llm, config)
    write_yaml(out / "agent.yaml", agent)
    _event(log_path, "agent_generated", tools=[item["id"] for item in tools])

    cases = generate_evals(index, requirements, llm, config)
    write_jsonl(out / "evals.jsonl", cases)
    _event(log_path, "evals_generated", case_count=len(cases))

    initial_dir = out / "iterations" / "iter_0"
    initial = run_evals(agent, cases, args.docs, llm, config, initial_dir, 0)
    write_yaml(initial_dir / "agent.yaml", agent)
    _event(log_path, "iteration", iteration=0, scorecard=initial["scorecard"])

    result = optimize(agent, cases, args.docs, llm, config, out, initial)
    final_agent = result["best_agent"]
    final_result = result["best_result"]
    write_yaml(out / "final" / "agent.yaml", final_agent)
    write_jsonl(out / "final" / "answers.jsonl", final_result["answers"])
    write_jsonl(out / "final" / "scores.jsonl", final_result["scores"])

    write_report(
        out / "final" / "report.md",
        brief=brief,
        requirements=requirements,
        final_agent=final_agent,
        cases=cases,
        final_result=final_result,
        history=result["history"],
        config=config,
        llm_usage=llm.usage,
    )
    _event(log_path, "complete", scorecard=final_result["scorecard"], usage=llm.usage)
    print(
        f"ForgeAI complete: {final_result['scorecard']['passed']}/{final_result['scorecard']['total_cases']} "
        f"cases passed ({final_result['scorecard']['pass_rate']:.0%}). Report: {out / 'final' / 'report.md'}"
    )
    return 0


def cmd_interview(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    out = ensure_dir(args.out)
    brief = read_text(args.brief)
    index = DocumentIndex(load_documents(args.docs))
    llm = LLMClient(config)
    answers = conduct_interview(brief, index.summary(), llm, interactive=args.interactive)
    requirements = build_requirements(brief, index, answers, llm, config)
    write_requirements(out, requirements)
    print(f"Requirements written to {out / 'requirements.json'}")
    return 0


def cmd_generate_agent(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    out = ensure_dir(args.out)
    requirements = read_json(args.requirements)
    index = DocumentIndex(load_documents(args.docs))
    llm = LLMClient(config)
    tools = select_tools(requirements["brief"], requirements, index, llm)
    agent = generate_agent(requirements, tools, index, llm, config)
    write_yaml(out / "agent.yaml", agent)
    print(f"Agent written to {out / 'agent.yaml'}")
    return 0


def cmd_generate_evals(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    out = ensure_dir(args.out)
    requirements = read_json(args.requirements)
    index = DocumentIndex(load_documents(args.docs))
    llm = LLMClient(config)
    cases = generate_evals(index, requirements, llm, config)
    write_jsonl(out / "evals.jsonl", cases)
    print(f"Generated {len(cases)} eval cases in {out / 'evals.jsonl'}")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    out = ensure_dir(args.out)
    agent = load_agent(args.agent)
    cases = [json.loads(line) for line in (args.evals.read_text(encoding="utf-8").splitlines() if args.evals.exists() else []) if line.strip()]
    result = run_evals(agent, cases, args.docs, LLMClient(config), config, out, 0)
    print(f"Evaluated {result['scorecard']['total_cases']} cases: {result['scorecard']['pass_rate']:.0%} passed")
    return 0


def cmd_chat(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    chat_loop(args.agent, args.docs, config)
    return 0


def cmd_dump_prompts(args: argparse.Namespace) -> int:
    out = ensure_dir(args.out or PROMPT_DIR)
    for name in FALLBACK_PROMPTS:
        write_text(out / f"{name}.md", get_prompt(name))
    print(f"Prompts written to {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forgeai", description="Build, test, and report on declarative AI agents.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run the full unattended factory")
    run_parser.add_argument("--brief", required=True)
    run_parser.add_argument("--docs", required=True)
    run_parser.add_argument("--out", required=True)
    run_parser.add_argument("--interactive", action="store_true")
    run_parser.add_argument("--non-interactive", action="store_true")
    run_parser.add_argument("--max-iterations", type=int, default=None)
    run_parser.add_argument("--pass-threshold", type=float, default=None)
    _add_model_args(run_parser)
    run_parser.set_defaults(func=cmd_run)

    interview_parser = subparsers.add_parser("interview", help="Write requirements only")
    interview_parser.add_argument("--brief", required=True)
    interview_parser.add_argument("--docs", required=True)
    interview_parser.add_argument("--out", required=True)
    interview_parser.add_argument("--interactive", action="store_true")
    _add_model_args(interview_parser)
    interview_parser.set_defaults(func=cmd_interview)

    agent_parser = subparsers.add_parser("generate-agent", help="Generate an agent definition only")
    agent_parser.add_argument("--requirements", required=True, type=Path)
    agent_parser.add_argument("--docs", required=True)
    agent_parser.add_argument("--out", required=True)
    _add_model_args(agent_parser)
    agent_parser.set_defaults(func=cmd_generate_agent)

    eval_parser = subparsers.add_parser("generate-evals", help="Generate an eval set only")
    eval_parser.add_argument("--requirements", required=True, type=Path)
    eval_parser.add_argument("--docs", required=True)
    eval_parser.add_argument("--out", required=True)
    _add_model_args(eval_parser)
    eval_parser.set_defaults(func=cmd_generate_evals)

    evaluate_parser = subparsers.add_parser("evaluate", help="Score an existing agent against JSONL evals")
    evaluate_parser.add_argument("--agent", required=True)
    evaluate_parser.add_argument("--docs", required=True)
    evaluate_parser.add_argument("--evals", required=True, type=Path)
    evaluate_parser.add_argument("--out", required=True)
    _add_model_args(evaluate_parser)
    evaluate_parser.set_defaults(func=cmd_evaluate)

    chat_parser = subparsers.add_parser("chat", help="Run any generated agent in a generic CLI chat loop")
    chat_parser.add_argument("--agent", required=True)
    chat_parser.add_argument("--docs", required=True)
    _add_model_args(chat_parser)
    chat_parser.set_defaults(func=cmd_chat)

    prompts_parser = subparsers.add_parser("dump-prompts", help="Write committed prompt files")
    prompts_parser.add_argument("--out", default=None)
    prompts_parser.set_defaults(func=cmd_dump_prompts)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
