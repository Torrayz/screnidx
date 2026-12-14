"""Keep automated tests isolated from the user's private wallet database."""
from __future__ import annotations

import os
from pathlib import Path


TEST_DB = Path("/tmp/nexusquant-test.sqlite3")
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["NQ_DB_PATH"] = str(TEST_DB)
