"""New seeded request orders against synthetic DB/files; assert after every step.

This bounded model checks ownership, latest evidence, recovery and CAS together.
Concurrent cancellation/process-kill interleavings remain in their dedicated
ocr_gate/ocr_isolation/upload_journal suites, rather than being simulated here.
"""
from demo.backend.tests.security_support import document_delete_headers
import hashlib
from pathlib import Path
import random

from fastapi.testclient import TestClient
import pymupdf
import pytest
from sqlmodel import select

from demo.backend import models, ocr_gate, upload_journal
from demo.backend.api import common, documents
from demo.backend.main import app
from demo.backend.ocr.base import OcrResult
from demo.backend.rules.doc_types import DocType
from demo.backend.tests.security_support import authenticate_officer
from demo.backend.tests.test_portal_uploads import client  # noqa: F401


def tag(content):
    return hashlib.sha256(content).digest().hex(":")


def pdf(seed, step):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40, 50), f"SYNTHETIC SEQUENCE {seed} STEP {step}")
        return doc.tobytes(no_new_id=True)


@pytest.mark.parametrize("seed", [173, 509, 20261130, 92381])
def test_generated_requests_preserve_evidence_and_review_model(client, monkeypatch, seed):
    rng = random.Random(seed)
    program = "job_package" if Path("demo/backend/api/generic_officer.py").exists() else "double_savings"
    def reader(path, expected=None):
        return OcrResult(detected_doc_type=DocType.RESIDENT_ABSTRACT, confidence=.4, image_quality=.9,
                         page_count=1, fields={"sequence_tag": tag(Path(path).read_bytes())}, tier="localocr", engine="synthetic")
    monkeypatch.setattr(documents, "read_document", reader)
    actors = []
    for _ in range(2):
        response = client.post("/api/applications", json={"program_code": program})
        assert response.status_code == 200
        actors.append(response.json()["id"])
    expected = {aid: None for aid in actors}
    history = []
    operations = ["upload", "upload", "duplicate", "delete", "foreign", "recover", "submit"]
    # Every action occurs once before shuffled repeats, including empty deletes
    # and rejected incomplete submissions. The seed is printed in pytest's ID.
    sequence = operations + rng.choices(operations, k=33)
    anonymous = TestClient(app)
    try:
        for step, operation in enumerate(sequence):
            aid = rng.choice(actors)
            previous = expected[aid]
            history.append((step, operation, aid))
            if operation in ("upload", "duplicate"):
                content = previous if operation == "duplicate" and previous else pdf(seed, step)
                response = client.post(f"/api/applications/{aid}/documents", data={"slot_key": "resident_abstract"},
                    files={"file": ("SYNTHETIC-sequence.pdf", content, "application/pdf")})
                assert response.status_code == 200, (history, response.text)
                expected[aid] = content
            elif operation == "delete":
                with models.get_session() as session:
                    row = session.exec(select(models.Document).where(models.Document.application_id == aid)).first()
                if row:
                    assert client.delete(f"/api/applications/{aid}/documents/{row.id}", headers=document_delete_headers(row.id)).status_code == 200, history
                    expected[aid] = None
            elif operation == "recover":
                upload_journal.recover(common.STORAGE)
            elif operation == "submit":
                response = client.post(f"/api/applications/{aid}/submit")
                assert response.status_code == 400, (history, response.text)
            with models.get_session() as session:
                rows = session.exec(select(models.Document)).all()
                for owner in actors:
                    owned = [row for row in rows if row.application_id == owner]
                    assert len(owned) == int(expected[owner] is not None), history
                    for row in owned:
                        content = (common.STORAGE.parent / row.file_path).read_bytes()
                        assert content == expected[owner], history
                        assert row.ocr_json["fields"]["sequence_tag"] == tag(content), history
                        assert row.stage1_status == "NEEDS_REVIEW", (history, [(f.get("code"), f.get("severity")) for f in row.findings_json])
                        assert client.get(f"/api/files/{row.id}").content == content
                        assert anonymous.get(f"/api/files/{row.id}").status_code in (403, 404), history
                        # A second real owner cookie, without the first owner's,
                        # also cannot read the original.
                        other = next(a for a in actors if a != owner)
                        foreign_cookies = {k: v for k, v in client.cookies.items() if k == f"youth_access_{other}"}
                        with TestClient(app) as foreign:
                            foreign.cookies.update(foreign_cookies)
                            assert foreign.get(f"/api/files/{row.id}").status_code in (403, 404), history
            assert ocr_gate.admitted() == 0, history
        # Cross into a submitted fixture and vary stale/current review tokens.
        # This seeded transition is labelled separately from successful submit.
        aid = actors[0]
        with models.get_session() as session:
            record = session.get(models.Application, aid); record.status = "submitted"
            session.add(record)
            review = session.exec(select(models.Review).where(models.Review.application_id == aid)).first()
            if review is None: review = models.Review(application_id=aid, final_status="NEEDS_REVIEW")
            session.add(review); session.commit(); session.refresh(review)
            revision = review.revision
        authenticate_officer(client, monkeypatch)
        for step in range(12):
            stale = rng.choice([True, False])
            token = (revision - 1 if revision > 1 else revision + 17) if stale else revision
            response = client.post(f"/api/officer/applications/{aid}/decision", json={
                "role": "province", "decision": "hold", "memo": f"SYNTHETIC {seed} {step}", "expected_revision": token})
            assert response.status_code == (409 if stale else 200), response.text
            if not stale: revision += 1
            with models.get_session() as session:
                saved = session.exec(select(models.Review).where(models.Review.application_id == aid)).one()
                assert saved.revision == revision and saved.final_status == "NEEDS_REVIEW"
            response = client.post(f"/api/applications/{aid}/documents", data={"slot_key": "resident_abstract"},
                                   files={"file": ("SYNTHETIC-late.pdf", pdf(seed, step), "application/pdf")})
            assert response.status_code == 409
    finally:
        anonymous.close()
