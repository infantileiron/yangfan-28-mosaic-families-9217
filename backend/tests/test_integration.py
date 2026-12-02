"""撤回失效、自动重算与交接闸门的 SQLite 集成测试。"""
import pytest
from fastapi import HTTPException

from src.business.calibration import CHANNELS
from src.business.demo import demo_calibration, demo_rows
from src.constants.workflow import CalibrationStatus, Decision, Stage
from src.models.calibration import CalibrationRecord
from src.models.instrument import CalibrationSwatch, Instrument
from src.models.run import Run
from src.schemas.requests import (
    CalibrationRequest,
    CalibrationReading,
    ReviewRequest,
    RunRequest,
    WithdrawRequest,
)
from src.services import calibrations, executor, reviews, runs
from src.services.datasets import save_in


def _seed_reference_data(db_session):
    with db_session.begin() as db:
        db.add(Instrument(code="YP-REF-01", name="基准仪", is_reference=True))
        db.add(Instrument(code="YP-A-02", name="换班仪A", is_reference=False))
        for swatch in ("CAL-01", "CAL-02", "CAL-03", "CAL-04"):
            db.add(CalibrationSwatch(code=swatch, name=f"校准片 {swatch}"))
        for entry in demo_calibration():
            db.add(CalibrationRecord(
                instrument_code=entry["instrument_code"],
                swatch_code=entry["swatch_code"],
                values=entry["values"],
                author="seed",
            ))
        dataset, _ = save_in(db, "demo.csv", demo_rows(), "seed", audit=False)
        return dataset.id


def _drain_queue():
    """领取并执行所有已排队任务，使 worker 队列回到空状态。"""
    while True:
        job = executor.claim()
        if job is None:
            return
        executor.execute(job)


def _run_to_success(db_session, dataset_id):
    response = runs.submit(
        RunRequest(dataset_id=dataset_id, label="分族单", parameter=2), "analyst@demo.local"
    )
    # 只领取目标单：claim 会把任务置为 running，重复领取在单连接 SQLite 上会干扰状态。
    job = executor.claim()
    assert job is not None and job[0] == response["id"]
    executor.execute(job)
    with db_session() as db:
        run = db.get(Run, response["id"])
        assert run.status == Stage.SUCCEEDED.value
    return response["id"]


def test_submit_records_calibration_scope_and_reference(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    response = runs.submit(
        RunRequest(dataset_id=dataset_id, label="单", parameter=2), "analyst@demo.local"
    )
    with db_session() as db:
        run = db.get(Run, response["id"])
        assert run.reference_instrument == "YP-REF-01"
        # 三台仪器 × 四块校准片 = 12 条有效记录全部进入依赖快照。
        assert len(run.calibration_scope) == 12


def test_withdraw_invalidates_dependent_run_and_queues_recompute(db_env):
    db_session, fake_redis = db_env
    dataset_id = _seed_reference_data(db_session)
    run_id = _run_to_success(db_session, dataset_id)

    with db_session() as db:
        target = db.query(CalibrationRecord).first()
        target_id = target.id

    outcome = calibrations.withdraw(
        target_id, WithdrawRequest(reason="换班复核发现读数异常"), "reviewer@demo.local"
    )
    assert run_id in outcome["affected_run_ids"]
    assert len(outcome["recompute_run_ids"]) == 1
    assert fake_redis.queue  # 重算单已发唤醒信号
    recompute_id = outcome["recompute_run_ids"][0]

    with db_session() as db:
        original = db.get(Run, run_id)
        assert original.stale is True
        assert original.superseded_by == recompute_id
        replacement = db.get(Run, recompute_id)
        assert replacement.recomputes == run_id
        assert replacement.status == Stage.QUEUED.value
        # 撤回后新依赖快照不再包含被撤回记录。
        assert target_id not in replacement.calibration_scope


def test_stale_run_is_skipped_by_worker_and_gates_handoff(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    run_id = _run_to_success(db_session, dataset_id)

    with db_session() as db:
        target_id = db.query(CalibrationRecord).first().id
    calibrations.withdraw(target_id, WithdrawRequest(reason="偏差复核"), "reviewer@demo.local")

    # worker 只能领到重算单，绝不能领到已失效的原单。
    job = executor.claim()
    assert job is not None and job[0] != run_id
    executor.execute(job)

    # 交接路径对失效单一律拒发。
    with pytest.raises(HTTPException) as info:
        reviews.sign(run_id, ReviewRequest(
            decision=Decision.APPROVE, samples=["YP-M10"], note="尝试签发旧结果"
        ), "reviewer@demo.local")
    assert info.value.status_code == 409


def test_recompute_success_restores_handoff(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    run_id = _run_to_success(db_session, dataset_id)

    with db_session() as db:
        target_id = db.query(CalibrationRecord).first().id
    outcome = calibrations.withdraw(target_id, WithdrawRequest(reason="偏差复核"), "reviewer@demo.local")
    recompute_id = outcome["recompute_run_ids"][0]

    job = executor.claim()
    assert job[0] == recompute_id
    executor.execute(job)

    with db_session() as db:
        replacement = db.get(Run, recompute_id)
        assert replacement.status == Stage.SUCCEEDED.value
        assert replacement.stale is False
    # 重算成功后新单可以正常签发交接。
    review = reviews.sign(recompute_id, ReviewRequest(
        decision=Decision.APPROVE, samples=["YP-M10", "YP-M12"], note="重算结果复核通过"
    ), "reviewer@demo.local")
    assert review["decision"] == Decision.APPROVE.value


def test_withdraw_then_approve_concurrent_never_releases_stale_result(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    run_id = _run_to_success(db_session, dataset_id)

    with db_session() as db:
        target_id = db.query(CalibrationRecord).first().id
    calibrations.withdraw(target_id, WithdrawRequest(reason="先撤回"), "reviewer@demo.local")

    # 撤回已提交后，任何针对旧单的签发都必须失败，不允许放行旧结果。
    with pytest.raises(HTTPException) as info:
        reviews.sign(run_id, ReviewRequest(
            decision=Decision.APPROVE, samples=["YP-M10"], note="撤回后又来签发"
        ), "reviewer@demo.local")
    assert info.value.status_code == 409


def test_only_affected_batches_paused_unaffected_run_keeps_working(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    affected_id = _run_to_success(db_session, dataset_id)

    # 第二张单在撤回之后提交，依赖快照不含被撤回记录，不受影响。
    with db_session() as db:
        target_id = db.query(CalibrationRecord).first().id
    calibrations.withdraw(target_id, WithdrawRequest(reason="撤回一条"), "reviewer@demo.local")
    _drain_queue()  # 排空撤回触发的重算单，避免占用 worker 领取顺序。
    fresh_id = _run_to_success(db_session, dataset_id)

    with db_session() as db:
        assert db.get(Run, affected_id).stale is True
        fresh = db.get(Run, fresh_id)
        assert fresh.stale is False
        assert target_id not in fresh.calibration_scope
    # 未受影响的批次仍可正常签发。
    review = reviews.sign(fresh_id, ReviewRequest(
        decision=Decision.APPROVE, samples=["YP-M10"], note="未受影响批次正常交接"
    ), "reviewer@demo.local")
    assert review["run_id"] == fresh_id


def test_duplicate_active_calibration_rejected(db_env):
    db_session, _ = db_env
    _seed_reference_data(db_session)
    body = CalibrationRequest(
        instrument_code="YP-A-02",
        readings=[CalibrationReading(swatch_code="CAL-01", **{c: 0.5 for c in CHANNELS})],
    )
    with pytest.raises(HTTPException) as info:
        calibrations.submit_calibration(body, "analyst@demo.local")
    assert info.value.status_code == 409


def test_withdraw_twice_rejected(db_env):
    db_session, _ = db_env
    _seed_reference_data(db_session)
    with db_session() as db:
        target_id = db.query(CalibrationRecord).first().id
    calibrations.withdraw(target_id, WithdrawRequest(reason="第一次撤回"), "reviewer@demo.local")
    with pytest.raises(HTTPException) as info:
        calibrations.withdraw(target_id, WithdrawRequest(reason="重复撤回"), "reviewer@demo.local")
    assert info.value.status_code == 409
    with db_session() as db:
        assert db.get(CalibrationRecord, target_id).status == CalibrationStatus.WITHDRAWN.value


def test_held_samples_are_excluded_from_families(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    # 把部分样片改成无校准关系的孤立仪器（JSON 列需整体重新赋值才会落库）。
    with db_session.begin() as db:
        from src.models.dataset import Dataset
        dataset = db.get(Dataset, dataset_id)
        updated = [dict(row) for row in dataset.rows]
        for row in updated[:5]:
            row["instrument_code"] = "YP-ORPHAN-9"
        dataset.rows = updated
    run_id = _run_to_success(db_session, dataset_id)
    with db_session() as db:
        result = db.get(Run, run_id).result
        assert len(result["held_rows"]) == 5
        assert all(r["decision"] == "留待校准" for r in result["held_rows"])
        assert len(result["rows"]) == 67


def test_withdraw_during_execution_discards_stale_result(db_env):
    db_session, _ = db_env
    dataset_id = _seed_reference_data(db_session)
    response = runs.submit(
        RunRequest(dataset_id=dataset_id, label="运行中单", parameter=2), "analyst@demo.local"
    )
    run_id = response["id"]
    job = executor.claim()  # 任务进入 running
    assert job[0] == run_id

    # 计算尚未发布期间撤回依赖的校准记录，原单被标记失效并生成重算单。
    with db_session() as db:
        target_id = db.query(CalibrationRecord).first().id
    outcome = calibrations.withdraw(
        target_id, WithdrawRequest(reason="运行中撤回"), "reviewer@demo.local"
    )
    recompute_id = outcome["recompute_run_ids"][0]

    # worker 完成计算后发现已 stale，丢弃旧结果，不发布成功状态。
    executor.execute(job)
    with db_session() as db:
        original = db.get(Run, run_id)
        assert original.stale is True
        assert original.result is None
        assert original.status == Stage.FAILED.value  # 废弃旧结果，不写成 succeeded
        assert "撤回" in (original.error or "")
        assert original.superseded_by == recompute_id
    # 重算单独立执行并成功，交接由重算单接管。
    recompute_job = executor.claim()
    assert recompute_job[0] == recompute_id
    executor.execute(recompute_job)
    with db_session() as db:
        assert db.get(Run, recompute_id).status == Stage.SUCCEEDED.value
