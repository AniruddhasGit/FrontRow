"""Live 2026-11-30: every film on Admin > Films said "Poster could not be loaded". The demo films' posters ship with the
website (/art/films/<slug>.webp, CR-006) and only the public poster route knew it; the admin route presigned that path
as a bucket object, which does not exist. Both routes now take the poster's address from one place."""

from __future__ import annotations

from tests.adm.kit import client, make_movie, owner_sql, sign_in  # noqa: F401


def test_the_admin_poster_route_sends_a_demo_film_to_the_website_copy(client):
    film = make_movie(client.db)
    owner_sql(client.db, "UPDATE movie SET poster_object_key = '/art/films/silent-sky.webp' WHERE id = %s", (film,))
    sign_in(client, "admin")
    for url in (f"/api/admin/movies/{film}/poster", f"/api/movies/{film}/poster"):
        r = client.get(url, follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (302, "/art/films/silent-sky.webp"), url
