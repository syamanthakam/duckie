import os
import sys
from pathlib import Path

# Tests import the backend modules the same way uvicorn does (from the backend folder),
# and the module-level app must not create a real duckie.db while tests run.
os.environ.setdefault("DUCKIE_DB_PATH", ":memory:")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
