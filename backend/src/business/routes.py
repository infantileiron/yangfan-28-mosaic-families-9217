from fastapi import APIRouter, HTTPException

from src.config.settings import Session
from src.constants.workflow import Decision, Stage
from src.services import reviews, runs

from .fixture_board import fixture_board

router = APIRouter()


@router.get("/domain/mosaic-fixtures/{run_id}", summary="读取拼样夹具族、代表样和签发范围")
def read_fixtures(run_id: str):
    with Session() as db:
        run = runs.require(db, run_id)
        if run.status != Stage.SUCCEEDED.value or run.result is None:
            raise HTTPException(409, "计算完成后才能读取夹具族计划。")
        review = reviews.lookup(db, run_id)
        approved = review.samples if review and review.decision == Decision.APPROVE.value else []
        return {"run_id": run.id, **fixture_board(run.result["rows"], approved)}
