"""CR-006: the demo schedule never runs out. No timer and no scheduled job (SRC-003: nothing runs on a schedule):
the public listing calls top_up(), at most once an hour per Redis key, and only when DEMO_SHOWTIMES_AHEAD_DAYS > 0
(the Render demo copy; the AWS copy leaves it 0 and nothing here ever runs).

When the last showtime starts less than (horizon - 7) days from now, the days after it are filled up to the horizon,
each hall's day as one chain from 9:00 am to 1:00 am with its changeover between films (CR-015, day_plans below). Each
hall keeps its price and formats; the films are dealt to whichever hall is free first, in id order, skipping a film not
released by that day (CR-008 T10: a film coming soon gets no show before its release date). Each film's display_until is pushed
to cover its new showtimes (the listing's visibility window). Seat sets are written by the admin path's own
write_seat_set. One Postgres advisory lock makes concurrent visitors a single top-up.

Not audited: there is no actor (S-ADM-02 forbids an audit row without one); the log line is the record.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.domain.admin.showtimes import write_seat_set
from app.domain.browse.catalogue import default_zone, load_zones
from app.models import movie, screen, showtime

log = logging.getLogger("app.schedule")
WEEK = timedelta(days=7)
LOCK = 7_260_301  # pg_advisory_xact_lock key for the top-up; any constant no other code uses


async def delete_history(conn: AsyncConnection, now: datetime, days: int) -> int:
    """CR-006 (owner ruling 2026-11-22): the demo deletes the seat rows of showtimes older than `days`, and those old
    showtimes no booking references, through the one SECURITY DEFINER function (migration 0004). Bookings are never
    touched, and the app role itself holds no DELETE grant. Returns the number of showtimes deleted."""
    async with conn.begin():
        gone = await conn.scalar(text("SELECT demo_delete_history(:cutoff)"), {"cutoff": now - timedelta(days=days)})
    if gone:
        log.info("demo history deleted", extra={"showtimes_deleted": gone, "older_than_days": days})
    return gone or 0


# CR-012 (owner ruling 2026-11-23): "keep the old bookings for 6 months" for the admin and manager analytics. The demo
# crowd's bookings go after this many days, and no show history goes sooner, whatever DEMO_HISTORY_DAYS says.
KEEP_DAYS = 180
BOOKING_BATCH = 2000  # crowd bookings deleted per call at most: a day's worth is ~900, so the hourly call keeps up


async def delete_demo_bookings(conn: AsyncConnection, now: datetime) -> int:
    """CR-012: the demo crowd's bookings of shows that started more than KEEP_DAYS ago, with their seats, receipts and
    payments, through the one SECURITY DEFINER function (migration 0008), which deletes only crowd rows carrying the
    demo payment mark. A real customer's booking is never touched. Returns the number of bookings deleted."""
    async with conn.begin():
        gone = await conn.scalar(text("SELECT demo_delete_bookings(:cutoff, :n)"),
                                 {"cutoff": now - timedelta(days=KEEP_DAYS), "n": BOOKING_BATCH})
    if gone:
        log.info("demo bookings expired", extra={"bookings_deleted": gone, "older_than_days": KEEP_DAYS})
    return gone or 0


# CR-015 (owner, 2026-11-30): "The theatre time is from morning 9:00 am to 1:00 am at night. ... around 45 minutes for
# the first 3 halls and 1 hour gap for the other 3 halls for cleanups ... so that we can have movies continuously."
# Each hall's day is one chain: the first show at OPEN, the next as soon as the film ends plus the hall's changeover
# (rounded up to the next 5 minutes, as cinemas list times), while the film still ends by OPEN + DAY_LENGTH.
OPEN = time(9, 0)
DAY_LENGTH = timedelta(hours=16)  # 9:00 am to 1:00 am: the last film of the day ends by 1:00 am
STEP_MINUTES = 5


def changeover(rank: int) -> timedelta:
    """The cleaning gap after a film: 45 minutes in the first three halls (by id), an hour in the others."""
    return timedelta(minutes=45 if rank < 3 else 60)


SLACK = STEP_MINUTES - 1  # the most a start is ever moved by rounding it up to 5 minutes


def most_shows(pool: list[int], gap: int, minutes: int) -> int:
    """How many shows a hall can surely fit in `minutes`: n films (the n shortest of the day's `pool`, ascending) with
    n - 1 changeovers of `gap`, each start rounded up by at most SLACK."""
    n = 0
    while n < len(pool) and sum(pool[:n + 1]) + n * (gap + SLACK) <= minutes:
        n += 1
    return n


def day_plans(day: date, zone: ZoneInfo, ranks: list[int], after: int, next_film: Callable[[int, datetime], int],
              runtime: dict[int, int], pool: list[int]) -> tuple[list[list[tuple[int, datetime, datetime]]], int]:
    """Every hall's shows for one local day, dealt from ONE rotation: whichever hall is free first takes the next film
    in turn, so the day's shows spread over all the films instead of each hall walking the same few. A show is
    (film, starts, ends), ends = the film's end plus the hall's changeover; the hall's next show starts there, rounded up
    to 5 minutes. `pool` is the runtimes of the films that may play that day, ascending.

    CR-015 (owner 2026-11-30: "schedule shows on all screens continuously ... maximize the profit"): each hall first
    gets a target, the most shows it can fit (most_shows). A film in turn is taken only if the hall can still reach its
    target after it with the shortest films; otherwise the next film in turn is tried. Past the target, any film that
    ends by 1:00 am is a bonus show; when none fits, that hall's day is over. Returns the shows per hall (in `ranks`
    order) and the last film dealt."""
    first = datetime.combine(day, OPEN, zone)
    close = first + DAY_LENGTH
    gaps = [int(changeover(r).total_seconds() // 60) for r in ranks]
    target = [most_shows(pool, g, int(DAY_LENGTH.total_seconds() // 60)) for g in gaps]
    free = [first] * len(ranks)
    shows: list[list[tuple[int, datetime, datetime]]] = [[] for _ in ranks]
    open_halls = set(range(len(ranks)))

    def leaves_room(i: int, film_ends: datetime) -> bool:
        m = max(0, target[i] - len(shows[i]) - 1)  # shows still owed after this one
        return film_ends + timedelta(minutes=sum(pool[:m]) + m * (gaps[i] + SLACK)) <= close

    while open_halls:
        i = min(open_halls, key=lambda k: (free[k], k))
        starts, chosen = free[i], None
        for check in (lambda end: leaves_room(i, end), lambda end: end <= close):  # the target first, then any fit
            film = after
            for _ in range(len(pool)):
                film = next_film(film, starts)
                if check(starts + timedelta(minutes=runtime[film])):
                    chosen = film
                    break
            if chosen is not None:
                break
        if chosen is None:
            open_halls.discard(i)
            continue
        after = chosen
        ends = starts + timedelta(minutes=runtime[chosen]) + changeover(ranks[i])
        shows[i].append((chosen, starts, ends))
        free[i] = ends + timedelta(minutes=-ends.astimezone(zone).minute % STEP_MINUTES)
    return shows, after


async def top_up(conn: AsyncConnection, now: datetime, horizon_days: int) -> int:
    """Returns the number of showtimes added (0 when the schedule already reaches far enough)."""
    horizon = now + timedelta(days=horizon_days)
    async with conn.begin():
        await conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK})
        last = await conn.scalar(select(func.max(showtime.c.starts_at)))
        if last is None or last >= horizon - WEEK:
            return 0
        released = dict((await conn.execute(
            select(movie.c.id, movie.c.release_date).where(movie.c.published_at.is_not(None)).order_by(movie.c.id))).all())
        films = list(released)
        zone = ZoneInfo(default_zone(await load_zones(conn)))

        def next_film(after: int, starts: datetime) -> int:
            day = starts.astimezone(zone).date()
            start = films.index(after) + 1 if after in films else 0
            for k in range(len(films)):
                film = films[(start + k) % len(films)]
                if released[film] is None or released[film] <= day:
                    return film
            return after
        runtime = dict((await conn.execute(select(movie.c.id, movie.c.runtime_minutes))).all())
        # Each active hall keeps its price and its formats in turn; the films go on, for all halls together, after the
        # latest show's film. A hall that has never had a show has no price to copy and is left alone.
        halls = []
        active = (await conn.execute(select(screen.c.id).where(screen.c.is_active).order_by(screen.c.id))).scalars().all()
        for rank, hall in enumerate(active):
            latest = (await conn.execute(select(showtime.c.movie_id, showtime.c.base_price_paise)
                                         .where(showtime.c.screen_id == hall).order_by(showtime.c.starts_at.desc())
                                         .limit(1))).first()
            if latest is not None:
                formats = sorted((await conn.execute(select(showtime.c.format_id).where(showtime.c.screen_id == hall)
                                                     .distinct())).scalars())
                halls.append({"rank": rank, "id": hall, "price": latest.base_price_paise, "formats": formats})
        after = await conn.scalar(select(showtime.c.movie_id).order_by(showtime.c.starts_at.desc(), showtime.c.id.desc()).limit(1))
        added, reach = 0, {}
        # After a long quiet spell the schedule may have ended long ago: start today, never in the gap.
        day = max(last.astimezone(zone).date() + timedelta(days=1), now.astimezone(zone).date())
        while day <= horizon.astimezone(zone).date():
            pool = sorted(runtime[f] for f in films if released[f] is None or released[f] <= day)
            plans, after = day_plans(day, zone, [h["rank"] for h in halls], after, next_film, runtime, pool)
            for h, plan in zip(halls, plans):
                for n, (film, starts, ends) in enumerate(plan):
                    if starts <= now:
                        continue
                    new_id = await conn.scalar(insert(showtime).values(
                        movie_id=film, screen_id=h["id"], starts_at=starts, ends_at=ends, base_price_paise=h["price"],
                        format_id=h["formats"][n % len(h["formats"])], seat_count_at_creation=0, version=1)
                        .returning(showtime.c.id))
                    written = await write_seat_set(conn, new_id, h["id"])
                    await conn.execute(update(showtime).where(showtime.c.id == new_id).values(seat_count_at_creation=written))
                    reach[film] = max(reach.get(film, starts), starts)
                    added += 1
            day += timedelta(days=1)
        for film, until in reach.items():  # the film stays visible through its last new showtime's day
            await conn.execute(update(movie).where(movie.c.id == film, movie.c.display_until < until + timedelta(days=1))
                               .values(display_until=until + timedelta(days=1), version=movie.c.version + 1))
    log.info("demo schedule topped up", extra={"showtimes_added": added, "horizon_days": horizon_days})
    return added
