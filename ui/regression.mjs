import { fixture } from "./site/fixture.mjs";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const html = readFileSync("dist/panel.html", "utf8");
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || undefined,
  headless: true,
  args: ["--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-lcd-text", "--font-render-hinting=none"],
});
async function open(
  width = 424,
  height = 980,
  theme = "dark",
  scale = 1,
  setup = () => {},
) {
  const page = await browser.newPage({
    viewport: { width, height },
    deviceScaleFactor: scale,
    offline: true,
  });
  page.setDefaultTimeout(10000);
  page.on("pageerror", (e) => {
    console.error(e);
    process.exitCode = 1;
  });
  await page.evaluate(
    ({ src, theme }) => {
      const f = (window.f = eval("(" + src + ")")());
      addEventListener("message", (e) => {
        const { method, params, id } = e.data;
        if (!method || id == null) return;
        let result;
        if (method === "ui/initialize")
          result = {
            protocolVersion: params.protocolVersion,
            hostInfo: { name: "Review", version: "1" },
            hostCapabilities: { serverTools: {} },
            hostContext: { theme },
          };
        else if (method === "tools/call")
          result = {
            structuredContent: f.respond(params.name, params.arguments),
            content: [],
          };
        else return;
        e.source.postMessage({ jsonrpc: "2.0", id, result }, "*");
      });
      document.body.style.margin = "0";
    },
    { src: fixture.toString(), theme },
  );
  await page.evaluate(setup);
  await page.evaluate((html) => {
    const frame = document.createElement("iframe");
    frame.style = "width:100vw;height:100vh;display:block;border:0";
    frame.srcdoc = html;
    document.body.append(frame);
  }, html);
  const ui = page.frames()[1];
  await ui.waitForSelector(".cardhead");
  await ui.evaluate(() => document.fonts.ready);
  return { page, ui };
}
try {
  for (const theme of ["dark", "light"]) {
    for (const width of [320, 424]) {
      const { page, ui } = await open(width, 840, theme, 1, () => {
        Object.assign(f.data.jobs[1], { effort: "persistent", collaboration_mode: "plan" });
      });
      assert.equal(await ui.innerText(".mode-badge"), "Plan ∞");
      assert.equal(await ui.locator(".tick").count(), 6);
      await ui.click(".tick:nth-child(5)");
      await ui.click("#persistent");
      assert.equal(await ui.getAttribute("#persistent", "aria-pressed"), "true");
      assert.equal(await ui.innerText("#effort"), "persistent");
      assert.equal(await ui.locator(".tick:disabled").count(), 6);
      assert.equal(await page.evaluate(() => f.data.topics[0].effective_effort), "high");
      await ui.click("#applyConfig");
      await page.waitForFunction(() => f.data.topics[0].previous_effort === "max");
      await ui.waitForSelector("#persistent:enabled");
      assert.equal(await page.evaluate(() => f.data.topics[0].effective_effort), "persistent");
      assert(await ui.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll("#modelRow,.status,.cardhead,.tick,.mode-badge")].every(
          n => n.scrollWidth <= n.clientWidth + 1 && n.getBoundingClientRect().right <= innerWidth)),
        "P1 overflow at " + width);
      await ui.click("#persistent");
      assert.equal(await ui.innerText(".tick[aria-pressed=true]"), "max");
      await ui.click("#applyConfig");
      await page.waitForFunction(() => f.data.topics[0].effective_effort === "max");
      assert.equal(await ui.innerText(".mode-badge"), "Plan ∞");
      await ui.click("#model");
      await ui.fill(".finder input", "Mini");
      await page.keyboard.press("Enter");
      await ui.waitForSelector("#persistent", {state:"hidden"});
      assert.equal(await ui.locator(".tick:enabled").count(), 3);
      await ui.click(".steer");
      await ui.fill(".steer-dialog textarea", "保持只读");
      assert(await ui.evaluate(() => {
        const d = document.querySelector("dialog");
        return d.open && d.getBoundingClientRect().right <= innerWidth && d.scrollWidth <= d.clientWidth;
      }));
      await ui.click(".steer-dialog .done");
      await ui.waitForSelector(".tag:text('中途插话')");
      assert.equal(await page.evaluate(() => f.data.events.at(-1).body), "保持只读");
      assert.equal(await ui.locator(".live").count(), 1);
      await page.close();
      console.log("PASS P1", width, theme);
    }
    const { page, ui } = await open(424, 970, theme);
    assert.equal(await ui.locator("article.open").count(), 1);
    await page.setViewportSize({width:320,height:790});
    await page.evaluate(()=>{
      f.data.quota["5h"].used=99.8;
      f.data.quota["7d"].used=100;
      f.data.quota.observed=Date.now()/1000-134;
    });
    await ui.waitForFunction(()=>document.querySelector(".q b").textContent==="0.2%");
    assert.deepEqual(await ui.locator(".q em").allTextContents(),["偏低","用尽"]);
    assert.match(await ui.innerText("#qerr"),/距今 2 分钟/);
    assert(await ui.evaluate(()=>[...document.querySelectorAll(".q,.q small,.tick")].every(n=>n.scrollWidth<=n.clientWidth+1)));
    await ui.click(".tick-labels button:last-child");
    await ui.evaluate(()=>{
      Object.defineProperty(document,"hidden",{configurable:true,value:true});
      document.dispatchEvent(new Event("visibilitychange"));
    });
    const paused=await page.evaluate(()=>{
      f.data.quota={};
      f.add("b","delta","\\n\\nresume-marker");
      return f.polls;
    });
    await page.waitForTimeout(1450);
    assert.equal(await page.evaluate(()=>f.polls),paused);
    await ui.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event("visibilitychange"))});
    await ui.waitForFunction(()=>document.querySelector(".q small").textContent==="暂未获取");
    assert.equal(await ui.innerText("#effort"),"ultra");
    assert.equal(await ui.locator("article").count(),4);
    assert.equal((await ui.innerText(".live .md")).split("resume-marker").length,2);
    await ui.click(".tick-labels button:nth-child(3)");
    const wait = async () => {
      const before = await page.evaluate(() => f.polls);
      await page.waitForFunction((n) => f.polls > n, before);
      await page.waitForTimeout(60);
    };
    for (const width of [320, 360, 390, 424, 600]) {
      await page.setViewportSize({ width, height: 620 });
      // Keep D1 branding, D2 input and the avatar rail in the live, narrow sidebar.
      assert.equal(await ui.locator(".insignia .fold").count(), 1);
      assert(await ui.evaluate(() => [...document.querySelectorAll(".feed article")].every(a => {
        const icon = a.querySelector(".avatar").getBoundingClientRect();
        const card = a.getBoundingClientRect();
        const spine = getComputedStyle(a, "::before");
        return icon.left >= 0 && icon.right < card.left && (!a.nextElementSibling ||
          Math.abs(card.x + parseFloat(spine.left) - icon.x - icon.width / 2) < 1);
      })));
      assert(await ui.evaluate(() => [...document.querySelectorAll(".cardhead")].every(head => {
        const [day, time] = head.querySelectorAll(".when span");
        return day.getBoundingClientRect().top === time.getBoundingClientRect().top &&
          head.scrollWidth <= head.clientWidth + 1;
      })), "timestamp wrapped or header overflowed at " + width);
      const labels = ui.locator(".tick-labels");
      const box = await labels.boundingBox();
      const x = i => box.x + box.width * (i + 0.5) / 6;
      const y = box.y + 12;
      const efforts = ["low", "medium", "high", "xhigh", "max", "ultra"];
      await page.mouse.move(x(0), y);
      await page.mouse.down();
      for (const [index, level] of efforts.entries()) {
        await page.mouse.move(x(index), y, { steps: 4 });
        await ui.waitForFunction(level=>document.querySelector("#effort").textContent===level,level);
        assert.equal(await ui.innerText("#effort"), level);
        assert.equal(await ui.getAttribute("#effortSlider", "aria-valuetext"), level);
        assert.equal(await ui.innerText(".tick[aria-pressed=true]"), level);
        assert(await ui.evaluate(() => document.body.scrollWidth <= innerWidth));
      }
      await page.mouse.up();
      await page.keyboard.press("ArrowLeft");
      assert.equal(await ui.innerText("#effort"), "max");
      if (width === 320) {
        await wait();
        assert.equal(await ui.innerText("#effort"), "max");
        assert.equal(await page.evaluate(() => f.data.topics[0].effective_effort), "high");
      }
      await ui.click(".tick:nth-child(3)");
      assert.equal(await ui.innerText("#effort"), "high");

      for (const id of ["topic", "model"]) {
        await ui.click("#" + id);
        await ui.waitForSelector(".menu.shown");
        await page.waitForTimeout(235);
        const r = await ui.locator(".menu").boundingBox();
        assert(
          r.x >= 0 &&
            r.y >= 0 &&
            r.x + r.width <= width &&
            r.y + r.height <= 620,
          JSON.stringify(r),
        );
        await page.keyboard.press("Escape");
        assert.equal(await ui.evaluate(() => document.activeElement.id), id);
      }
    }
    await page.setViewportSize({ width: 424, height: 980 });
    await ui.click("#model");
    await ui.fill(".finder input", "Mini");
    await wait();
    assert.equal(await ui.locator(".finder input").inputValue(), "Mini");
    await page.keyboard.press("Enter");
    await wait();
    assert.equal(await ui.locator("#model").innerText(), "gpt-6-mini");
    assert(await ui.locator("#applyConfig.dirty").isVisible());
    assert.equal(await ui.locator(".tick:disabled").count(), 3);
    await ui.click("#applyConfig");
    await ui.waitForSelector(".toast");
    await ui.click(".toast button");
    assert(await ui.isDisabled("#applyConfig"));
    await ui.click(".live .toggle");
    await wait();
    assert.equal(await ui.locator("article.open").count(), 0);
    await ui.click(".live .toggle");
    await ui.waitForSelector("pre");
    await ui.evaluate(() => {
      window.saved = document.querySelector(".copy");
      Object.defineProperty(navigator, "clipboard", {
        value: { writeText: async (s) => (window.clip = s) },
      });
    });
    await ui.click(".copy");
    await page.evaluate(() => f.add("b", "delta", "\n\n**verified**"));
    await wait();
    assert(
      await ui.evaluate(
        () =>
          saved === document.querySelector(".copy") &&
          saved.classList.contains("copied") &&
          clip.includes("assert"),
      ),
    );
    await ui.evaluate(() => {
      const range = document.createRange();
      range.selectNodeContents(document.querySelector(".live h3"));
      getSelection().removeAllRanges();
      getSelection().addRange(range);
    });
    await page.evaluate(() =>
      f.add("b", "delta", "\n\n<img src=x onerror=alert(1)>"),
    );
    await wait();
    await ui.hover("#deck", { position: { x: 16, y: 14 } });
    assert(await ui.evaluate(() => {
      const reply = document.querySelector(".live");
      return getSelection().toString().length > 3 && getComputedStyle(reply).transform === "none" &&
        getComputedStyle(reply.querySelector(".md")).transform === "none" &&
        document.documentElement.scrollWidth <= innerWidth;
    }), "motion must not transform, overflow or clear selected text");
    await ui.evaluate(() => getSelection().removeAllRanges());
    await wait();
    assert.equal(await ui.locator(".feed img").count(), 0);
    assert((await ui.innerText(".live .md")).includes("<img"));
    await ui.click(".stop");
    await wait();
    assert.equal(await ui.locator(".wave.hot,.live,.hot").count(), 0);
    await ui.click("#refresh");
    await ui.click("#refresh");
    assert.equal(await ui.locator(".toast").count(), 2);
    await ui.locator(".toast").first().hover();
    await page.waitForTimeout(5000);
    assert.equal(await ui.locator(".toast").count(), 1);
    await ui.click(".recovery summary");
    await ui.waitForSelector(".recovery pre");
    assert.match(await ui.innerText(".recovery"),/勿重复投递/);
    await ui.click("#renameTopic");
    await ui.fill("#renameInput", "Revision");
    await wait();
    assert.equal(await ui.inputValue("#renameInput"), "Revision");
    await ui.click("#saveRename");
    await wait();
    assert.equal(await ui.innerText("#topic"), "Revision");
    await ui.click("#manage");
    await ui.locator(".manage-menu .opt").last().click();
    await ui.waitForSelector(".confirm-menu");
    await page.keyboard.press("Escape");
    await ui.click("#wakeTab");
    assert(await ui.isHidden("#deck"));
    await ui.click("#recent");
    await page.keyboard.press("Escape");
    await ui.click("#reserve");
    await wait();
    await ui.waitForSelector(".queue");
    await ui.click(".queue .btns button:last-child");
    await wait();
    assert.equal(await ui.locator(".queue").count(), 0);
    await ui.click("#chatTab");
    assert(await ui.isVisible("#deck"));
    await ui.click("#topic");
    await ui.locator(".choices button").nth(1).click();
    await wait();
    assert.equal(await ui.locator("article").count(), 0);
    console.log("PASS panel", theme);
    await page.close();
  }
} finally {
  await browser.close();
}
