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
    // Cross-line budget, repeated task summaries and a bare deadline.
    await page.evaluate(() => {
      const common = {uncertain:true, source:"00:00, 00:07", detail:""};
      const note = (text, props = {}) => ({...common, kind:"Notes", text, ...props});
      const task = (text, detail) => ({...common, kind:"Action items", text, detail});
      const items = organizeRecording([
        note("Yesterday, Rina and I discussed the atlas prototype."),
        note("We decided to increase the budget to sixty.", {financial:true, source:"00:04"}),
        note("We decided to increase the budget to 60,000 rupees.", {financial:true}),
        note("I will finish the document by Friday"),
        task("Finish document", "I (speaker) · Friday"),
        task("Handle drawings", "Mira"),
        task("Increase atlas prototype budget to 60,000 rupees", "Mixed / unclear"),
        {...common, kind:"Schedule", text:"Friday", detail:"Friday"},
        {...common, kind:"Suggested transcript fixes", source:"00:07",
         text:"“Thousand rupees. I will finish the document by Friday and Myra will handle drawings.” → “60,000 rupees”"},
      ]);
      const checks = voiceAudit([
        {speaker:"Speaker 1", start_ms:0, voice_check:"possible", text:"not stored", profile:"private"},
        {speaker:"Speaker 2", start_ms:5000, voice_check:"no_match"},
        {speaker:"Mixed / unclear", start_ms:8000, voice_check:"unclear"},
      ]);
      saveNote(noteTitle(items), items, "Local speech", Date.now(), "", checks);
    });
    await page.reload();
    const cleaned = await page.evaluate(() => Recorder.notes()[0]);
    assert.equal(cleaned.draft, true);
    assert.equal(cleaned.items.length, 4);
    assert.equal(cleaned.title, "Atlas Prototype Planning");
    assert.equal(cleaned.items.filter(i => i.financial).length, 1);
    assert.equal(cleaned.items[2].detail, "I (speaker) · Friday");
    assert.match(cleaned.items[3].reason, /Myra.*Mira.*Rina/);
    assert.deepEqual(cleaned.voiceChecks, ["00:00 · Speaker 1 · Possibly you",
      "00:05 · Speaker 2 · No confident match", "00:08 · Unclear · Skipped · unclear speaker"]);
    assert(!JSON.stringify(cleaned).includes("not stored"));
    assert.equal(await page.evaluate(() => organizeRecording([
      {kind:"Notes", text:"I will handle design", source:"00:01"},
      {kind:"Action items", text:"Handle design", detail:"I (speaker)", source:"00:04"},
    ]).length), 2);
    const repeat = await page.evaluate(() => {
      const note = (text, source = "00:04") => ({text, kind:"Notes", source, uncertain:true, detail:""});
      const fix = (a,b,src) => ({...note("“"+a+"” → “"+b+"”",src),kind:"Suggested transcript fixes"});
      const input = [
        {...note("We discussed to increase the budget to ₹40,000"),financial:true},
        {...note("Increase budget to ₹40,000"),financial:true},
        note("Rohan and Speaker 1 discussed the atlas prototype","00:01"),
        note("Finish testing by Tuesday"),
        {...note("Speaker 1 will finish testing by Tuesday"),kind:"Action items",detail:"Speaker 1 · Tuesday"},
        {...note("Rohit will handle design"),kind:"Action items",detail:"Rohit"},
        fix("Rohan and I discussed Atlas.", "Rohit and I discussed Atlas.", "00:01"),
        fix("Rohan will handle design.", "Rohit will handle design.", "00:04"),
      ];
      const single = organizeRecording(structuredClone(input.slice(0,-1)));
      const conflict = structuredClone(input);
      conflict[1].text = "Increase budget to ₹41,000";
      const items = organizeRecording(input);
      saveNote(noteTitle(items), items, "Speech rules", Date.now(), "", voiceAudit([
        {start_ms:1000,speaker:"Speaker 1",voice_check:"possible",voice_group:1},
        {start_ms:4000,speaker:"Speaker 1",voice_check:"possible",voice_group:1},
      ]));
      return {items, single, conflict:organizeRecording(conflict)};
    });
    assert.equal(repeat.items.length, 4);
    assert.match(repeat.items[0].text, /^Discussed/);
    assert.equal(repeat.items[2].text, "Finish testing");
    assert.equal(repeat.items[2].detail, "Speaker 1 · Tuesday");
    assert.equal(repeat.conflict.filter(i => i.financial).length, 2);
    assert(!repeat.single.some(i => i.nameChoice));
    assert.equal(repeat.items[1].nameChoice.suggested, "Rohit");
    const top = page.locator("#saved .panel").first();
    assert.match(await top.innerText(), /Voice review · 1 possible match/);
    await top.getByRole("button", {name:"Use Rohit here"}).click();
    const amended = await page.evaluate(() => Recorder.notes()[0]);
    assert(amended.draft && amended.items[1].uncertain);
    assert.match(amended.items[1].text, /^Rohit and Speaker 1/);
    assert.deepEqual(errors, []);
    console.log("Financial draft review, cross-note updates, command edits, deadline recalculation and confirm passed.");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
