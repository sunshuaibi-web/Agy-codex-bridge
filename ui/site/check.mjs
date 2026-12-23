import { createRequire } from "node:module";
import assert from "node:assert/strict";
const { chromium } = createRequire(import.meta.url)("playwright");
const browser = await chromium.launch({executablePath:process.env.CHROME_PATH || undefined});
try {
  for (const width of [320,390,768,1024,1280]) {
    for (const theme of ["light","dark"]) {
      const page=await browser.newPage({
        viewport:{width,height:width<800?844:800},offline:true,
        reducedMotion:"reduce",colorScheme:theme
      });
      page.setDefaultTimeout(4000);
      const errors=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("request",r=>{if (/^https?:/.test(r.url())) errors.push(r.url());});
      await page.goto(new URL("../../docs/index.html",import.meta.url).href);
      await page.waitForSelector("iframe[data-ready=yes]");
      const ui=page.frames()[1];
      await ui.evaluate(()=>document.fonts.ready);
      for(const lang of ["en","zh-CN"]) {
        await page.evaluate(()=>document.fonts.ready);
        assert.equal(await page.getAttribute("html","lang"),lang);
        assert.equal(await page.getAttribute("body","data-theme"),theme);
        assert.equal(await ui.getAttribute("html","data-theme"),theme);
        await page.waitForTimeout(150);
        const metrics=await page.evaluate(()=>{
          const sheet=document.querySelector("iframe"), panel=sheet.contentDocument;
          const frames=[...document.querySelectorAll(".moments button")].map(b=>b.getBoundingClientRect());
          return {width:document.body.scrollWidth, panelWidth:panel.body.scrollWidth,
            space:sheet.clientWidth, bottom:sheet.getBoundingClientRect().bottom+scrollY,
            overlap:frames.some((b,i)=>i && b.left<frames[i-1].right-1),
            clip:panel.body.scrollHeight-sheet.clientHeight};
        });
        assert(metrics.width<=width && metrics.panelWidth<=metrics.space+1 &&
          !metrics.overlap && metrics.clip<=2 && (width!==1280 || metrics.bottom<=800),
          JSON.stringify({width,lang,metrics}));
        await page.click("#lang");
      }
      await page.click("#beat");
      assert.match(await page.innerText("#remaining"),/05:00/);
      await page.click("#beat");
      assert.match(await page.innerText("#remaining"),/00:00/);
      await page.click('[data-act="ask"]');
      assert.equal(await ui.locator("article.ag.open").count(),1);
      await page.click('[data-act="level"]');
      assert.equal(await ui.innerText("#effort"),"xhigh");
      await ui.click("#applyConfig");
      await ui.waitForSelector(".toast");
      await page.click('[data-act="reply"]');
      assert.match(await ui.innerText("article.cx.open .tag"),/high/);
      await page.click("#theme");
      assert.notEqual(await ui.getAttribute("html","data-theme"),theme);
      assert.deepEqual(errors,[]);
      console.log("PASS",width,theme);
      await page.close();
    }
  }
} finally { await browser.close(); }
