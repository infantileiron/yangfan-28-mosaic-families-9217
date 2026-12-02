from datetime import datetime

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, utcnow


class Instrument(Base):
    """试铺仪（读数来源）。is_reference 标记基准标尺所在的基准仪。"""

    __tablename__ = "instruments"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    is_reference: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class CalibrationSwatch(Base):
    """校准片：多台仪器对同一校准片的读数用于拟合标尺换算。"""

    __tablename__ = "calibration_swatches"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
