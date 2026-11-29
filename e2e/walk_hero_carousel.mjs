// The landing's featured carousel (owner 2026-11-30): stills, glide, peeks, swipe, neighbour click, progress dot.
// Run: FR_BASE=http://localhost:5173 node walk_hero_carousel.mjs  -> e2e/evidence/hero-carousel/
import fs from "node:fs";
import { BASE, launch } from "./lib.mjs";

const OUT = new URL("./evidence/hero-carousel/", import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1");
fs.mkdirSync(OUT, { recursive: true });
const browser = await launch();
const log = (...a) => console.log(...a);

for (const [name, viewport] of [["desk", { width: 1440, height: 900 }], ["phone", { width: 390, height: 844 }]]) {
  const ctx = await browser.newContext({ viewport, recordVideo: { dir: OUT + name, size: viewport } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const t0 = Date.now();
  await page.goto(BASE + "/");
  const hero = page.locator(".fr-hero");
  await hero.waitFor({ timeout: 120000 });
  await hero.scrollIntoViewIfNeeded();
  await page.locator(".fr-hero-slide[data-current] .fr-hero-still[data-ready]").waitFor({ timeout: 30000 }).catch(() => log(name, "no still on the first slide"));
  log(name, "hero with its still after", Date.now() - t0, "ms");
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}${name}-1-first.png` });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  log(name, "horizontal overflow px:", overflow);
  const title = () => page.locator(".fr-hero-slide[data-current] .fr-hero-title").textContent();
  log(name, "current:", await title());

  // Next: frames through the glide
  await page.getByRole("button", { name: "Next film" }).click();
  for (const ms of [120, 320, 900]) {
    await page.waitForTimeout(ms === 120 ? 120 : ms - (ms === 320 ? 120 : 320));
    await page.screenshot({ path: `${OUT}${name}-2-next-${ms}.png` });
  }
  log(name, "after Next:", await title());

  // a swipe to the left (a mouse drag sends the same pointer events)
  const b = await page.locator(".fr-hero-slides").boundingBox();
  const y = b.y + b.height / 2;
  await page.mouse.move(b.x + b.width * 0.6, y);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.35, y, { steps: 8 });
  await page.mouse.up();
  await page.waitForTimeout(900);
  log(name, "after swipe left:", await title(), "url", new URL(page.url()).pathname);
  await page.screenshot({ path: `${OUT}${name}-3-swiped.png` });

  if (name === "desk") {
    // a click on the left neighbour brings it to the centre
    await page.mouse.click(b.x + 40, y);
    await page.waitForTimeout(900);
    log(name, "after a click on the left peek:", await title(), "url", new URL(page.url()).pathname);
    // let it play on its own: move the pointer off it, wait one turn
    await page.mouse.move(5, 5);
    await page.waitForTimeout(3500);
    await page.screenshot({ path: `${OUT}${name}-4-dot-filling.png` });
    const before = await title();
    await page.waitForTimeout(4200);
    log(name, "autoplay:", before, "->", await title());
    await page.screenshot({ path: `${OUT}${name}-5-autoplayed.png` });
  }
  log(name, "page errors:", errors.length ? errors : "none");
  await ctx.close();
}
await browser.close();
