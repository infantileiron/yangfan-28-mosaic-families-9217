from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.constants.workflow import CalibrationStatus
from src.models.base import Base, new_id, utcnow


class CalibrationRecord(Base):
    """一条校准读数：某台仪器对某块校准片的五通道读数。

    撤回（status=withdrawn）后记录保留用于审计，不再参与标尺对齐；
    同一 (仪器, 校准片) 同时只允许一条 active 记录，由服务层保证。
    """

    __tablename__ = "calibration_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    instrument_code: Mapped[str] = mapped_column(
        ForeignKey("instruments.code"), index=True
    )
    swatch_code: Mapped[str] = mapped_column(
        ForeignKey("calibration_swatches.code"), index=True
    )
    values: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(
        String(20), default=CalibrationStatus.ACTIVE.value, index=True
    )
    withdrawn_reason: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    withdrawn_at: Mapped[datetime | None]
