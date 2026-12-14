const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({ channel: "chrome", headless: true });
  const p = await b.newPage({ viewport: { width: 390, height: 844 } });
  let errors = [];
  p.on("pageerror", (e) => {
    errors.push(e.message);
    console.log(e.message);
  });
  p.setDefaultTimeout(4500);
  const click = (s) => p.locator(s).first().click(),
    txt = async (s) => await p.locator(s).innerText(),
    check = async (s, t) => assert((await txt(s)).includes(t), s + " should include " + t),
    goto = async (name) => {
      await p.goto("http://127.0.0.1:8000/#" + name);
      await p.waitForSelector("#" + name + ":visible");
    };
  try {
    await goto("record");
    await click("#settings");
    await click("#sheet [data-action=demo]");
    await click("#sheet [data-action=examples]");
    await click("#create-sample");
    await p.waitForSelector("#saved .panel[open]");
    await check("#saved", "₹45,000");

    await click('button[aria-label="Remind me"]');
    await click("#wm-form button[type=submit]");
    await p.waitForSelector("#reminders .deadline");
    await click("[data-plan=snooze]");
    await click("[data-plan=done]");
    await click("[data-plan=filter][data-id=Completed]");
    await check("#reminders", "Send the updated");
    await click("#settings");
    await click("#sheet [data-action=demo]");
    await click("[data-action=try-deadline]");
    await click("[data-plan=extension]");
    await p.waitForSelector(".wa-preview");
    await check(".wa-preview", "Extension");
    await click("[data-wa=propose]");
    await click("[data-wa=allow]");
    await click("[data-wa=approve]");
    await check("#assistant", "simulation complete");
    await goto("activity");
    await check("#activity", "Completed");
    await click(".wa-task");
    await check("#sheet", "Timeline");
    await click("button[data-close]");
    await goto("memory");

    for (let price of [45000, 60000, 60000]) {
      await p.getByRole("button", { name: "Add memory" }).first().click();
      await p.fill("#v-form input[name=title]", "Prototype budget");
      await p.fill("#v-form textarea", "₹" + price);
      await click("#v-form button[type=submit]");
    }
    await p.getByText("Prototype budget", { exact: true }).first().click();
    await check("#sheet", "Recall paused");
    await click("[data-vault=choose]");
    await goto("copilot");
    await click("#v-run");
    await click("[data-vault=show]");
    await check("#v-status", "₹90,000");
    await goto("record");
    await click("#private-toggle");
    await goto("assistant");
    await click("[data-wa=ask]");
    await check("#assistant", "Private");
    await goto("record");
    await click("#private-toggle");
    await goto("activity");
    await check("#activity", "Completed");
    await goto("notes");
    if (!(await p.locator(".panel[open]").count())) await click("summary.note-banner");
    await click("button.remove");
    await click("#confirm-go");
    await check("#empty-notes", "first note");

    await click("header [data-action=demo]");
    await click("[data-action=try-conflict]");
    await p.waitForSelector("#memory .v-banner");
    await check("#memory", "Example library");
    await check("#memory", "Recall paused");
    await p.addInitScript(
      () =>
        (window.SpeechRecognition = class {
          start() {
            window.activeRec = this;
          }
          abort() {}
        }),
    );
    await goto("assistant");
    await p.reload();
    const ask = async (q) => {
      await p.fill("#wa-question", q);
      await p.press("#wa-question", "Enter");
    };
    const answer = async (text) => check(".wa-turn:last-child", text);
    for (const q of ["Find my emails from Deepraj", "Last week", "Hardware"]) await ask(q);
    await click("[data-wa=allow]");
    await answer("three messages");
    await ask("What did I promise?");
    await answer("promised");
    await ask("Draft a reply");
    await answer("Re: Hardware");
    await click("[data-wa=edit]");
    await p.fill("#wa-edit", "To: Deepraj\nSubject: test\nHello");
    await click("[data-wa=save]");
    await click("[data-wa=propose]");
    await answer("Simulate this action");
    const voice = async (word) => {
      await click(".wa-turn [data-wa=voice]");
      await click("[data-wa=voiceReply]");
      await p.evaluate((word) => activeRec.onresult({ results: [[{ transcript: word }]] }), word);
    };
    await voice("maybe");
    await answer("Needs approval");
    await voice("no");
    await answer("Cancelled");
    await ask("Simulate a failed Drive search for the hardware brief");
    await click("[data-wa=allow]");
    await answer("timed out");
    await click("[data-wa=retry]");
    await answer("Completed");
    await ask("Compare Deepraj’s email with the hardware brief");
    await click("[data-wa=allow]");
    await click("[data-wa=allow]");
    await answer("₹7,000");
    await ask("How much music is in the sample YouTube video?");
    await click("[data-wa=allow]");
    await answer("12.5%");
    await ask("Remind me to submit the report in 6 hours");
    await ask("Do not remind me about this deadline until only 3 hours remain");
    await click("[data-pick-reminder]");
    assert.equal(await p.inputValue("[name=lead]"), "180");
    await click("#wm-form button[type=submit]");
    await answer("Other reminders are unchanged");
    await ask("Do not remind me about anything for two hours");
    await answer("120 minutes");
    await goto("notes");
    await click("#notes [data-action=examples]");
    await click("#create-sample");
    await click('[aria-label="Draft email"]');
    await p.fill("[name=recipient]", "Deepraj");
    await click("#wm-form button");
    await p.waitForSelector("#assistant:not([hidden])");
    await answer("₹45,000");
    await click("[data-wa=propose]");
    await click("[data-wa=allow]");
    await voice("yes");
    await answer("simulation complete");
    await ask("Show me all emails Wingman wrote this week");
    await answer("history");
    for (const [width, height] of [
      [320, 690],
      [390, 844],
      [768, 920],
      [1024, 768],
      [1440, 900],
    ]) {
      await p.setViewportSize({ width, height });
      for (const name of ["record", "notes", "memory", "activity", "assistant", "copilot", "reminders"]) {
        await goto(name);
        let dims = await p.evaluate(() => [
          scrollY,
          document.documentElement.scrollWidth,
          document.body.scrollHeight,
        ]);
        assert(dims[1] <= width, name + " overflows at " + width);
      }
    }
    assert.deepEqual(errors, []);
    console.log("PASS");
  } catch (e) {
    console.log(e.message, (await txt("body")).slice(-800));
    process.exitCode = 1;
  } finally {
    await b.close();
  }
})();
