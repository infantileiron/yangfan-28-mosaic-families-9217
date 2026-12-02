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
        if run.stale:
            raise HTTPException(409, "依赖的校准记录已撤回，旧分族结果已失效，正在等待重算，暂不交接。")
        if run.status != Stage.SUCCEEDED.value or run.result is None:
            raise HTTPException(409, "计算完成后才能读取夹具族计划。")
        review = reviews.lookup(db, run_id)
        approved = review.samples if review and review.decision == Decision.APPROVE.value else []
        board = fixture_board(run.result["rows"], approved, run.result.get("held_rows", []))
        return {
            "run_id": run.id,
            "reference_instrument": run.reference_instrument,
            "held_rows": run.result.get("held_rows", []),
            **board,
        }
