"""Isolated local test issuer and loopback API. Never run on hosted projects."""

import os
import subprocess
import threading
import time
from uuid import uuid4

import uvicorn
from pytest import MonkeyPatch
from test_security import issuer

from app.core.database import db, settings
from app.main import app
from app.seed import seed

assert (
    settings.database_url.split("?")[0].endswith("/civic_test") and os.getenv("CIVIC_TEST") == "1"
)
settings.ai_enabled = False
with db.begin() as s:
    seed(s, settings.org_id, True)
token = issuer(MonkeyPatch())("citizen")
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18112, log_level="warning"))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
time.sleep(1)
assert server.started
for n in (10, 50, 100):
    result = subprocess.run(
        ["k6", "run", "--quiet", "../tests/load/local.js"],
        env={**os.environ, "USERS": str(n), "TOKEN": token, "RUN": str(uuid4())},
        capture_output=True,
        check=False,
        text=True,
    )
    print(n, result.stdout, result.stderr, flush=True)
    result.check_returncode()
server.should_exit = True
thread.join(5)
