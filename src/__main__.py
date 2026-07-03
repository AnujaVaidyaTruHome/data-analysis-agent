import sys
from pathlib import Path

# Make bare module imports (``api``, ``graph``, ``db`` …) resolvable when run as
# ``python -m src`` — mirrors the pythonpath used by pytest and alembic/env.py so
# the run path equals the test path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8001, reload=False)
