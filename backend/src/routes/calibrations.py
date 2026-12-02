from fastapi import APIRouter, Depends

from src.routes.dependencies import analyst, current_account, reviewer
from src.schemas.requests import (
    CalibrationRequest,
    InstrumentRequest,
    SwatchRequest,
    WithdrawRequest,
)
from src.services import calibrations

router = APIRouter(dependencies=[Depends(current_account)])


@router.get("/instruments", summary="试铺仪与基准仪")
def list_instruments():
    return calibrations.list_instruments()


@router.post("/instruments", status_code=201, summary="登记试铺仪")
def add_instrument(body: InstrumentRequest, account=Depends(analyst)):
    return calibrations.register_instrument(body, account.email)


@router.get("/calibration-swatches", summary="校准片")
def list_swatches():
    return calibrations.list_swatches()


@router.post("/calibration-swatches", status_code=201, summary="登记校准片")
def add_swatch(body: SwatchRequest, account=Depends(analyst)):
    return calibrations.register_swatch(body, account.email)


@router.get("/calibrations", summary="校准读数（含已撤回）")
def list_calibrations():
    return calibrations.list_records()


@router.post("/calibrations", status_code=201, summary="提交仪器对校准片的读数")
def add_calibration(body: CalibrationRequest, account=Depends(analyst)):
    return calibrations.submit_calibration(body, account.email)


@router.post("/calibrations/{record_id}/withdraw", summary="撤回校准记录并使依赖分族单失效重算")
def withdraw_calibration(record_id: str, body: WithdrawRequest, account=Depends(reviewer)):
    return calibrations.withdraw(record_id, body, account.email)
