import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

import assert from "node:assert/strict";

const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || undefined,
  headless: true,
  args: ["--disable-lcd-text", "--font-render-hinting=none"],
});
try {
  const { pathToFileURL } = await import("node:url");
  for (const width of [1280, 390, 768, 320]) {
    for (const theme of ["dark", "light"]) {
      const p = await browser.newPage({
        viewport: { width, height: width === 1280 ? 800 : 844 },
        colorScheme: theme,
        reducedMotion: width === 320 ? "reduce" : "no-preference",
        deviceScaleFactor: width === 320 || width === 768 ? 1 : 2,
        offline: true,
      });
      p.setDefaultTimeout(3500);
      p.on("pageerror", (e) => {
        console.error(e);
        process.exitCode = 1;
      });
      await p.goto(pathToFileURL("../docs/index.html").href);
      await p.evaluate(() => document.fonts.ready);
      await p.waitForTimeout(430);
      assert(
        await p.evaluate(
          () =>
            document.body.scrollWidth <= innerWidth &&
            [
              ...document.querySelectorAll(
                ".panel,.step,.track,.terminal,.feature,.actions,.tabs",
              ),
            ].every((x) => x.scrollWidth <= x.clientWidth + 1),
        ),
      );
      for (const tab of ["#chatTab", "#wakeTab"]) {
        await p.click(tab);
        await p.click(".play");
        await p.waitForSelector(".panel .effort-menu.shown .step[aria-checked=true]");
        assert(await p.isVisible("#chat"));
        await p.keyboard.press("Escape");
        assert.equal(await p.evaluate(() => document.activeElement.id), "effort");
      }
      for (const n of await p.locator(".network button").all()) {
        await n.click();
        assert.equal(await n.getAttribute("aria-pressed"), "true");
      }
      await p.click(".sim button");
      assert((await p.innerText(".timer")).includes("300"));
      await p.click(".sample summary");
      await p.click(".terminal .tabs button:nth-of-type(2)");
      assert((await p.innerText(".terminal pre")).includes("AGENTS"));
      await p.click(".theme");
      await p.close();
    }
  }
  console.log("PASS Pages");
} finally {
  await browser.close();
}
