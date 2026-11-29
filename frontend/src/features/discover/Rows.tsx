// CR-008 T10 + T13a/d: what sits under the landing's hall - the featured hero, Top rated, Now showing, Coming soon and
// Recently viewed. Every row is a wrapping poster grid (T16: nothing scrolls sideways) built from the one /api/movies
// read the landing already made; Recently viewed is this browser's own list (discover.ts recentStore, try/catch).
// "Top rated" is the owner's first row ("... (top rated)"): the same order for everyone, by the stars customers gave.
import { useEffect, useReducer, useRef, useState, type CSSProperties, type MouseEvent } from "react";
import { navigate } from "../../router";
import type { Film } from "../browse/api";
import { Poster } from "../browse/Poster";
import { runtimeName } from "../browse/logic";
import { stillPath } from "../hall3d/still";
import { FilmTile, Genres, RatingBadge, releaseLabel } from "./Bits";
import { carousel, featured, readRecent, recentFilms, recentStore, ROW_SIZE, rows, turning } from "./discover";

const TURN_MS = 7000;

function go(e: MouseEvent<HTMLAnchorElement>, to: string) {
  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  navigate(to);
}

export function Discover({ films }: { films: Film[] }) {
  const { top, now, soon } = rows(films);
  const [recent] = useState(() => readRecent(recentStore()));
  const viewed = recentFilms(recent, films);
  return (
    <section className="fr-discover" aria-label="Discover films">
      <Hero films={featured(films)} />
      {top.length ? <Row id="top-rated" title="Top rated" note="Highest scores from people who saw them here." films={top} all="/films" /> : null}
      <Row id="now-showing-row" title="Now showing" note={`${now.length} ${now.length === 1 ? "film" : "films"} with shows this week.`}
           films={now} all="/films" />
      {soon.length ? <Row id="coming-soon-row" title="Coming soon" note="Like one to show it is wanted." films={soon} all="/films#coming-soon" /> : null}
      {viewed.length ? <Row id="recently-viewed" title="Recently viewed" note="On this device." films={viewed} /> : null}
    </section>
  );
}

function Row({ id, title, note, films, all }: { id: string; title: string; note: string; films: Film[]; all?: string }) {
  return (
    <section aria-labelledby={id}>
      <div className="fr-row-head">
        <h2 id={id}>{title}</h2>
        <p>{note}</p>
        {all && films.length > ROW_SIZE ? (
          <a className="fr-see-all" href={all} aria-label={`See all: ${title}`} onClick={(e) => go(e, all)}>See all →</a>
        ) : null}
      </div>
      <ul className="fr-tiles">{films.slice(0, ROW_SIZE).map((f) => <FilmTile key={f.id} film={f} />)}</ul>
    </section>
  );
}

/** T13a, made a sliding carousel (owner, 2026-11-30: "turn this into carousel"): the film's wide still fills the slide,
 *  its neighbours peek in at the sides, and the row glides. Turns every 7 s only while nothing holds it: it waits while
 *  the pointer is over it, focus is inside it, the tab is hidden or it is off-screen, and it never turns under reduced
 *  motion or after Pause (WCAG 2.2.2). Prev / next, the dots, a click on a neighbour and a swipe always work. */
function Hero({ films }: { films: Film[] }) {
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [s, dispatch] = useReducer(carousel, { index: 0, count: films.length, stopped: reduced, holds: [] });
  const [stills, setStills] = useState<Record<number, string>>({});
  const box = useRef<HTMLElement>(null);
  const press = useRef<{ x: number; y: number } | null>(null);
  const swiped = useRef(false);
  useEffect(() => dispatch({ type: "count", count: films.length }), [films.length]);
  useEffect(() => {
    // the demo films' 2.39:1 stills; a film without one keeps its blurred poster as the backdrop (one try: no wait)
    let live = true;
    for (const f of films) void stillPath(f.id, fetch, { tries: 1 }).then((p) => live && p && setStills((m) => ({ ...m, [f.id]: p })));
    return () => {
      live = false;
    };
  }, [films]);
  useEffect(() => {
    const vis = () => dispatch({ type: document.hidden ? "hold" : "release", why: "hidden" });
    document.addEventListener("visibilitychange", vis);
    const seen = new IntersectionObserver(([e]) => dispatch({ type: e.isIntersecting ? "release" : "hold", why: "offscreen" }));
    if (box.current) seen.observe(box.current);
    return () => {
      document.removeEventListener("visibilitychange", vis);
      seen.disconnect();
    };
  }, []);
  const playing = turning(s);
  useEffect(() => {
    if (!playing) return;
    const t = window.setTimeout(() => dispatch({ type: "tick" }), TURN_MS); // client-side only; re-armed per slide
    return () => window.clearTimeout(t);
  }, [playing, s.index]);
  if (!films.length) return null;
  const n = films.length;
  return (
    <section ref={box} className="fr-hero" aria-roledescription="carousel" aria-label="Featured films"
             data-playing={playing || undefined} style={{ "--fr-turn": `${TURN_MS}ms` } as CSSProperties}
             onPointerEnter={(e) => e.pointerType === "mouse" && dispatch({ type: "hold", why: "hover" })}
             onPointerLeave={() => dispatch({ type: "release", why: "hover" })}
             onFocus={() => dispatch({ type: "hold", why: "focus" })}
             onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && dispatch({ type: "release", why: "focus" })}>
      <div className="fr-hero-slides" aria-live={playing ? "off" : "polite"}
           onPointerDown={(e) => { press.current = { x: e.clientX, y: e.clientY }; swiped.current = false; }}
           onPointerUp={(e) => {
             const p = press.current;
             press.current = null;
             if (!p) return;
             const dx = e.clientX - p.x;
             if (Math.abs(dx) < 48 || Math.abs(dx) < Math.abs(e.clientY - p.y)) return;
             swiped.current = true; // the click that follows a swipe is not a click on a link or a neighbour
             dispatch({ type: dx < 0 ? "next" : "prev" });
           }}
           onClickCapture={(e) => {
             if (swiped.current) {
               e.preventDefault();
               e.stopPropagation();
               swiped.current = false;
             }
           }}>
        {films.map((f, i) => {
          // the slide's place relative to the current one, the short way round: -1 left, 0 centre, 1 right
          let d = (i - s.index + n) % n;
          if (d > n / 2) d -= n;
          const here = d === 0;
          return (
            <article key={f.id} className="fr-hero-slide" data-current={here ? "" : undefined} data-near={Math.abs(d) === 1 ? "" : undefined}
                     style={{ "--d": d } as CSSProperties} aria-hidden={!here}
                     aria-roledescription="slide" aria-label={`${i + 1} of ${n}: ${f.title}`}
                     onClick={here ? undefined : () => dispatch({ type: "go", index: i })}>
              <div className="fr-hero-glow" style={{ backgroundImage: `url(${f.poster_url})` }} aria-hidden="true" />
              {stills[f.id] ? (
                <img className="fr-hero-still" src={stills[f.id]} alt="" decoding="async" loading={Math.abs(d) <= 1 ? "eager" : "lazy"}
                     onLoad={(e) => { e.currentTarget.dataset.ready = ""; }} />
              ) : null}
              <div className="fr-hero-body" inert={!here}>
                <Poster src={f.poster_url} title={f.title} />
                <div>
                  <p className="fr-hero-kicker">Featured · {f.rating.count ? "Top rated" : "Now showing"}</p>
                  <h2 className="fr-hero-title">{f.title}</h2>
                  <p className="fr-hero-meta">
                    <RatingBadge rating={f.rating} />
                    <span className="fr-mono">{runtimeName(f.runtime_minutes)}</span>
                    <span className="fr-chip">{f.certification.name}</span>
                    {f.release_date ? <span>Out {releaseLabel(f.release_date)}</span> : null}
                  </p>
                  <Genres film={f} />
                  <p className="fr-hero-synopsis">{f.synopsis}</p>
                  <a className="fr-hero-cta" href={`/movies/${f.id}`} onClick={(e) => go(e, `/movies/${f.id}`)}>Showtimes and details</a>
                </div>
              </div>
            </article>
          );
        })}
      </div>
      {n > 1 ? (
        <div className="fr-hero-controls">
          <button type="button" aria-label="Previous film" onClick={() => dispatch({ type: "prev" })}>←</button>
          <div className="fr-hero-dots">
            {films.map((f, i) => (
              <button key={f.id} type="button" className="fr-hero-dot" aria-label={`Show film ${i + 1} of ${n}`}
                      aria-current={i === s.index} onClick={() => dispatch({ type: "go", index: i })} />
            ))}
          </div>
          <button type="button" aria-label="Next film" onClick={() => dispatch({ type: "next" })}>→</button>
          <button type="button" className="fr-hero-pause" aria-label={s.stopped ? "Play the featured films" : "Pause the featured films"}
                  onClick={() => dispatch({ type: s.stopped ? "play" : "stop" })}>{s.stopped ? "▶" : "❚❚"}</button>
        </div>
      ) : null}
    </section>
  );
}
