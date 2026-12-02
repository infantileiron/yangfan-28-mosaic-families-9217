import json

from sqlalchemy import func, select

from migrations.bootstrap import migrate
from src.business.demo import INSTRUMENTS, demo_calibration, demo_rows
from src.business.profile import PROFILE
from src.config.settings import Session, engine
from src.constants.workflow import CalibrationStatus, Role
from src.models.account import Account
from src.models.calibration import CalibrationRecord
from src.models.dataset import Dataset
from src.models.instrument import CalibrationSwatch, Instrument
from src.services.datasets import save_in
from src.utils.csv_data import parse_csv, render_csv
from src.utils.passwords import hash_password

PASSWORD = "Yangfan-demo-2026"


def seed():
    columns = PROFILE["columns"]
    rows = parse_csv(render_csv(demo_rows(), [column["key"] for column in columns]), columns)
    with Session.begin() as db:
        for role in Role:
            email = f"{role.value}@demo.local"
            if db.get(Account, email) is None:
                db.add(Account(email=email, role=role.value, password_hash=hash_password(PASSWORD)))
        db.flush()
        item, created = save_in(db, PROFILE["seed_name"], rows, "seed", audit=False)

        for offset, code in enumerate(INSTRUMENTS):
            if db.get(Instrument, code) is None:
                db.add(Instrument(
                    code=code,
                    name="基准试铺仪" if offset == 0 else f"换班试铺仪 {offset}",
                    is_reference=(offset == 0),
                    note="售票厅 180mm 试铺线",
                ))
        swatch_codes = {entry["swatch_code"] for entry in demo_calibration()}
        for code in sorted(swatch_codes):
            if db.get(CalibrationSwatch, code) is None:
                db.add(CalibrationSwatch(code=code, name=f"标准校准片 {code}"))
        db.flush()
        calibration_added = 0
        for entry in demo_calibration():
            exists = db.scalar(select(CalibrationRecord).where(
                CalibrationRecord.instrument_code == entry["instrument_code"],
                CalibrationRecord.swatch_code == entry["swatch_code"],
                CalibrationRecord.status == CalibrationStatus.ACTIVE.value,
            ))
            if exists is None:
                db.add(CalibrationRecord(
                    instrument_code=entry["instrument_code"],
                    swatch_code=entry["swatch_code"],
                    values=entry["values"],
                    author="seed",
                ))
                calibration_added += 1
        return {
            "accounts": db.scalar(select(func.count()).select_from(Account)),
            "datasets": db.scalar(select(func.count()).select_from(Dataset)),
            "rows": len(item.rows), "checksum": item.checksum, "created": created,
            "calibration_records": calibration_added,
        }


if __name__ == "__main__":
    migrate(engine)
    print(json.dumps(seed(), ensure_ascii=False))
