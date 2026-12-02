"""在导入应用配置前注入内存 SQLite 与假 Redis 的测试夹具。"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters-long")
os.environ.setdefault("JWT_ISSUER", "test-issuer")
os.environ.setdefault("ARTIFACTS_DIR", str(BACKEND / ".pytest-artifacts"))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

import src.config.settings as settings
from migrations.bootstrap import migrate


class FakeRedis:
    def __init__(self):
        self.queue = []

    def pipeline(self):
        outer = self

        class Pipe:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def lpush(self, key, value):
                outer.queue.append(value)

            def ltrim(self, *args):
                pass

            def execute(self):
                return len(outer.queue)

        return Pipe()

    def ping(self):
        return True

    def brpop(self, *args, **kwargs):
        return None


@pytest.fixture
def db_env(monkeypatch, tmp_path):
    # 内存 SQLite 用 StaticPool 固定单连接，保证所有会话看到同一份库；
    # check_same_thread=False 允许 worker 执行路径在同进程内复用连接。
    engine = create_engine(
        "sqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    migrate(engine)
    testing_session = sessionmaker(engine, expire_on_commit=False, future=True)
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "engine", engine)
    monkeypatch.setattr(settings, "Session", testing_session)
    monkeypatch.setattr(settings, "ARTIFACTS", artifacts)
    fake_redis = FakeRedis()
    monkeypatch.setattr(settings, "redis", fake_redis)

    # 服务模块在导入时以 `from ...settings import Session` 绑定了本地名，
    # 必须逐个替换，单连接内存库才能被所有服务共享。
    from src.business import routes as domain_routes
    from src.controllers import workspace as workspace_controller
    from src.services import audit, auth, calibrations, datasets, executor, exports, reviews, runs

    session_clients = (
        audit, auth, calibrations, datasets, executor, exports, reviews, runs,
        domain_routes, workspace_controller,
    )
    for module in session_clients:
        monkeypatch.setattr(module, "Session", testing_session, raising=False)
    monkeypatch.setattr(runs, "redis", fake_redis)
    monkeypatch.setattr(calibrations, "redis", fake_redis)
    monkeypatch.setattr(executor, "ARTIFACTS", artifacts)
    monkeypatch.setattr(exports, "ARTIFACTS", artifacts)
    return testing_session, fake_redis
