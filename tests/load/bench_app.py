"""The portal with a test sign-in. bench.py starts it against a disposable database only."""

import os
from uuid import UUID

from fastapi import Header

from app import main
from app.core.auth import identity
from app.core.database import settings

assert (
    settings.database_url.split("?")[0].endswith("/civic_test") and os.environ["CIVIC_TEST"] == "1"
)
assert "@127.0.0.1:" in settings.database_url


def tester(x_bench_user: str = Header()):
    return UUID(x_bench_user), None


main.app.dependency_overrides[identity] = tester
counted = main.limit
# One host sends all the traffic here. Keep the Redis call and lift the per-host limit.
main.limit = lambda key, maximum: counted(key, 10**9)
app = main.app
