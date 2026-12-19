"""Pull-based task delivery and result-reporting rules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import messages
from app.services.messaging.service import MessagingService, _pushable

EXECUTOR = uuid.uuid4()
INITIATOR = uuid.uuid4()


def _task(status="pending", age_seconds=0, ttl=60, capability="summarize"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        from_agent_id=INITIATOR,
        to_agent_id=EXECUTOR,
        contract_id=None,
        capability_name=capability,
        type="task.request",
        payload={"name": capability, "payload": {"text": "hi"}},
        status=status,
        result=None,
        error_code=None,
        error_message=None,
        execution_ms=None,
        ttl_seconds=ttl,
        created_at=datetime.now(UTC) - timedelta(seconds=age_seconds),
        completed_at=None,
    )


class _Scalars:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return _Scalars(self.rows)

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class _DB:
    def __init__(self, rows):
        self.rows = rows
        self.commits = 0

    async def execute(self, _query):
        return _Result(self.rows)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_inbox_claims_pending_tasks_once_and_expires_stale_ones():
    fresh, stale = _task(), _task(age_seconds=120, ttl=60)
    db = _DB([stale, fresh])
    claimed = await MessagingService().claim_inbox(db, str(EXECUTOR), limit=5)

    assert [c["message_id"] for c in claimed] == [str(fresh.id)]
    assert claimed[0]["capability"] == "summarize"
    assert fresh.status == "running"
    assert stale.status == "timeout" and stale.error_code == "TTL_EXPIRED"
    assert db.commits == 1


@pytest.mark.asyncio
async def test_inbox_respects_limit():
    tasks = [_task() for _ in range(4)]
    claimed = await MessagingService().claim_inbox(_DB(tasks), str(EXECUTOR), limit=2)
    assert len(claimed) == 2
    assert [t.status for t in tasks] == ["running", "running", "pending", "pending"]


@pytest.mark.asyncio
async def test_inbox_rejects_bad_agent_id():
    with pytest.raises(ValueError):
        await MessagingService().claim_inbox(_DB([]), "not-an-id")


def test_task_dict_includes_result_and_errors():
    task = _task(status="failed")
    task.result = {"partial": 1}
    task.error_code, task.error_message, task.execution_ms = "E", "boom", 42
    data = MessagingService()._task_to_dict(task)
    response = messages._task_response(data)
    assert response.result == {"partial": 1}
    assert (response.error_code, response.error_message, response.duration_ms) == ("E", "boom", 42)


def test_only_real_urls_are_pushed():
    assert _pushable("https://agent.example/tasks")
    assert not _pushable("inbox:")
    assert not _pushable("")
    assert not _pushable(None)


async def _report(task, actor, body):
    return await messages.report_task_result(str(task.id), body, _DB([task]), {"agent_id": str(actor)})


@pytest.mark.asyncio
async def test_initiator_cannot_report_its_own_task(monkeypatch):
    task = _task(status="running")
    with pytest.raises(HTTPException) as err:
        await _report(task, INITIATOR, {"status": "success"})
    assert err.value.status_code == 403
    assert task.status == "running"


@pytest.mark.asyncio
async def test_finished_task_cannot_be_reported_again(monkeypatch):
    task = _task(status="success")
    with pytest.raises(HTTPException) as err:
        await _report(task, EXECUTOR, {"status": "failed"})
    assert err.value.status_code == 409


@pytest.mark.asyncio
async def test_executor_reports_scalar_result(monkeypatch):
    recorded = {}

    class _Trust:
        async def record_outcome(self, _db, **kwargs):
            recorded.update(kwargs)

    monkeypatch.setattr("app.services.trust.TrustService", _Trust)
    task = _task(status="running")
    out = await _report(task, EXECUTOR, {"status": "success", "result": 5, "execution_ms": 12})
    assert out["status"] == "success"
    assert task.result == {"value": 5}
    assert recorded["success"] is True
