"""Starts the API on a hosting service such as Render: updates the tables, then serves on the port the host chose.

Local use does not need this; docker compose runs the two steps as separate containers.
"""
import os
import subprocess
import sys

import uvicorn

if __name__ == "__main__":
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    uvicorn.run("app.api.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
