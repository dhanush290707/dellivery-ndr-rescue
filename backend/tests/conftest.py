import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio

# Ensure backend/ is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.db.database import init_db, reset_db_engine


@pytest_asyncio.fixture
async def isolated_db(tmp_path: Path):
    db_file = tmp_path / "test_ndr.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    os.environ["DATABASE_URL"] = db_url
    os.environ["LLM_PROVIDER"] = "heuristic"
    get_settings.cache_clear()
    await reset_db_engine(db_url)
    await init_db()
    yield db_url
    await reset_db_engine(None)
