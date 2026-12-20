// Same local server and Chrome setup as frontend.cjs. No microphone needed.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 320, height: 690 } });
    await page.clock.install();
    await page.goto("http://127.0.0.1:8000/#record");
    await page.evaluate(() => {
      const notes = Recorder.notes();
      notes.push({
        id: 11,
        title: "Studio meeting",
        created: Date.now(),
        items: [{ kind: "Decisions", text: "Studio budget is ₹90,000 with 5% off." }],
      });
      WM.set("memory", [
        {
          id: "actual",
          current: [
            {
              kind: "Fact",
              title: "Travel budget",
              text: "₹43,000",
              labels: [],
              links: [],
              sources: [{ name: "Finance memo" }],
              at: Date.now(),
            },
          ],
          past: [],
        },
      ]);
      document.getElementById("live-words").hidden = false;
    });
    const update = (text, final = true) =>
      page.evaluate(([text, final]) => WingLive.update(text, final), [text, final]);
    const cue = page.locator("#live-cue");
    const quiet = async () => assert.equal(await cue.count(), 0);
    const tap = () => cue.locator("button").evaluate((el) => el.click());
    const ask = "What was the studio budget?";
    await page.evaluate(() => {
      Recorder.notes()[0].items.push({ kind: "Schedule", text: "Prototype deadline is Friday at 4 PM." });
    });
    await update("When is the prototype deadline? I forgot.");
    await tap();
    assert.match(await cue.textContent(), /Friday at 4 PM.*Studio meeting/);
    await page.evaluate(() => Recorder.notes()[0].items.pop());
    await update("स्टूडियो का बजट कितना था");
    await page.clock.runFor(1800);
    await tap();
    assert.match(await cue.textContent(), /90,000.*Studio meeting/);
    await update("९० हज़ार रुपये");
    await quiet();
    await update("Studio ka budget kitna tha? 60 hazaar");
    await tap();
    assert.match(await cue.textContent(), /Correction.*90,000/);
    await update("Good morning!");
    await quiet();
    await update("What was the travel", false);
    await page.clock.runFor(1800);
    await quiet();
    await update(ask);
    await quiet();
    await page.clock.runFor(1600);
    assert.equal(await cue.textContent(), "Show cue");
    await update("", false);
    await quiet();
    await update("60,000", false);
    await update("60,000 with 5% off");
    await tap();
    assert.match(await cue.textContent(), /Correction.*₹90,000.*Studio meeting/);
    await update(ask + " I think 90,000.");
    await quiet();
    await update("What was the studio budget, actually what was the travel budget? Um");
    await tap();
    assert.match(await cue.textContent(), /₹43,000.*Finance memo/);
    await page.clock.runFor(15001);
    await quiet();
    await update(ask + " Um");
    await page.evaluate(() => (Recorder.notes()[0].items[0].text = "Studio budget is ₹60,000."));
    await tap();
    await quiet();
    await page.evaluate(() =>
      Recorder.notes()[0].items.push({ kind: "Notes", text: "Studio budget is ₹70,000." }),
    );
    await update(ask + " Um");
    await quiet();
    await page.evaluate(() => {
      const items = Recorder.notes()[0].items;
      items.pop();
      items[0].uncertain = true;
    });
    await update(ask + " Uh");
    await quiet();
    const travel = "What is the travel budget? Uh";
    await update(travel);
    await page.evaluate(() => {
      const records = WM.get("memory");
      records[0].current.push({ ...records[0].current[0], text: "₹500" });
      WM.set("memory", records);
    });
    await tap();
    await quiet();
    await update(travel);
    await quiet();
    await page.evaluate(() => {
      Recorder.notes()[0].items[0].uncertain = false;
      WM.prefs().private = true;
    });
    await update(ask + " Um");
    await quiet();
    await page.evaluate(() => {
      WM.prefs().private = false;
      WM.prefs().focusUntil = Date.now() + 3000;
    });
    await update(ask + " Um");
    await quiet();
    await page.clock.runFor(3100);
    await update(ask + " Um");
    await page.evaluate(() => Recorder.notes()[0].items.pop());
    await tap();
    await quiet();
    await page.evaluate(() =>
      Recorder.notes()[0].items.push({ kind: "Notes", text: "Studio budget is ₹70,000." }),
    );
    await update(ask + " Um");
    await page.clock.setFixedTime(new Date(await page.evaluate(() => Date.now() + 16000)));
    await tap();
    await quiet();
    await update(ask);
    await page.evaluate(() => WingLive.clear());
    await page.clock.runFor(2000);
    await quiet();
    console.log("Live co-pilot PASS");
  } finally {
    await browser.close();
  }
})();
