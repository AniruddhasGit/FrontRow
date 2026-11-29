"""CR-015 (owner, 2026-11-30): rebuild the demo schedule's future days as the theatre's hours, in one go.

  DATABASE_URL=<owner url> python scripts/demo_hours.py            # dry run: what would change
  DATABASE_URL=<owner url> python scripts/demo_hours.py --apply

Every showtime from tomorrow (the cinema's local midnight) on is removed with the demo crowd's bookings of it (seats,
receipt rows, payments), and the days are built again by app/domain/schedule.top_up: each hall from 9:00 am, back to
back with its changeover (45 minutes in the first three halls, an hour in the others), the last film ending by 1:00 am.
Today's shows stay as they are. It refuses to run if any of those shows has a booking that is not the demo crowd's, or
one with rewards, notifications or an idempotency record (a real customer's trail). Run it again after adding films so
the rebuilt days include them. The demo crowd fills the new shows on the next hourly check (demo_fill).
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import async_url
from app.domain import schedule

HORIZON_DAYS = int(os.environ.get("DEMO_SHOWTIMES_AHEAD_DAYS", "21"))
# the crowd, exactly as migration 0008's demo_delete_bookings knows it: customer-51.. with the demo payment mark
CROWD = ("p.idempotency_key = 'demo-' || b.reference AND u.role = 'customer' "
         "AND u.email ~ '^customer-[0-9]+@[^@]+[.]invalid$' AND split_part(substr(u.email, 10), '@', 1)::integer >= 51")


async def main(apply: bool) -> None:
    engine = create_async_engine(async_url(os.environ["DATABASE_URL"]), hide_parameters=True)
    now = datetime.now(timezone.utc)
    async with engine.connect() as conn:
        zone = ZoneInfo(await conn.scalar(text("SELECT timezone FROM cinema ORDER BY id LIMIT 1")))
        cut = datetime.combine(now.astimezone(zone).date() + timedelta(days=1), time(0), zone)
        q = {"cut": cut}
        shows = await conn.scalar(text("SELECT count(*) FROM showtime WHERE starts_at >= :cut"), q)
        crowd = await conn.scalar(text(f"""SELECT count(*) FROM booking b JOIN showtime s ON s.id = b.showtime_id
            JOIN payment p ON p.id = b.payment_id JOIN users u ON u.id = b.user_id WHERE s.starts_at >= :cut AND {CROWD}"""), q)
        every = await conn.scalar(text("SELECT count(*) FROM booking b JOIN showtime s ON s.id = b.showtime_id "
                                       "WHERE s.starts_at >= :cut"), q)
        trail = await conn.scalar(text("""SELECT count(*) FROM booking b JOIN showtime s ON s.id = b.showtime_id
            WHERE s.starts_at >= :cut AND (EXISTS (SELECT 1 FROM idempotency_record r WHERE r.booking_id = b.id)
              OR EXISTS (SELECT 1 FROM reward_entry r WHERE r.booking_id = b.id)
              OR EXISTS (SELECT 1 FROM notification r WHERE r.booking_id = b.id))"""), q)
        print(f"from {cut.isoformat()}: {shows} showtimes, {every} bookings ({crowd} the demo crowd's), {trail} with a trail")
        if every != crowd or trail:
            sys.exit("refusing: a show from tomorrow on has a booking that is not the demo crowd's")
        await conn.rollback()  # the reads above autobegan a transaction; the change gets its own
        if not apply:
            print("dry run: nothing changed (--apply to rebuild)")
            return
        async with conn.begin():
            ids = "SELECT b.id FROM booking b JOIN showtime s ON s.id = b.showtime_id WHERE s.starts_at >= :cut"
            pays = [r[0] for r in await conn.execute(text(f"SELECT payment_id FROM booking WHERE id IN ({ids})"), q)]
            await conn.execute(text(f"DELETE FROM booking_seat WHERE booking_id IN ({ids})"), q)
            await conn.execute(text(f"DELETE FROM receipt_dispatch WHERE booking_id IN ({ids})"), q)
            await conn.execute(text(f"DELETE FROM booking WHERE id IN ({ids})"), q)
            await conn.execute(text("DELETE FROM payment WHERE id = ANY(:p)"), {"p": pays})
            await conn.execute(text("DELETE FROM showtime_seat WHERE showtime_id IN (SELECT id FROM showtime WHERE starts_at >= :cut)"), q)
            gone = (await conn.execute(text("DELETE FROM showtime WHERE starts_at >= :cut"), q)).rowcount
        added = await schedule.top_up(conn, now, HORIZON_DAYS)
        print(f"removed {gone} showtimes and {len(pays)} crowd bookings; built {added} showtimes up to {HORIZON_DAYS} days ahead")
        for row in await conn.execute(text("""SELECT sc.name, count(*), min(to_char(s.starts_at AT TIME ZONE :z, 'HH24:MI')),
                max(to_char(s.ends_at AT TIME ZONE :z, 'HH24:MI')) FROM showtime s JOIN screen sc ON sc.id = s.screen_id
                WHERE s.starts_at >= :cut AND s.starts_at < :cut + interval '1 day' GROUP BY sc.id, sc.name ORDER BY sc.id"""),
                {**q, "z": str(zone)}):
            print(f"  tomorrow {row[0]}: {row[1]} shows, first {row[2]}, last ends (with changeover) {row[3]}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main("--apply" in sys.argv))
