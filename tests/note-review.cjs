const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage({ viewport: { width: 430, height: 860 } });
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("http://127.0.0.1:8000/#notes");

    // 1. Save Recording 1 (team assignments) then Recording 2 (reassignment + postponement)
    //    and verify cross-note update tracking.
    await page.evaluate(() => {
      const segs = [1, 2, 3].map((id) => ({ id, text: "", start_ms: id * 1000 }));
      const rec1 = structured({
        notes: [{ title: "Project team", text: "Deepraj, Shreyansh and Nikhil are working on Wingman.", line_ids: [1], status: "Confirmed" }],
        actions: [
          { text: "handle back-end development", owner: "Deepraj", deadline: null, line_ids: [2], status: "Confirmed" },
          { text: "complete the hardware prototype", owner: "Nikhil", deadline: "Friday", line_ids: [3], status: "Confirmed" },
        ],
        schedule: [{ text: "Nikhil · complete the hardware prototype", when: "Friday", line_ids: [3], status: "Confirmed" }],
      }, segs);
      saveNote(noteTitle(rec1), rec1, "Local Qwen3-ASR 1.7B");

      const rec2 = structured({
        notes: [{ title: "Reassignment", text: "Nikhil takes over the back end (Deepraj is busy with his exam)", line_ids: [1], status: "Confirmed", reassigned_from: "Deepraj", reassigned_to: "Nikhil" }],
        actions: [{ text: "handle the back end", owner: "Nikhil", deadline: null, line_ids: [1], status: "Confirmed" }],
        schedule: [{ text: "Hardware prototype", when: "Postponed until next Wednesday", line_ids: [2], status: "Confirmed" }],
      }, segs);
      saveNote(noteTitle(rec2), rec2, "Local Qwen3-ASR 1.7B");
    });
    const rec2Text = await page.locator("#saved .panel[open]").first().innerText();
    assert.match(rec2Text, /Updated from earlier recording/);
    assert.match(rec2Text, /Deepraj → Nikhil/);
    assert.match(rec2Text, /Postponed until next Wednesday/);

    // 2. Save a financial + 19-minute review draft and exercise typed/voice-command edits + confirm.
    await page.evaluate(() => {
      const segs = [1, 2].map((id) => ({ id, text: "", start_ms: id * 1000 }));
      const fin = structured({
        notes: [
          { title: "Final budget", text: "₹62,500 (initially ₹75,000)", line_ids: [1], uncertain: true, financial: true, status: "Review", reason: "Verify amount." },
          { title: "Remaining allocation", text: "marketing · ₹12,500 remaining", line_ids: [1], uncertain: true, financial: true, status: "Review", reason: "Verify amount." },
        ],
        actions: [
          { text: "prepare presentation · 19 minutes before 11:00 AM", owner: null, deadline: "10:41 AM", line_ids: [2], uncertain: true, status: "Review", reason: "Check 19 vs 90 minutes." },
        ],
      }, segs);
      saveNote(noteTitle(fin), fin, "Local Qwen3-ASR 1.7B");
    });
    const panel = page.locator("#saved .panel[open]").first();
    assert.match(await panel.innerText(), /Review financial details before finalizing/);
    assert.match(await panel.innerText(), /Financials/);

    await panel.locator('input[name="command"]').fill("change marketing to 15000");
    await panel.locator('form.review-cmd button[type="submit"]').click();
    await page.waitForFunction(() => Recorder.notes()[0].items[1].text.includes("₹15,000"));

    await panel.locator('input[name="command"]').fill("change 19 minutes to 90 minutes");
    await panel.locator('form.review-cmd button[type="submit"]').click();
    await page.waitForFunction(() => Recorder.notes()[0].items[2].detail === "9:30 AM");

    await panel.locator('input[name="command"]').fill("confirm");
    await panel.locator('form.review-cmd button[type="submit"]').click();
    await page.waitForFunction(() => !Recorder.notes()[0].draft && Recorder.notes()[0].items.every((i) => !i.uncertain));

    await page.reload();
    const afterReload = await page.evaluate(() => Recorder.notes()[0]);
    assert.equal(afterReload.draft, false);
    assert.equal(afterReload.items[1].text, "marketing · ₹15,000 remaining");
    assert.equal(afterReload.items[2].detail, "9:30 AM");
    assert.deepEqual(errors, []);
    console.log("Financial draft review, cross-note updates, command edits, deadline recalculation and confirm passed.");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
