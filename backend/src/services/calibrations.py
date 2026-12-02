"""仪器、校准片与校准读数的登记、对齐查询与撤回重算。

撤回语义：校准记录撤回后立即失效，所有引用它的分族单（Run）立刻标记
stale；已完成的分族单按同参数自动提交一张重算单，交接接口在重算成功
前对旧结果一律不放行。撤回与签发在同一事务/行锁下互斥，保证撤回生效
后不存在对旧结果的放行。
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.business.calibration import CHANNELS
from src.config.settings import Session, redis
from src.constants.workflow import CalibrationStatus
from src.models.calibration import CalibrationRecord
from src.models.base import utcnow
from src.models.instrument import CalibrationSwatch, Instrument
from src.models.run import Run
from src.schemas.resources import calibration_view, instrument_view, swatch_view
from src.services.audit import record

WAKE_KEY = "workbench:wake"


def require_instrument(db, code):
    instrument = db.get(Instrument, code)
    if instrument is None:
        raise HTTPException(404, f"试铺仪 {code} 不存在，请先登记。")
    return instrument


def require_swatch(db, code):
    swatch = db.get(CalibrationSwatch, code)
    if swatch is None:
        raise HTTPException(404, f"校准片 {code} 不存在，请先登记。")
    return swatch


def list_instruments():
    with Session() as db:
        return [instrument_view(item) for item in db.scalars(select(Instrument).order_by(Instrument.code))]


def list_swatches():
    with Session() as db:
        return [swatch_view(item) for item in db.scalars(select(CalibrationSwatch).order_by(CalibrationSwatch.code))]


def list_records(include_withdrawn=True):
    with Session() as db:
        statement = select(CalibrationRecord).order_by(
            CalibrationRecord.created_at.desc(), CalibrationRecord.id.desc()
        )
        if not include_withdrawn:
            statement = statement.where(CalibrationRecord.status == CalibrationStatus.ACTIVE.value)
        return [calibration_view(item) for item in db.scalars(statement)]


def register_instrument(body, actor):
    with Session.begin() as db:
        if db.get(Instrument, body.code) is not None:
            raise HTTPException(409, f"试铺仪 {body.code} 已登记。")
        if body.is_reference:
            existing_ref = db.scalar(select(Instrument).where(Instrument.is_reference.is_(True)))
            if existing_ref is not None:
                raise HTTPException(409, f"基准仪已存在：{existing_ref.code}，一台标尺只设一个基准。")
        instrument = Instrument(
            code=body.code, name=body.name, is_reference=body.is_reference, note=body.note
        )
        db.add(instrument)
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, f"试铺仪 {body.code} 已登记。") from exc
        record(db, actor, "instrument_registered", body.code)
        return instrument_view(instrument)


def register_swatch(body, actor):
    with Session.begin() as db:
        if db.get(CalibrationSwatch, body.code) is not None:
            raise HTTPException(409, f"校准片 {body.code} 已登记。")
        swatch = CalibrationSwatch(code=body.code, name=body.name)
        db.add(swatch)
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, f"校准片 {body.code} 已登记。") from exc
        record(db, actor, "swatch_registered", body.code)
        return swatch_view(swatch)


def submit_calibration(body, actor):
    """登记一组校准读数；同一 (仪器, 校准片) 的 active 记录唯一。"""
    created = []
    with Session.begin() as db:
        require_instrument(db, body.instrument_code)
        for reading in body.readings:
            require_swatch(db, reading.swatch_code)
            duplicate = db.scalar(
                select(CalibrationRecord).where(
                    CalibrationRecord.instrument_code == body.instrument_code,
                    CalibrationRecord.swatch_code == reading.swatch_code,
                    CalibrationRecord.status == CalibrationStatus.ACTIVE.value,
                ).with_for_update()
            )
            if duplicate is not None:
                raise HTTPException(
                    409,
                    f"{body.instrument_code} 对校准片 {reading.swatch_code} 已有有效校准记录，"
                    "请先撤回旧记录再登记。",
                )
            item = CalibrationRecord(
                instrument_code=body.instrument_code,
                swatch_code=reading.swatch_code,
                values={channel: getattr(reading, channel) for channel in CHANNELS},
                author=actor,
            )
            db.add(item)
            db.flush()
            created.append(item)
            record(db, actor, "calibration_submitted", item.id)
        views = [calibration_view(item) for item in created]
    return views


def active_records(db):
    return list(db.scalars(
        select(CalibrationRecord).where(CalibrationRecord.status == CalibrationStatus.ACTIVE.value)
    ))


def active_reading_payload(db):
    """供分族单使用的有效校准读数（含仪器/校准片编号与五通道）。"""
    return [
        {
            "id": item.id,
            "instrument_code": item.instrument_code,
            "swatch_code": item.swatch_code,
            **item.values,
        }
        for item in active_records(db)
    ]


def reference_code(db, preferred=None):
    instrument = None
    if preferred:
        instrument = db.get(Instrument, preferred)
        if instrument is None:
            raise HTTPException(422, f"指定的基准仪 {preferred} 不存在。")
    if instrument is None:
        instrument = db.scalar(select(Instrument).where(Instrument.is_reference.is_(True)))
    return instrument.code if instrument else None


def _wake(run_ids):
    if not run_ids:
        return
    try:
        with redis.pipeline() as commands:
            for run_id in run_ids:
                commands.lpush(WAKE_KEY, run_id)
            commands.ltrim(WAKE_KEY, 0, 199)
            commands.execute()
    except Exception:
        # Redis 仅作唤醒加速，worker 会轮询数据库兜底。
        pass


def withdraw(record_id, body, actor):
    """撤回校准记录：立即失效依赖它的分族单，并为每个受影响单安排重算。

    整个过程在一个事务内完成，配合签发接口的 stale 检查，保证撤回一旦
    提交成功，旧结果在交接路径上立刻不可放行。运行中的单由 worker 在发布
    前检测到 stale 并丢弃本次结果，统一由重算单接管。
    """
    with Session.begin() as db:
        calibration = db.get(CalibrationRecord, record_id)
        if calibration is None:
            raise HTTPException(404, "校准记录不存在。")
        if calibration.status == CalibrationStatus.WITHDRAWN.value:
            raise HTTPException(409, "校准记录已撤回，不能重复撤回。")
        calibration.status = CalibrationStatus.WITHDRAWN.value
        calibration.withdrawn_reason = body.reason
        calibration.withdrawn_at = utcnow()
        record(db, actor, "calibration_withdrawn", calibration.id)

        # 锁定所有引用该记录、且尚未失效的分族单，按创建顺序处理。
        dependents = list(db.scalars(
            select(Run).where(Run.stale.is_(False)).order_by(Run.created_at, Run.id).with_for_update()
        ))
        affected = [
            run for run in dependents
            if run.calibration_scope and calibration.id in run.calibration_scope
        ]
        # 撤回已在本事务生效，重新读取有效读数，作为重算单的新依赖快照。
        fresh_scope = [item["id"] for item in active_reading_payload(db)]
        recompute_ids = []
        for run in affected:
            run.stale = True
            record(db, actor, "run_invalidated", run.id)
            # 已结束单立即重算；运行中的单由 worker 丢弃本次结果，同样由重算单接管。
            replacement = Run(
                dataset_id=run.dataset_id,
                label=f"{run.label}（校准撤回重算）",
                parameter=run.parameter,
                actor=actor,
                reference_instrument=run.reference_instrument,
                calibration_scope=fresh_scope,
                recomputes=run.id,
            )
            db.add(replacement)
            db.flush()
            run.superseded_by = replacement.id
            record(db, actor, "run_recomputed", replacement.id)
            recompute_ids.append(replacement.id)
        affected_ids = [run.id for run in affected]
        response = {
            "withdrawn": calibration_view(calibration),
            "affected_run_ids": affected_ids,
            "recompute_run_ids": recompute_ids,
        }
    _wake(recompute_ids)
    return response
