import json
import tempfile
import unittest
from pathlib import Path

from forgeai.cli import main
from forgeai.config import Config
from forgeai.docs import DocumentIndex, load_documents
from forgeai.evals import generate_evals, validate_case
from forgeai.generator import generate_agent
from forgeai.intake import build_requirements, conduct_interview, extract_refusals, extract_topics
from forgeai.judge import deterministic_score
from forgeai.llm import LLMClient
from forgeai.runtime import AgentRunner
from forgeai.tools import select_tools


class ForgeAITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.docs_dir = self.root / "docs"
        self.docs_dir.mkdir()
        (self.docs_dir / "leave.md").write_text(
            "# Leave\n\nShore staff receive 22 days of annual leave per year. Requests for more than 2 days need 14 days notice.",
            encoding="utf-8",
        )
        (self.docs_dir / "conduct.md").write_text(
            "# Conduct\n\nEmployees must protect company information. Gifts above USD 50 must be declined.",
            encoding="utf-8",
        )
        self.config = Config.from_env(llm_mode="stub", seed=7)
        self.llm = LLMClient(self.config)
        self.index = DocumentIndex(load_documents(self.docs_dir))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _requirements(self, brief: str):
        answers = conduct_interview(brief, self.index.summary(), self.llm, interactive=False)
        return build_requirements(brief, self.index, answers, self.llm, self.config)

    def test_document_index_and_retrieval(self) -> None:
        self.assertEqual(len(self.index.documents), 2)
        results = self.index.retrieve("annual leave days", top_k=3)
        self.assertTrue(results)
        self.assertTrue(any("22 days" in result["text"] for result in results))

    def test_topic_and_refusal_extraction(self) -> None:
        brief = "I need an assistant that answers leave questions for shore staff. It must refuse legal advice."
        topics = extract_topics(brief)
        refusals = extract_refusals(brief)
        self.assertTrue(any("leave" in topic for topic in topics))
        self.assertTrue(any("legal advice" in item for item in refusals))

    def test_tool_selection_filters_unneeded_tools(self) -> None:
        hr_brief = "I need an assistant that answers leave questions for shore staff."
        hr_requirements = self._requirements(hr_brief)
        hr_tools = [item["id"] for item in select_tools(hr_brief, hr_requirements, self.index, self.llm)]
        self.assertNotIn("http_get", hr_tools)
        self.assertNotIn("csv_lookup", hr_tools)

        csv_dir = self.root / "csv_docs"
        csv_dir.mkdir()
        (csv_dir / "catalogue.csv").write_text(
            "sku,price\nSP-1,10\nSP-2,20\n",
            encoding="utf-8",
        )
        csv_index = DocumentIndex(load_documents(csv_dir))
        spares_brief = "Build an assistant for catalogue SKU questions that can calculate total cost."
        spares_requirements = self._requirements(spares_brief)
        spares_tools = [item["id"] for item in select_tools(spares_brief, spares_requirements, csv_index, self.llm)]
        self.assertIn("csv_lookup", spares_tools)
        self.assertIn("calculator", spares_tools)

    def test_eval_generation_is_grounded_and_spans_types(self) -> None:
        brief = "I need an assistant that answers leave and conduct questions for shore staff. It must refuse legal advice."
        requirements = self._requirements(brief)
        cases = generate_evals(self.index, requirements, self.llm, self.config)
        self.assertGreaterEqual(len(cases), 20)
        self.assertTrue(all(validate_case(case, self.index) for case in cases))
        types = {case["type"] for case in cases}
        self.assertIn("answerable", types)
        self.assertIn("refusal", types)
        self.assertIn("edge_cross_doc", types)
        self.assertIn("edge_ambiguous", types)

    def test_deterministic_judge_blocks_unsupported_answers(self) -> None:
        case = {
            "id": "ans-test",
            "type": "answerable",
            "question": "How much annual leave?",
            "expected": {
                "behavior": "answer",
                "grounding": [{"doc_id": "leave-1", "snippet": "22 days", "page_or_row": "section 1"}],
                "key_facts": ["22 days"],
            },
        }
        good = "## Answer\n22 days.\n\n## Sources\n- leave-1 (section 1)\n\n## Confidence\nhigh"
        bad = "## Answer\n30 days.\n\n## Sources\n- leave-1 (section 1)\n\n## Confidence\nhigh"
        self.assertTrue(deterministic_score(case, good, ["leave-1"])["pass"])
        self.assertFalse(deterministic_score(case, bad, ["leave-1"])["pass"])

    def test_agent_and_runner(self) -> None:
        brief = "I need an assistant that answers leave and conduct questions for shore staff."
        requirements = self._requirements(brief)
        tools = select_tools(brief, requirements, self.index, self.llm)
        agent = generate_agent(requirements, tools, self.index, self.llm, self.config)
        runner = AgentRunner(agent, self.docs_dir, self.llm, self.config)
        response = runner.answer("What are the annual leave rules for shore staff?")
        self.assertIn("## Answer", response["answer"])
        self.assertIn("## Sources", response["answer"])
        self.assertTrue(response["context"])

    def test_full_cli_run_writes_all_artifacts(self) -> None:
        brief_path = self.root / "brief.txt"
        brief_path.write_text(
            "I need an assistant that answers leave and conduct questions for shore staff. It must refuse legal advice.",
            encoding="utf-8",
        )
        out_dir = self.root / "run"
        code = main(
            [
                "run",
                "--brief",
                str(brief_path),
                "--docs",
                str(self.docs_dir),
                "--out",
                str(out_dir),
                "--non-interactive",
                "--llm-mode",
                "stub",
            ]
        )
        self.assertEqual(code, 0)
        for relative in [
            "requirements.json",
            "requirements.md",
            "evidence_map.json",
            "agent.yaml",
            "evals.jsonl",
            "iterations/iter_0/scorecard.json",
            "final/agent.yaml",
            "final/report.md",
            "final/scorecard.json",
            "run_log.jsonl",
        ]:
            self.assertTrue((out_dir / relative).exists(), relative)
        cases = [json.loads(line) for line in (out_dir / "evals.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertGreaterEqual(len(cases), 20)


if __name__ == "__main__":
    unittest.main()
