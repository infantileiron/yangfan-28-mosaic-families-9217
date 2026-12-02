"""Initial schema for a fresh Compose volume."""
from src.models.account import Account
from src.models.audit import Event
from src.models.calibration import CalibrationRecord
from src.models.dataset import Dataset
from src.models.instrument import CalibrationSwatch, Instrument
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Instrument, CalibrationSwatch, CalibrationRecord, Run, Review, Event)


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
