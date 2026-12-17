"""A partial/crashed real-OCR run must never certify the smoke gate."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def complete_rows():
    rows = [{"models": {"det": "pinned"}, "models_pinned": {"det": "pinned"}}]
    for name, status, code in [
        ("초본-글자층.pdf", "PASS", None),
        ("초본-스캔.png", "NEEDS_REVIEW", "RESIDENT_ABSTRACT_MANUAL_REVIEW"),
        ("초본-글자층-타인신원.pdf", "FAIL", "IDENTITY_MISMATCH"),
        ("초본-전체3쪽.pdf", "PASS", None),
        ("초본-중간쪽누락.pdf", "FAIL", "PAGES_INCOMPLETE"),
    ]:
        pages = {"초본-전체3쪽.pdf": 3, "초본-중간쪽누락.pdf": 2}.get(name, 1)
        rows.append({"doc": name, "expect": status, "verdict": {
            "status": status, "findings": [[code, "synthetic"]] if code else []},
            "read": {"engine": "own", "tier": "localocr", "pages": pages,
                     "fallback": "PDF_RENDER_MATCH_V1" if name.endswith(".pdf") else ""},
            "calls": [{}] * pages})
    return rows


class OnnxSmokeContract(unittest.TestCase):
    def check_rows(self, rows):
        # Execute the validator actually shipped in the shell entry point.
        source = (ROOT / "scripts/onnx_smoke.sh").read_text().split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
        with tempfile.TemporaryDirectory() as temp:
            for app in ("savings-officer", "youth"):
                (Path(temp) / f"smoke-{app}.jsonl").write_text(
                    "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
            return subprocess.run([sys.executable, "-c", source, temp], capture_output=True, text=True)

    def test_complete_run_passes(self):
        result = self.check_rows(complete_rows())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_text_alone_cannot_certify_a_match(self):
        rows = complete_rows()
        rows[1]["calls"] = []
        self.assertNotEqual(self.check_rows(rows).returncode, 0)
        rows = complete_rows()
        rows[1]["read"]["fallback"] = "PDF_TEXT_UNVERIFIED"
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_all_three_pages_must_be_rendered(self):
        rows = complete_rows()
        rows[4]["calls"].pop()
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_incomplete_document_needs_the_right_failure_reason(self):
        rows = complete_rows()
        rows[5]["verdict"]["findings"] = [["UNRELATED", "synthetic"]]
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_missing_real_scan_cannot_pass(self):
        rows = complete_rows()
        del rows[2]
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_duplicate_document_cannot_hide_in_dict(self):
        rows = complete_rows()
        rows.append(copy.deepcopy(rows[1]))
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_result_cannot_change_its_own_expected_status(self):
        rows = complete_rows()
        rows[1]["expect"] = rows[1]["verdict"]["status"] = "FAIL"
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_wrong_person_fail_requires_identity_evidence(self):
        rows = complete_rows()
        rows[3]["verdict"]["findings"] = [["UNRELATED", "synthetic"]]
        self.assertNotEqual(self.check_rows(rows).returncode, 0)

    def test_failed_corpus_process_propagates_exit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runner = root / "handoff/verification/run_corpus.sh"
            runner.parent.mkdir(parents=True)
            runner.write_bytes((ROOT / "handoff/verification/run_corpus.sh").read_bytes())
            for app in ("savings-officer", "youth"):
                python = root / "apps" / app / ".venv/bin/python"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\nexit 23\n")
                python.chmod(0o755)
            result = subprocess.run(["zsh", str(runner), "crash", temp], cwd=temp,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 23, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
