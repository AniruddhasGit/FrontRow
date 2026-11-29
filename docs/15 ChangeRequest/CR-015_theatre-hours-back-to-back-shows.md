# CR-015: Theatre hours 9:00 am to 1:00 am, shows back to back

| | |
|---|---|
| **Raised** | 2026-11-30, by the owner, in a working session |
| **Status** | **Built and tested locally** (backend browse, demo and admin showtime suites green). Live after the owner's go: deploy, then `scripts/demo_hours.py --apply` on Neon. |
| **Amends** | CR-006's demo schedule (the weekly copy of 4 fixed slots per hall is replaced). Demo copy only: nothing runs unless `DEMO_SHOWTIMES_AHEAD_DAYS` > 0 (AWS leaves it 0). |

## What the owner asked for (their words)

- "The theatre time is from morning 9:00 am to 1:00am at night."
- "there will be only around 45 minutes for the first 3 halls and 1 hour gap for the other 3 halls for cleanups and stuff, so that we can have movies continuously and not missout of profits."

## The rule as built

- Every hall's day starts with a show at **9:00 am**.
- The next show starts when the film ends plus the hall's **changeover**: **45 minutes in Screens 1-3**, **60 minutes in Screens 4-6** (the first three active halls by id, and the rest). Start times are rounded up to the next 5 minutes, as cinemas list them.
- A film is scheduled only if it **ends by 1:00 am**. `[JUDGMENT CALL]` "open until 1:00 am" read as the last film finishing by then; one constant (`DAY_LENGTH`) changes it.
- **One rotation for the whole cinema**: whichever hall is free first takes the next film in turn (skipping a film not released by that day, CR-008 T10), so every film plays each day. The first build rotated per hall and showed only 10 of 17 films on 1 Dec (Redwood Covenant 6 times); rebuilt the same day. Each hall keeps its price and alternates its formats.
- `ends_at` = the film's end + the changeover, so no two shows in a hall overlap (tested).
- **The most shows every hall can fit** (owner, same day: "schedule shows on all screens continuously ... maximize the profit"): each hall's target is the most shows that fit with the day's shortest films (`most_shows`: 6 in every hall with the current 17 films; 7 never fit). A film in turn is taken only if the hall can still reach its target after it; otherwise the next in turn is tried. The first build gave Screens 4-6 five shows (126-162 idle minutes a day); now 36 shows a day instead of 33.

## Pieces

| Piece | Change |
|---|---|
| `backend/app/domain/schedule.py` | `day_plans()` deals one day across all halls; `top_up()` fills every day after the last show up to the horizon with it (a lapsed schedule restarts today, after now). |
| `scripts/demo_hours.py` | One-off owner-run rebuild: removes every show from tomorrow on with the demo crowd's bookings of it, then calls `top_up`. Refuses if any of those bookings is not the crowd's. Re-run after adding films. |
| `scripts/demo_films.py` | No longer re-deals future shows (swapping films into a back-to-back day would overlap the next show); it says to run `demo_hours.py`. |
| `tests/brw/test_cr006_schedule.py` | The weekly-copy tests are replaced by the CR-015 rule: a whole day's times and films, no overlap, nothing past 1:00 am, an hour's changeover with 5-minute rounding, a lapsed schedule restarting today. |

## Live data check (read only, 2026-11-30)

From 1 Dec: 456 showtimes, 8,443 bookings, every one the demo crowd's, none with a trail (rewards, notifications, idempotency). No real customer has a future booking. Today's shows are left as they are.
