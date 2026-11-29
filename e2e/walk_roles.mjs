// Every role's screens on a deployed site, signed in as the seeded demo accounts (owner 2026-11-30: "complete the other
// personas"). Per page: a screenshot, page errors, console errors, every /api answer >= 400, and visible failure copy.
// Run: FR_BASE=https://<web> FR_DEMO_PASSWORD=<from logincreds.txt> node walk_roles.mjs  -> e2e/evidence/roles/
// The password comes from the environment only; nothing here prints or saves it.
import fs from "node:fs";
import { BASE, launch } from "./lib.mjs";

const OUT = new URL("./evidence/roles/", import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1");
fs.mkdirSync(OUT, { recursive: true });
const PASSWORD = process.env.FR_DEMO_PASSWORD;
if (!PASSWORD) throw new Error("FR_DEMO_PASSWORD is not set");
const FAILURE = /could not be loaded|something went wrong|try again later|not available right now|failed/i;

const ROLES = {
  admin: ["admin-01@demo.frontrow.invalid", ["/admin", "/admin/movies", "/admin/movies/new", "/admin/showtimes", "/admin/halls",
    "/admin/seat-categories", "/admin/venue", "/admin/lookups", "/admin/managers", "/admin/access", "/dashboard", "/dashboard/audit"]],
  manager: ["manager-09@demo.frontrow.invalid", ["/dashboard", "/dashboard/audit", "/admin", "/bookings"]],
  customer: ["customer-07@demo.frontrow.invalid", ["/", "/films", "/bookings", "/account/profile", "/account/rewards",
    "/account/wishlist", "/account/notifications", "/help"]],
};

const browser = await launch();
const report = [];
for (const [role, [email, pages]] of Object.entries(ROLES)) {
  for (const [vp, viewport] of [["desk", { width: 1440, height: 900 }], ["phone", { width: 390, height: 844 }]]) {
    const ctx = await browser.newContext({ viewport });
    const page = await ctx.newPage();
    const bad = [];
    page.on("pageerror", (e) => bad.push(`pageerror: ${e.message}`));
    page.on("console", (m) => m.type() === "error" && bad.push(`console: ${m.text().slice(0, 160)}`));
    page.on("response", (r) => {
      const u = new URL(r.url());
      if (u.pathname.startsWith("/api/") && r.status() >= 400 && u.pathname !== "/api/auth/me") bad.push(`api ${r.status()} ${r.request().method()} ${u.pathname}`);
    });
    await page.goto(BASE + "/sign-in", { timeout: 120000 });
    const signed = await page.evaluate(async ([e, p]) => (await fetch("/api/auth/login", {
      method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ email: e, password: p }),
    })).status, [email, PASSWORD]);
    report.push(`${role}/${vp} sign-in: ${signed}`);
    for (const path of vp === "desk" ? pages : pages.slice(0, 2)) {
      bad.length = 0;
      const t0 = Date.now();
      await page.goto(BASE + path, { timeout: 120000 });
      await page.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => {});
      await page.waitForTimeout(800);
      const shot = `${role}-${vp}-${path.replace(/\//g, "_") || "_"}.png`;
      await page.screenshot({ path: OUT + shot, fullPage: true });
      const text = (await page.locator("main").innerText().catch(() => "")) || (await page.locator("body").innerText());
      const failCopy = text.split("\n").filter((l) => FAILURE.test(l)).slice(0, 3);
      const h1 = await page.locator("h1").first().textContent().catch(() => "(no h1)");
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      report.push(`  ${path} -> ${new URL(page.url()).pathname} | h1 "${(h1 ?? "").trim()}" | ${Date.now() - t0} ms` +
        `${overflow > 0 ? ` | SIDEWAYS ${overflow}px` : ""}${failCopy.length ? ` | COPY ${JSON.stringify(failCopy)}` : ""}` +
        `${bad.length ? ` | ${[...new Set(bad)].join("; ")}` : ""} | ${shot}`);
    }
    if (role !== "customer" && vp === "desk") {
      // owner 2026-11-30: the dashboard's numbers are the ones the public site shows. Per show: seats_sold on the
      // dashboard == seats the public seat map marks sold; the day's headline == the sum of its shows.
      const check = await page.evaluate(async () => {
        const j = async (u) => (await fetch(u, { credentials: "same-origin" })).json();
        const scope = await j("/api/reports/scope");
        const out = [];
        for (const day of [scope.today, new Date(Date.parse(scope.today) - 86400000).toISOString().slice(0, 10)]) {
          const dash = await j(`/api/reports/dashboard?period=day&date=${day}`);
          const shows = await j(`/api/reports/showtimes?period=day&date=${day}&limit=200`);
          const sum = shows.rows.reduce((a, r) => a + r.seats_sold, 0);
          const take = shows.rows.reduce((a, r) => a + r.takings_paise, 0);
          const sample = shows.rows.filter((_, i) => i % Math.max(1, Math.floor(shows.rows.length / 6)) === 0).slice(0, 6);
          const per = [];
          for (const r of sample) {
            const map = await j(`/api/showtimes/${r.showtime_id}/seatmap`);
            const sold = (map.seats ?? []).filter((s) => s.state === "sold").length;
            per.push(`${r.screen_name} ${r.starts_at.slice(11, 16)} ${r.title}: dashboard ${r.seats_sold}/${r.capacity}, seat map ${sold}${sold === r.seats_sold ? "" : " MISMATCH"}`);
          }
          out.push(`${day}: headline ${dash.seats_sold} sold of ${dash.capacity} (${dash.occupancy_pct}%), $${(dash.takings_paise / 100).toFixed(2)}, ${dash.shows} shows | rows sum ${sum} sold, $${(take / 100).toFixed(2)}, ${shows.total} shows${sum === dash.seats_sold && take === dash.takings_paise ? "" : " MISMATCH"}`, ...per.map((p) => "    " + p));
        }
        return out;
      }).catch((e) => [`numbers check failed: ${e.message}`]);
      report.push(`  numbers (${role}):`, ...check.map((l) => "  " + l));
    }
    await ctx.close();
  }
}
await browser.close();
fs.writeFileSync(OUT + "report.txt", report.join("\n") + "\n");
console.log(report.join("\n"));
