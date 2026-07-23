from __future__ import annotations

from academy_core.storage.runtime import RuntimeStore


def test_restart_reconciliation_marks_active_jobs_interrupted(tmp_path):
    ledger = tmp_path / "m0-runtime.json"
    store = RuntimeStore(ledger)
    job = store.create_job(job_type="m0_probe", request_hash="a" * 64, idempotency_key=None)
    store.update_job(job["id"], status="running")

    restarted = RuntimeStore(ledger)
    assert restarted.reconcile_jobs() == [job["id"]]
    reconciled = restarted.get_job(job["id"])
    assert reconciled is not None
    assert reconciled["status"] == "interrupted"
    assert reconciled["retry_available"] is True
    assert reconciled["events"][-1]["event"] == "interrupted"
