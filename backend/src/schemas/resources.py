from datetime import datetime, timezone


def utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def dataset_view(dataset, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author, "created_at": utc(dataset.created_at),
    }
    if include_rows:
        item["rows"] = dataset.rows
    return item


def run_view(run, include_result=False):
    item = {
        "id": run.id, "dataset_id": run.dataset_id, "label": run.label, "parameter": run.parameter,
        "status": run.status, "error": run.error, "actor": run.actor,
        "reference_instrument": run.reference_instrument,
        "stale": run.stale,
        "recomputes": run.recomputes,
        "superseded_by": run.superseded_by,
        "calibration_scope": run.calibration_scope,
        "created_at": utc(run.created_at), "started_at": utc(run.started_at),
        "finished_at": utc(run.finished_at),
    }
    if include_result:
        item["result"] = run.result
    return item


def review_view(review):
    return {
        "id": review.id, "run_id": review.run_id, "decision": review.decision,
        "samples": review.samples, "note": review.note, "reviewer": review.reviewer,
        "created_at": utc(review.created_at),
    }


def instrument_view(instrument):
    return {
        "code": instrument.code, "name": instrument.name,
        "is_reference": instrument.is_reference, "note": instrument.note,
        "created_at": utc(instrument.created_at),
    }


def swatch_view(swatch):
    return {"code": swatch.code, "name": swatch.name, "created_at": utc(swatch.created_at)}


def calibration_view(record):
    return {
        "id": record.id,
        "instrument_code": record.instrument_code,
        "swatch_code": record.swatch_code,
        "values": record.values,
        "status": record.status,
        "withdrawn_reason": record.withdrawn_reason,
        "author": record.author,
        "created_at": utc(record.created_at),
        "withdrawn_at": utc(record.withdrawn_at),
    }


def audit_view(event):
    return {"actor": event.actor, "action": event.action, "subject": event.subject, "created_at": utc(event.created_at)}
