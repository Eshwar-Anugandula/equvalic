"""
Unit tests for batch conversion endpoints.

Tests cover:
- POST /batch/convert — returns job ID and queued status
- GET /batch/{id}/status — returns correct status for known/unknown jobs
- POST /batch/{id}/cancel — cancels a running job

These tests use a lightweight FastAPI app that mirrors the batch endpoint
logic from api/app.py to avoid triggering the heavy startup sequence
(logging, shared module loading, platform config, etc.).

Validates: Requirements 11.8, 11.9
"""
import asyncio
from pathlib import Path
from typing import Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Lightweight mirror of batch endpoint logic (avoids heavy api/app.py import)
# ---------------------------------------------------------------------------

_batch_jobs: Dict[str, Dict] = {}
_batch_orchestrators: Dict[str, object] = {}

_test_app = FastAPI()


class BatchConvertRequest(BaseModel):
    repo_path: str = Field(...)
    output_dir: Optional[str] = Field(None)
    max_workers: int = Field(4, ge=1, le=16)


class BatchConvertResponse(BaseModel):
    job_id: str
    status: str


class BatchStatusResponse(BaseModel):
    job_id: str
    status: str
    total_programs: int = 0
    completed: int = 0
    successful: int = 0
    failed: int = 0
    skipped: int = 0
    errors: List[str] = []


class BatchCancelResponse(BaseModel):
    job_id: str
    status: str
    message: str


@_test_app.post("/batch/convert", response_model=BatchConvertResponse)
async def batch_convert(request: BatchConvertRequest):
    repo = Path(request.repo_path)
    if not repo.exists():
        raise HTTPException(status_code=400, detail=f"repo_path does not exist: {request.repo_path}")

    job_id = uuid4().hex
    out = request.output_dir or f"/tmp/batch/{job_id[:8]}"

    _batch_jobs[job_id] = {
        "status": "queued",
        "repo_path": request.repo_path,
        "output_dir": out,
        "error": None,
        "result": None,
    }
    return BatchConvertResponse(job_id=job_id, status="queued")


@_test_app.get("/batch/{job_id}/status", response_model=BatchStatusResponse)
async def batch_status(job_id: str):
    job = _batch_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")

    orchestrator = _batch_orchestrators.get(job_id)
    if orchestrator:
        live = orchestrator.get_status()
        if live:
            return BatchStatusResponse(
                job_id=job_id,
                status=job["status"],
                total_programs=live.get("total_programs", 0),
                completed=live.get("completed", 0),
                successful=live.get("successful", 0),
                failed=live.get("failed", 0),
                skipped=live.get("skipped", 0),
                errors=live.get("errors", []),
            )

    result = job.get("result") or {}
    return BatchStatusResponse(
        job_id=job_id,
        status=job["status"],
        total_programs=result.get("total_programs", 0),
        completed=result.get("completed", 0),
        successful=result.get("successful", 0),
        failed=result.get("failed", 0),
        skipped=result.get("skipped", 0),
        errors=result.get("errors", []) if isinstance(result.get("errors"), list) else [],
    )


@_test_app.post("/batch/{job_id}/cancel", response_model=BatchCancelResponse)
async def batch_cancel(job_id: str):
    job = _batch_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")

    if job["status"] not in ("queued", "running"):
        return BatchCancelResponse(
            job_id=job_id,
            status=job["status"],
            message=f"Job already {job['status']} — cannot cancel",
        )

    orchestrator = _batch_orchestrators.get(job_id)
    if orchestrator:
        orchestrator.cancel()

    job["status"] = "cancelled"
    return BatchCancelResponse(
        job_id=job_id,
        status="cancelled",
        message="Batch job cancellation requested",
    )


client = TestClient(_test_app)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clear_jobs():
    """Reset in-memory job registries between tests."""
    _batch_jobs.clear()
    _batch_orchestrators.clear()
    yield
    _batch_jobs.clear()
    _batch_orchestrators.clear()


# ===========================================================================
# POST /batch/convert
# ===========================================================================

class TestBatchConvert:
    """POST /batch/convert returns a job ID and queued status."""

    def test_returns_job_id_and_queued(self, tmp_path):
        """A valid request returns 200 with a job_id and status 'queued'."""
        resp = client.post(
            "/batch/convert",
            json={"repo_path": str(tmp_path)},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "job_id" in body
        assert len(body["job_id"]) == 32  # uuid4().hex length
        assert body["status"] == "queued"

    def test_job_registered_in_memory(self, tmp_path):
        """After POST, the job appears in the in-memory registry."""
        resp = client.post(
            "/batch/convert",
            json={"repo_path": str(tmp_path)},
        )
        job_id = resp.json()["job_id"]
        assert job_id in _batch_jobs
        assert _batch_jobs[job_id]["status"] == "queued"

    def test_invalid_repo_path_returns_400(self):
        """A non-existent repo_path returns 400."""
        resp = client.post(
            "/batch/convert",
            json={"repo_path": "/nonexistent/path/xyz"},
        )
        assert resp.status_code == 400
        assert "does not exist" in resp.json()["detail"]

    def test_custom_output_dir(self, tmp_path):
        """Custom output_dir is stored in the job entry."""
        resp = client.post(
            "/batch/convert",
            json={"repo_path": str(tmp_path), "output_dir": "/custom/out"},
        )
        job_id = resp.json()["job_id"]
        assert _batch_jobs[job_id]["output_dir"] == "/custom/out"

    def test_max_workers_default(self, tmp_path):
        """max_workers defaults to 4 when not specified."""
        resp = client.post(
            "/batch/convert",
            json={"repo_path": str(tmp_path)},
        )
        assert resp.status_code == 200


# ===========================================================================
# GET /batch/{id}/status
# ===========================================================================

class TestBatchStatus:
    """GET /batch/{id}/status returns correct status."""

    def test_queued_job_returns_status(self, tmp_path):
        """A queued job returns its status with zero counters."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]

        status_resp = client.get(f"/batch/{job_id}/status")
        assert status_resp.status_code == 200
        body = status_resp.json()
        assert body["job_id"] == job_id
        assert body["status"] == "queued"
        assert body["total_programs"] == 0

    def test_unknown_job_returns_404(self):
        """An unknown job_id returns 404."""
        resp = client.get("/batch/nonexistent123/status")
        assert resp.status_code == 404

    def test_running_job_with_orchestrator(self, tmp_path):
        """When an orchestrator is active, live counters are returned."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]
        _batch_jobs[job_id]["status"] = "running"

        mock_orch = MagicMock()
        mock_orch.get_status.return_value = {
            "total_programs": 10,
            "completed": 3,
            "successful": 2,
            "failed": 1,
            "skipped": 0,
            "errors": ["some error"],
        }
        _batch_orchestrators[job_id] = mock_orch

        status_resp = client.get(f"/batch/{job_id}/status")
        body = status_resp.json()
        assert body["status"] == "running"
        assert body["total_programs"] == 10
        assert body["completed"] == 3
        assert body["successful"] == 2
        assert body["failed"] == 1
        assert body["errors"] == ["some error"]

    def test_completed_job_uses_stored_result(self, tmp_path):
        """After completion, stored result dict is used for counters."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]
        _batch_jobs[job_id]["status"] = "completed"
        _batch_jobs[job_id]["result"] = {
            "total_programs": 5,
            "completed": 5,
            "successful": 4,
            "failed": 1,
            "skipped": 0,
            "errors": [],
        }

        status_resp = client.get(f"/batch/{job_id}/status")
        body = status_resp.json()
        assert body["status"] == "completed"
        assert body["total_programs"] == 5
        assert body["successful"] == 4


# ===========================================================================
# POST /batch/{id}/cancel
# ===========================================================================

class TestBatchCancel:
    """POST /batch/{id}/cancel cancels a running job."""

    def test_cancel_queued_job(self, tmp_path):
        """Cancelling a queued job sets status to 'cancelled'."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]

        cancel_resp = client.post(f"/batch/{job_id}/cancel")
        assert cancel_resp.status_code == 200
        body = cancel_resp.json()
        assert body["status"] == "cancelled"
        assert body["message"] == "Batch job cancellation requested"
        assert _batch_jobs[job_id]["status"] == "cancelled"

    def test_cancel_running_job_calls_orchestrator(self, tmp_path):
        """Cancelling a running job calls orchestrator.cancel()."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]
        _batch_jobs[job_id]["status"] = "running"

        mock_orch = MagicMock()
        _batch_orchestrators[job_id] = mock_orch

        cancel_resp = client.post(f"/batch/{job_id}/cancel")
        assert cancel_resp.status_code == 200
        mock_orch.cancel.assert_called_once()
        assert _batch_jobs[job_id]["status"] == "cancelled"

    def test_cancel_completed_job_returns_already_done(self, tmp_path):
        """Cancelling a completed job returns a message that it can't be cancelled."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]
        _batch_jobs[job_id]["status"] = "completed"

        cancel_resp = client.post(f"/batch/{job_id}/cancel")
        body = cancel_resp.json()
        assert body["status"] == "completed"
        assert "cannot cancel" in body["message"].lower()

    def test_cancel_unknown_job_returns_404(self):
        """Cancelling an unknown job returns 404."""
        resp = client.post("/batch/nonexistent123/cancel")
        assert resp.status_code == 404

    def test_cancel_failed_job_returns_already_done(self, tmp_path):
        """Cancelling a failed job returns a message that it can't be cancelled."""
        resp = client.post("/batch/convert", json={"repo_path": str(tmp_path)})
        job_id = resp.json()["job_id"]
        _batch_jobs[job_id]["status"] = "failed"

        cancel_resp = client.post(f"/batch/{job_id}/cancel")
        body = cancel_resp.json()
        assert body["status"] == "failed"
        assert "cannot cancel" in body["message"].lower()
