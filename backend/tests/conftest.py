"""Keep API tests away from the user's project database."""
import os
import tempfile
from pathlib import Path

TEST_DB = Path(tempfile.gettempdir()) / f"smart_renovation_pytest_{os.getpid()}.db"
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["SMART_RENOVATION_DB"] = str(TEST_DB)
