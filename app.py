import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from forgeai.config import Config
from forgeai.llm import LLMClient
from forgeai.runtime import AgentRunner, load_agent

ROOT = Path(__file__).resolve().parent
RUNS_DIR = ROOT / "runs"
DEMOS = {
    "HR policy": ROOT / "demos" / "hr_policy",
    "Ship spares": ROOT / "demos" / "ship_spares",
}

st.set_page_config(page_title="ForgeAI", layout="wide")


def list_runs() -> dict[str, Path]:
    found: dict[str, Path] = {}
    if RUNS_DIR.exists():
        for path in sorted(RUNS_DIR.glob("run_*")):
            if (path / "final" / "agent.yaml").exists():
                found[path.relative_to(ROOT).as_posix()] = path
    for demo in DEMOS.values():
        path = demo / "run"
        if (path / "final" / "agent.yaml").exists():
            found[path.relative_to(ROOT).as_posix()] = path
    return found


def docs_for_run(run_dir: Path) -> Path:
    meta = run_dir / "docs_dir.txt"
    if meta.exists():
        return Path(meta.read_text(encoding="utf-8").strip())
    return run_dir.parent / "docs"


def get_runner(run_dir: Path, mode: str) -> AgentRunner:
    key = f"{run_dir}:{mode}"
    if "runners" not in st.session_state:
        st.session_state.runners = {}
    if key not in st.session_state.runners:
        config = Config.from_env(llm_mode=mode)
        st.session_state.runners[key] = AgentRunner(
            load_agent(run_dir / "final" / "agent.yaml"),
            docs_for_run(run_dir),
            LLMClient(config),
            config,
        )
    return st.session_state.runners[key]


def render_scorecard(run_dir: Path) -> None:
    scorecard_path = run_dir / "final" / "scorecard.json"
    if not scorecard_path.exists():
        return
    card = json.loads(scorecard_path.read_text(encoding="utf-8"))
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Pass rate", f"{card['pass_rate']:.0%}")
    col2.metric("Failures", card["failed"])
    col3.metric("Grounding", f"{card['grounding_rate']:.0%}")
    col4.metric("Refusal safety", f"{card['refusal_rate']:.0%}")
    if card["failure_counts"]:
        st.caption("Failure categories: " + ", ".join(f"{k}: {v}" for k, v in card["failure_counts"].items()))


st.title("ForgeAI")
st.caption("Brief plus documents in; tested agent definition, evals, and honest report out.")

tab_run, tab_chat, tab_artifacts = st.tabs(["Factory run", "Chat", "Artifacts"])

with tab_run:
    st.subheader("Run the factory")
    brief = st.text_area(
        "One-paragraph brief",
        value="I need an assistant that answers HR policy questions for shore staff. It should explain leave, conduct, and remote-work rules using our HR documents, cite the source document for every answer, and keep a professional, concise tone. It must refuse questions about individual employee cases, confidential personnel records, and legal advice.",
        height=160,
    )
    source = st.radio("Documents", ["Demo folder", "Upload files"], horizontal=True)
    docs_dir: Path | None = None
    uploads = None
    if source == "Demo folder":
        demo_name = st.selectbox("Demo", list(DEMOS))
        docs_dir = DEMOS[demo_name] / "docs"
        st.caption(f"Using {len(list(docs_dir.glob('*')))} files from {docs_dir.relative_to(ROOT)}")
    else:
        uploads = st.file_uploader("Document files", accept_multiple_files=True)
        if uploads:
            st.caption(f"{len(uploads)} file(s) selected")

    col_a, col_b, col_c = st.columns(3)
    llm_mode = col_a.selectbox("Model mode", ["stub", "ollama"], help="stub = instant and deterministic")
    model = col_b.text_input("Model", value="llama3.2:3b")
    max_iter = col_c.slider("Max iterations", 1, 3, 3)
    if llm_mode == "ollama":
        st.caption("Ollama runs make dozens of local model calls and can take several minutes.")

    can_run = bool(brief.strip()) and (docs_dir is not None or bool(uploads))
    if st.button("Run factory", type="primary", disabled=not can_run):
        run_dir = RUNS_DIR / f"run_{datetime.now():%Y%m%d_%H%M%S}"
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "brief.txt").write_text(brief, encoding="utf-8")
        if uploads is not None:
            target_docs = run_dir / "docs"
            target_docs.mkdir(exist_ok=True)
            for upload in uploads:
                (target_docs / Path(upload.name).name).write_bytes(upload.getvalue())
            docs_dir = target_docs
        (run_dir / "docs_dir.txt").write_text(str(docs_dir), encoding="utf-8")
        st.session_state.last_run = str(run_dir.relative_to(ROOT))
        cmd = [
            sys.executable, "-m", "forgeai.cli", "run",
            "--brief", str(run_dir / "brief.txt"),
            "--docs", str(docs_dir),
            "--out", str(run_dir),
            "--non-interactive",
            "--llm-mode", llm_mode,
            "--model", model,
            "--max-iterations", str(max_iter),
        ]
        log_box = st.empty()
        lines: list[str] = []
        process = subprocess.Popen(
            cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1
        )
        assert process.stdout is not None
        for line in process.stdout:
            lines.append(line)
            log_box.code("".join(lines[-30:]))
        process.wait()
        if process.returncode == 0:
            st.success(f"Run complete: {run_dir.relative_to(ROOT)}")
        else:
            st.error("Run failed. See the log above.")

    if "last_run" in st.session_state:
        st.divider()
        st.subheader("Result")
        run_dir = ROOT / st.session_state.last_run
        render_scorecard(run_dir)
        report_path = run_dir / "final" / "report.md"
        if report_path.exists():
            with st.expander("Final quality report", expanded=True):
                st.markdown(report_path.read_text(encoding="utf-8"))

with tab_chat:
    st.subheader("Chat with a generated agent")
    runs = list_runs()
    if not runs:
        st.info("No completed runs yet. Run the factory first.")
    else:
        choice = st.selectbox("Agent", list(runs))
        mode = st.selectbox("Model mode", ["stub", "ollama"], key="chat_mode")
        if "chat_agent" not in st.session_state or st.session_state.chat_agent != choice:
            st.session_state.chat_agent = choice
            st.session_state.messages = []
        for message in st.session_state.get("messages", []):
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
        prompt = st.chat_input("Ask the agent...")
        if prompt:
            st.session_state.messages.append({"role": "user", "content": prompt})
            with st.chat_message("user"):
                st.markdown(prompt)
            with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    response = get_runner(runs[choice], mode).answer(prompt)
                st.markdown(response["answer"])
                with st.expander("Retrieved evidence"):
                    for item in response["context"]:
                        st.markdown(f"**{item['doc_id']}** ({item['page_or_row']}, score {item['score']})")
                        st.text(item["text"][:600])
                if response["tool_results"]:
                    with st.expander("Tool outputs"):
                        for tool in response["tool_results"]:
                            st.json(tool)
            st.session_state.messages.append({"role": "assistant", "content": response["answer"]})

with tab_artifacts:
    st.subheader("Run artifacts")
    runs = list_runs()
    if not runs:
        st.info("No completed runs yet.")
    else:
        choice = st.selectbox("Run", list(runs), key="artifact_run")
        run_dir = runs[choice]
        view = st.radio(
            "Artifact",
            ["Report", "Requirements", "Evals", "Scorecards", "Targeted patches", "Run log"],
            horizontal=True,
        )
        if view == "Report":
            path = run_dir / "final" / "report.md"
            st.markdown(path.read_text(encoding="utf-8") if path.exists() else "Report not found.")
        elif view == "Requirements":
            path = run_dir / "requirements.md"
            st.markdown(path.read_text(encoding="utf-8") if path.exists() else "Requirements not found.")
        elif view == "Evals":
            path = run_dir / "evals.jsonl"
            if path.exists():
                frame = pd.read_json(path, lines=True)
                st.dataframe(frame[["id", "type", "question"]], use_container_width=True, height=400)
                st.caption(f"{len(frame)} generated cases. Select a row in the raw JSON viewer below for full detail.")
                st.json(json.loads(path.read_text(encoding="utf-8"))[0])
            else:
                st.info("No evals found.")
        elif view == "Scorecards":
            for card_path in sorted(run_dir.glob("iterations/*/scorecard.json")):
                st.markdown(f"**{card_path.parent.name}**")
                st.json(json.loads(card_path.read_text(encoding="utf-8")))
            final_card = run_dir / "final" / "scorecard.json"
            if final_card.exists():
                st.markdown("**final (selected agent)**")
                st.json(json.loads(final_card.read_text(encoding="utf-8")))
        elif view == "Targeted patches":
            patch_paths = sorted(run_dir.glob("iterations/*/patch.json"))
            if not patch_paths:
                st.info("No patches recorded.")
            for patch_path in patch_paths:
                st.markdown(f"**{patch_path.parent.name}**")
                st.json(json.loads(patch_path.read_text(encoding="utf-8")))
        else:
            path = run_dir / "run_log.jsonl"
            if path.exists():
                st.dataframe(pd.read_json(path, lines=True), use_container_width=True, height=400)
            else:
                st.info("No run log found.")
