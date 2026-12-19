const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");

(async () => {
  const browser = await chromium.launch({channel:"chrome"});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    await page.goto("http://127.0.0.1:8000/#notes");
    const terms = () => page.evaluate(() => WM.get("vocabulary", []));
    async function edit(before, after, fail = false) {
      await page.evaluate(detail => {
        saveNote("Meeting", [{kind:"Action items", text:"Review plans", source:"00:02",
          uncertain:true, detail}], "Local speech");
      }, before);
      await page.locator('#saved .panel[open] button[aria-label="Review item"]').first().click();
      await page.fill("#wm-form input[name=detail]", after);
      if (fail) await page.evaluate(() => {
        window.originalStore = Storage.prototype.setItem;
        Storage.prototype.setItem = function (key, ...rest) {
          if (key === "wingman.saved-recording-notes") throw Error("quota");
          return window.originalStore.call(this, key, ...rest);
        };
      });
      await page.click("#wm-form button[type=submit]");
      if (fail) await page.evaluate(() => Storage.prototype.setItem = window.originalStore);
    }
    await edit("Rahul · Monday", "Priya · Monday");
    await edit("Sarma · Monday", "Sharma · Tuesday");
    await edit("Nick Hill · Monday", "Nikhil · Monday", true);
    assert.deepEqual(await terms(), []);
    await page.evaluate(() => WM.set("learnTerms", false));
    await edit("Nick Hill · Monday", "Nikhil · Monday");
    assert.deepEqual(await terms(), []);
    await page.evaluate(() => WM.set("learnTerms", true));
    await edit("Nick Hill · Monday", "Nikhil · Monday");
    await page.reload();
    assert.deepEqual(await terms(), [["Nick Hill","Nikhil","auto"]]);
    console.log("Saved task spelling, changed assignments, opt-out and failed writes passed.");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
