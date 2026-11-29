"""CR-006: the demo schedule tops itself up on the listing read (app/domain/schedule.py), with no timer.

Two films (100 and 130 minutes), one hall, one showtime a day for a week. A listing read 3 days before the schedule
ends, with a 21-day horizon, fills every following day up to the horizon as CR-015 says (owner 2026-11-30): shows from
9:00 am, back to back with the hall's changeover (45 minutes in the first three halls, an hour in the others), the last
film ending by 1:00 am; each show's price and seat set, the films' display windows, and a second read the same hour
adds nothing.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from tests.brw.kit import (SetClock, api, book_seat, flush_redis, make_category, make_cinema, make_movie, make_screen, make_seat,
                           make_showtime, one, owner_sql, reset_catalogue)

pytestmark = pytest.mark.anyio


@pytest.fixture
def world(migrated_db):
    reset_catalogue(migrated_db)
    flush_redis()
    db = migrated_db
    hall = make_screen(db, make_cinema(db))
    cat = make_category(db)
    for n in (1, 2):
        make_seat(db, hall, "A", n, 1, n, cat)
    a = make_movie(db, runtime=100, display_until="2026-08-22T00:00:00+05:30")
    b = make_movie(db, runtime=130, display_until="2026-08-22T00:00:00+05:30")
    for d in range(7):  # 15..21 Aug, 18:00, film a; 15 minutes of changeover after the film
        start = datetime.fromisoformat("2026-08-15T18:00:00+05:30") + timedelta(days=d)
        make_showtime(db, a, hall, start.isoformat(), (start + timedelta(minutes=115)).isoformat(), price=1299)
    return {"db": db, "a": a, "b": b, "hall": hall}


async def test_each_day_runs_from_9_am_back_to_back_and_the_last_film_ends_by_1_am(world):
    db = world["db"]
    clock = SetClock()
    clock.set("2026-08-18T12:00:00+05:30")
    async with api(db, clock, DEMO_SHOWTIMES_AHEAD_DAYS="21") as c:
        assert (await c.get("/api/movies")).status_code == 200
        # 22 Aug, the first new day: the hall's last film was a, so b opens; a 45-minute changeover (the first halls)
        day = [(r[0], r[1], r[2]) for r in owner_sql(db,
               "SELECT movie_id, to_char(starts_at AT TIME ZONE 'Asia/Kolkata', 'HH24:MI'), "
               "to_char(ends_at AT TIME ZONE 'Asia/Kolkata', 'HH24:MI') FROM showtime "
               "WHERE starts_at >= '2026-08-22T00:00:00+05:30' AND starts_at < '2026-08-23T00:00:00+05:30' ORDER BY starts_at")]
        a, b = world["a"], world["b"]
        assert day == [(b, "09:00", "11:55"), (a, "11:55", "14:20"), (b, "14:20", "17:15"), (a, "17:15", "19:40"),
                       (b, "19:40", "22:35"), (a, "22:35", "01:00")]  # b at 01:00 would end at 03:10: the day is over
        # 22 Aug .. 8 Sep (18 days of 6), after the 7 seeded shows; each with its price and seat set
        assert one(db, "SELECT count(*) FROM showtime") == 7 + 18 * 6
        assert one(db, "SELECT count(*) FROM showtime WHERE base_price_paise <> 1299 OR seat_count_at_creation <> 2") == 0
        assert one(db, "SELECT count(*) FROM showtime_seat") == (7 + 18 * 6) * 2
        # never two shows at once in the hall, and no film runs past 1:00 am
        assert one(db, "SELECT count(*) FROM showtime x JOIN showtime y ON y.screen_id = x.screen_id AND y.id <> x.id "
                       "AND y.starts_at >= x.starts_at AND y.starts_at < x.ends_at") == 0
        assert one(db, "SELECT count(*) FROM showtime s JOIN movie m ON m.id = s.movie_id WHERE s.starts_at > '2026-08-22' "
                       "AND s.starts_at + make_interval(mins => m.runtime_minutes) > "
                       "date_trunc('day', s.starts_at AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata' + interval '25 hours'") == 0
        # each film stays visible through the day after its last new showtime
        assert one(db, "SELECT display_until > '2026-09-08T22:00:00+05:30' FROM movie WHERE id = %s", (a,))
        assert (await c.get("/api/movies")).status_code == 200  # the same hour: the Redis key stops a second check
    assert one(db, "SELECT count(*) FROM showtime") == 7 + 18 * 6


def test_an_hour_changeover_in_the_other_halls_and_starts_rounded_up_to_5_minutes():
    from datetime import date
    from zoneinfo import ZoneInfo
    from app.domain.schedule import day_plans
    zone = ZoneInfo("Asia/Kolkata")
    (plan,), _ = day_plans(date(2026, 8, 22), zone, [3], 0, lambda after, starts: 1, {1: 98}, [98])  # the fourth hall
    starts = [s.astimezone(zone).strftime("%H:%M") for _, s, _ in plan]
    assert starts[:3] == ["09:00", "11:40", "14:20"]  # 10:38 + 60 = 11:38, listed at 11:40
    assert plan[0][2].astimezone(zone).strftime("%H:%M") == "11:38"  # ends = the film's end + the hour
    assert starts[-1] == "22:20" and len(plan) == 6  # 22:20 + 98 = 23:58; the next would start at 01:00


async def test_off_by_default(world):
    clock = SetClock()
    clock.set("2026-08-18T12:00:00+05:30")
    async with api(world["db"], clock) as c:
        assert (await c.get("/api/movies")).status_code == 200
    assert one(world["db"], "SELECT count(*) FROM showtime") == 7


async def test_a_lapsed_schedule_restarts_today_not_in_the_past(world):
    """The schedule ended 21 Aug; nobody visited until 10 Sep at noon. The new days start today, after now."""
    db = world["db"]
    clock = SetClock()
    clock.set("2026-09-10T12:00:00+05:30")
    async with api(db, clock, DEMO_SHOWTIMES_AHEAD_DAYS="14") as c:
        assert (await c.get("/api/movies")).status_code == 200
        # nothing was written into the gap between the old schedule and today
        assert one(db, "SELECT count(*) FROM showtime WHERE starts_at > '2026-08-22T00:00:00+05:30' "
                       "AND starts_at < '2026-09-10T00:00:00+05:30'") == 0
        # today's 9:00 and 11:55 shows had already started: the four after noon remain
        assert one(db, "SELECT count(*) FROM showtime WHERE starts_at >= '2026-09-10T00:00:00+05:30' "
                       "AND starts_at < '2026-09-11T00:00:00+05:30'") == 4
        assert one(db, "SELECT min(starts_at) > '2026-09-10T12:00:00+05:30' FROM showtime WHERE starts_at > '2026-09-01'")
        assert (await c.get("/api/movies")).json()["count"] >= 1


async def test_history_older_than_the_window_frees_the_seat_rows_and_keeps_every_booking(world):
    """CR-006 (owner ruling 2026-11-22): DEMO_HISTORY_DAYS deletes the seat rows of old showtimes and the old showtimes no
    booking references, through demo_delete_history (migration 0004). Bookings and payments are never touched, and the
    app role itself has no DELETE grant on those tables."""
    db = world["db"]
    seat_id = one(db, "SELECT min(id) FROM seat WHERE screen_id = %s", (world["hall"],))
    booked = one(db, "SELECT min(id) FROM showtime")  # 15 Aug, booked
    book_seat(db, booked, seat_id)
    clock = SetClock()
    clock.set("2026-10-01T12:00:00+05:30")  # with a 45-day window, 15 and 16 Aug are history
    from app.db import make_engine
    from app.domain import schedule
    from tests.brw.kit import settings_for
    engine = make_engine(settings_for(db))  # connects as frontrow_app: the restricted role can run the function
    async with engine.connect() as conn:
        assert await schedule.delete_history(conn, clock.now(), 45) == 1  # 16 Aug: nobody booked it
    await engine.dispose()
    assert one(db, "SELECT count(*) FROM showtime") == 6  # the booked 15 Aug show stays
    assert one(db, "SELECT count(*) FROM booking") == 1 and one(db, "SELECT count(*) FROM payment") == 1
    assert one(db, "SELECT count(*) FROM showtime_seat WHERE showtime_id = %s", (booked,)) == 0  # its seat rows went
    assert one(db, "SELECT count(*) FROM showtime_seat") == 5 * 2  # the five recent shows keep theirs
    assert one(db, "SELECT has_table_privilege('frontrow_app', 'showtime', 'DELETE')") is False


def test_the_function_refuses_a_cutoff_nearer_than_30_days(world):
    import psycopg
    with pytest.raises(psycopg.errors.RaiseException):
        one(world["db"], "SELECT demo_delete_history(now() - interval '29 days')")


def test_the_halls_share_one_rotation_and_a_shorter_film_fills_the_last_gap():
    """CR-015: two halls deal from one turn of four films, so both halls' first shows are different films and every
    film plays; late in the day a film that would end after 1:00 am is passed over for a shorter one that fits."""
    from datetime import date
    from zoneinfo import ZoneInfo
    from app.domain.schedule import day_plans
    zone = ZoneInfo("Asia/Kolkata")
    order = [1, 2, 3, 4]
    turn = lambda after, starts: order[(order.index(after) + 1) % 4] if after in order else 1  # noqa: E731
    plans, last = day_plans(date(2026, 8, 22), zone, [0, 4], 4, turn, {1: 150, 2: 150, 3: 150, 4: 90}, [90, 150, 150, 150])
    assert [p[0][0] for p in plans] == [1, 2]  # hall 1 takes film 1 at 9:00, hall 2 film 2
    assert {f for p in plans for f, _, _ in p} == {1, 2, 3, 4}
    for plan in plans:
        for (_, s1, e1), (_, s2, _) in zip(plan, plan[1:]):
            assert s2 >= e1  # never two shows at once in a hall
        film, starts, _ = plan[-1]
        close = starts.astimezone(zone).replace(hour=1, minute=0) + (timedelta(days=1) if starts.astimezone(zone).hour >= 9 else timedelta(0))
        assert starts + timedelta(minutes={1: 150, 2: 150, 3: 150, 4: 90}[film]) <= close
    for plan in plans:  # no hall stops while even the shortest film (90 minutes) could still finish by 1:00 am
        _, starts, ends = plan[-1]
        nxt = ends + timedelta(minutes=-ends.astimezone(zone).minute % 5)
        assert nxt + timedelta(minutes=90) > starts.astimezone(zone).replace(hour=9, minute=0) + timedelta(hours=16)
    assert last in order


def test_every_hall_reaches_the_most_shows_it_can_fit_with_the_real_films():
    """CR-015 (owner: "schedule shows on all screens continuously ... maximize the profit"). The 17 films on release on
    1 Dec, in their rotation order: the first build gave Screens 4-6 five shows each (126-162 idle minutes a day). With
    the target every hall gets six, the most that fit (seven do not even with the shortest films), and most films play."""
    from datetime import date
    from zoneinfo import ZoneInfo
    from app.domain.schedule import day_plans, most_shows
    zone = ZoneInfo("Asia/Kolkata")
    order = [104, 124, 98, 109, 131, 121, 96, 129, 112, 141, 122, 114, 116, 92, 133, 118, 127]  # runtimes in id order
    ids = list(range(1, len(order) + 1))
    runtime = dict(zip(ids, order))
    turn = lambda after, starts: ids[(ids.index(after) + 1) % len(ids)] if after in ids else ids[0]  # noqa: E731
    pool = sorted(order)
    assert [most_shows(pool, g, 960) for g in (45, 60)] == [6, 6]
    for day in range(1, 8):  # a week, each day continuing the rotation
        plans, last = day_plans(date(2026, 12, day), zone, [0, 1, 2, 3, 4, 5], ids[day * 5 % len(ids)], turn, runtime, pool)
        assert [len(p) for p in plans] == [6, 6, 6, 6, 6, 6], (day, [len(p) for p in plans])
        for rank, plan in enumerate(plans):
            gap = 45 if rank < 3 else 60
            for (f1, s1, e1), (_, s2, _) in zip(plan, plan[1:]):
                assert e1 == s1 + timedelta(minutes=runtime[f1] + gap) and s2 >= e1
            film, starts, _ = plan[-1]
            assert starts + timedelta(minutes=runtime[film]) <= plan[0][1] + timedelta(hours=16)  # ends by 1:00 am
        assert len({f for p in plans for f, _, _ in p}) >= 14  # variety: most of the 17 films play that day
