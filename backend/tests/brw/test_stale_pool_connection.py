"""2026-11-29 live incident: the first /api/movies after the database dropped its idle connections was a 7 ms 503.

Neon suspends after 5 idle minutes and closes every connection; the pool handed the dead one to the next request.
Here the server ends the pooled connection on purpose, and the next checkout must still answer (pool_pre_ping).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db import make_engine
from tests.brw.kit import settings_for

pytestmark = pytest.mark.anyio


async def test_a_connection_the_server_closed_is_replaced_not_handed_out(migrated_db):
    engine = make_engine(settings_for(migrated_db))
    try:
        async with engine.connect() as conn:
            pid = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
        # the connection is back in the pool, idle; the server now ends it, as Neon's suspend does (from a second
        # engine: the app role may end its own sessions; the owner role may not)
        other = make_engine(settings_for(migrated_db))
        async with other.connect() as killer:
            assert (await killer.execute(text("SELECT pg_terminate_backend(:p)"), {"p": pid})).scalar_one() is True
        await other.dispose()
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT 1"))).scalar_one() == 1
    finally:
        await engine.dispose()
