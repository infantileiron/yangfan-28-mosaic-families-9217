import logging

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import select

from src.business.profile import PROFILE
from src.config.settings import Session, redis
from src.models.run import Run
from src.schemas.resources import run_view
from src.services import datasets
from src.services.audit import record
from src.services.calibrations import active_reading_payload, reference_code

WAKE_KEY = "workbench:wake"
logger = logging.getLogger(__name__)


def require(db, run_id):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "计算单不存在。")
    return run


def require_fresh(db, run_id):
    """交接路径专用：失效（stale）的分族单不允许继续交接。"""
    run = require(db, run_id)
    if run.stale:
        raise HTTPException(409, "依赖的校准记录已撤回，旧分族结果已失效，重算成功前不得交接。")
    return run


def list_runs():
    with Session() as db:
        return [run_view(run) for run in db.scalars(select(Run).order_by(Run.created_at.desc(), Run.id.desc()))]


def submit(body, actor):
    control = PROFILE["parameter"]
    if not control["min"] <= body.parameter <= control["max"]:
        raise HTTPException(422, f"「{control['label']}」超出允许范围。")
    with Session.begin() as db:
        datasets.require(db, body.dataset_id)
        reference = reference_code(db, body.reference_instrument)
        readings = active_reading_payload(db)
        scope = [item["id"] for item in readings]
        run = Run(
            dataset_id=body.dataset_id,
            label=body.label,
            parameter=body.parameter,
            actor=actor,
            reference_instrument=reference,
            calibration_scope=scope,
        )
        db.add(run)
        db.flush()
        record(db, actor, "run_queued", run.id)
        response = run_view(run)
    try:
        with redis.pipeline() as commands:
            commands.lpush(WAKE_KEY, run.id)
            commands.ltrim(WAKE_KEY, 0, 99)
            commands.execute()
    except RedisError:
        logger.warning("Redis wake signal failed for %s. Worker will poll the database.", run.id)
    return response


def recompute(run_id, actor):
    """对已失效分族单显式重算：沿用同数据、同参数与当前有效校准读数。"""
    with Session.begin() as db:
        original = require(db, run_id)
        if not original.stale:
            raise HTTPException(409, "该分族单未失效，无需重算。")
        if original.superseded_by is not None:
            raise HTTPException(409, "该分族单已有重算单，等待重算完成即可。")
        datasets.require(db, original.dataset_id)
        reference = reference_code(db, original.reference_instrument)
        scope = [item["id"] for item in active_reading_payload(db)]
        replacement = Run(
            dataset_id=original.dataset_id,
            label=f"{original.label}（手动重算）",
            parameter=original.parameter,
            actor=actor,
            reference_instrument=reference,
            calibration_scope=scope,
            recomputes=original.id,
        )
        db.add(replacement)
        db.flush()
        original.superseded_by = replacement.id
        record(db, actor, "run_recomputed", replacement.id)
        response = run_view(replacement)
    try:
        with redis.pipeline() as commands:
            commands.lpush(WAKE_KEY, replacement.id)
            commands.ltrim(WAKE_KEY, 0, 99)
            commands.execute()
    except RedisError:
        logger.warning("Redis wake signal failed for %s. Worker will poll the database.", replacement.id)
    return response
