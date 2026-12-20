// Run with serve_web.py, or set WINGMAN_URL and WINGMAN_PAIR_FILE for the deployed app.
const { chromium } = require("playwright-core");
const fs = require("node:fs");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const p = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [],
      payloads = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (r.url().endsWith("/api/agent") && r.method() === "POST") payloads.push(r.postDataJSON());
    });
    const url = process.env.WINGMAN_URL || "http://127.0.0.1:8000/";
    p.setDefaultTimeout(9000);
    if (process.env.WINGMAN_PAIR_FILE)
      await p.context().grantPermissions(["local-network-access"], { origin: new URL(url).origin });
    await p.goto(url + "#assistant");
    if (process.env.WINGMAN_PAIR_FILE) {
      await p.click("#settings");
      await p.click("[data-action=mac]");
      await p.fill("[name=code]", fs.readFileSync(process.env.WINGMAN_PAIR_FILE, "utf8").trim());
      await p.click("#wm-form button[type=submit]");
    }
    await p.waitForFunction(() => window.Recorder?.agentReady);
    await p.evaluate(() => {
      Recorder.saveNote("Studio", [
        { kind: "Decisions", text: "The studio budget is ₹60,000." },
        { kind: "Notes", text: "Rejected ₹40,000", uncertain: true },
      ]);
      Recorder.saveNote("Unrelated", [{ kind: "Notes", text: "Secret project" }]);
    });
    const select = async () => {
      await p.click("[data-wa=sources]");
      await p.selectOption("#agent-scope select", await p.evaluate(() => Recorder.notes()[1].id));
      await p.click("#agent-scope button");
    };
    await select();
    const ask = async (q) => {
      const count = await p.locator(".wa-turn").count();
      await p.fill("#wa-question", q);
      await p.press("#wa-question", "Enter");
      await p.waitForFunction(
        (n) => document.querySelectorAll(".wa-turn").length > n && !WingAgent.busy,
        count,
      );
      return p.locator(".wa-turn").last().innerText();
    };
    assert.match(await ask("What is the studio budget?"), /60,000/);
    assert.equal(payloads[0].sources.length, 1);
    assert(!JSON.stringify(payloads).match(/40,000|Secret project/));
    assert.match(await ask("Draft a follow-up about that"), /60,000/);
    assert.equal(payloads[1].context.length, 1);
    await p.click("[data-wa=edit]");
    await p.fill("#wa-edit", "Revised draft");
    await p.click("[data-wa=save]");
    await p.evaluate(() => {
      const rows = Recorder.loadNotes();
      rows[1].items[0].text = "The studio budget is ₹52,000.";
      localStorage.setItem("wingman.saved-recording-notes", JSON.stringify(rows));
    });
    await p.click("[data-wa=download]");
    await p.waitForFunction(() => document.getElementById("toasts").textContent.includes("changed"));
    assert.match(await ask("What about that?"), /source changed/);
    assert.match(await ask("What is the studio budget?"), /52,000/);
    assert.match(await ask("Draft an email about that"), /Who should receive/);
    assert.match(await ask("rahul@example.com"), /Hi,.*52,000/s);
    await p.click("[data-wa=new]");
    assert.equal(await p.evaluate(() => WingAgent.active), false);
    await p.click("[data-wa=sources]");
    await p.selectOption("#agent-scope select", "files");
    await p.setInputFiles("#agent-files input", {
      name: "memo.eml",
      mimeType: "message/rfc822",
      buffer: Buffer.from(
        "From: Mira <mira@example.org>\nDate: Fri, 11 Dec 2020 12:00:00 +0530\nSubject: Gamma\n\nLaunch confirmed for Monday.",
      ),
    });
    await p.click("#agent-scope button");
    await p.waitForFunction(() => WingAgent.active);
    assert.match(await ask("Summarize emails from Mira"), /Monday/);
    assert(!(await p.evaluate(() => JSON.stringify(localStorage).includes("Launch confirmed"))));
    assert.match(await ask("Focus for 45 minutes"), /45 minutes/);
    await p.click("[data-wa=new]");
    assert.match(await ask("Remember that the robotics lab opens at noon."), /Note saved/);
    await p.click("[data-wa=openNote]");
    await p.locator('#saved details[open] [aria-label="Ask about this note"]').first().click();
    await p.click("#agent-scope button");
    assert.match(await ask("Summarize this"), /robotics lab/);
    await p.waitForSelector("[data-wa=sources]");
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await p.click("[data-wa=new]");
    await ask("Remember that the supplier quoted ₹52,000. Our approved budget is still ₹45,000.");
    await p.click("[data-wa=openNote]");
    await p.locator('#saved details[open] [aria-label="Ask about this note"]').first().click();
    await p.click("#agent-scope button");
    assert.match(await ask("Compare the quote and budget"), /7,000 above budget/);
    await p.click("[data-wa=new]");
    await p.evaluate(() => Assistant.draftNote(Recorder.notes()[0], "Mira", "Review the quote."));
    await p.click("[data-wa=propose]");
    await p.click("[data-wa=allow]");
    await p.evaluate(() => {
      const notes = Recorder.loadNotes();
      notes.shift();
      localStorage.setItem("wingman.saved-recording-notes", JSON.stringify(notes));
    });
    await p.click("[data-wa=approve]");
    assert.match(await p.locator(".wa-turn").last().innerText(), /Source changed/);
    assert.deepEqual(errors, []);
    console.log("Agent scope, follow-up, draft invalidation, email and focus passed.");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
