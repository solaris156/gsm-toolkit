import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Każdy test ma własny katalog danych i własną bazę SQLite."""
    monkeypatch.setenv("GSM_TOOLKIT_HOME", str(tmp_path / "home"))
    from gsm_toolkit.core import database
    db = database.Database(tmp_path / "test.db")
    database.set_db(db)
    yield tmp_path
    db.close()


@pytest.fixture
def op():
    from gsm_toolkit.core.safety import OpContext
    logs = []
    ctx = OpContext(dry_run=False, confirmed=True, auto_backup=False, log=logs.append)
    ctx.logs = logs
    return ctx
