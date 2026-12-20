// Isolated Chrome with a mocked localhost origin. No microphone, server or model needed.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright-core");

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/*", route => {
      const file = new URL(route.request().url()).pathname.slice(1) || "index.html";
      return ["index.html", "assets/lucide.min.js", "shell.js", "voice-store.js", "speech.js", "styles.css"].includes(file)
        ? route.fulfill({ path: path.join(__dirname, "../web", file) })
        : route.abort();
    });
    await page.goto("http://127.0.0.1:8000/");
    const settings = () => page.evaluate(() => {
      document.querySelector("#preferences").showModal();
      document.querySelector("#vocab").open = true;
    });
    const close = () => page.evaluate(() => document.querySelector("#preferences").close());
    const pairs = () => page.evaluate(() => WM.get("termPairs", []));
    const terms = () => page.evaluate(() => WM.get("vocabulary", []));
    const edit = ["Call Sarma tomorrow.", "Call Sharma tomorrow."];
    async function review(changes = [edit], action = "accept") {
      await page.evaluate(changes => {
        window.time = () => "00:05";
        const segments = changes.map(([text], i) => ({ id: i + 1, text, warnings: [], start_ms: 5000 }));
        window.result = SpeechPilot.review({
          segments, verification: { checked_ids: [1], segments: segments.slice(0, 1) },
        }, new Blob());
        document.querySelectorAll("#speech-lines textarea").forEach((field, i) => field.value = changes[i][1]);
      }, changes);
      if (changes.length === 2) {
        assert.match(await page.innerText("#speech-lines summary"), /Rechecked 1 of 2/);
        assert.match(await page.textContent("#speech-lines details"), /00:05/);
      }
      await page.click("#speech-" + action);
      await page.waitForSelector("#speech-sheet", { state: "hidden" });
    }
    const finish = () => page.evaluate(() => window.result);
    await settings();
    assert.equal(await page.isChecked("#learn-terms"), true);
    await page.uncheck("#learn-terms");
    await close();
    await review();
    await finish();
    assert.deepEqual(await pairs(), []);
    await settings();
    await page.check("#learn-terms");
    await close();
    await review([edit], "cancel");
    assert.equal(await finish(), null);
    assert.deepEqual(await pairs(), []);
    assert.deepEqual(await terms(), []);
    await review([edit, ["Call Sarma tomorrow.", "Call Sarna tomorrow."]]);
    await finish();
    assert.deepEqual(await terms(), []);
    await review([edit, ["Pay १२", "Pay १३"], ["two", "three"], ["ID42", "ID43"],
      ["Pay Rahul", "Pay Priya"], ["Friday", "Sunday"], ["no", "yes"], ["Replace this sentence", "Completely different text"], ["Mary", "Mary Jane"], ["明天去北京", "明天去上海"]]);
    await finish();
    assert.deepEqual(await terms(), [["Sarma", "Sharma", "auto"]]);
    await page.reload();
    await page.evaluate(() => WM.update({ private: true }));
    await review();
    await finish();
    assert.deepEqual(await terms(), [["Sarma", "Sharma", "auto"]]);
    await page.evaluate(() => WM.update({ private: false }));
    await review([["Ask Divya", "Ask Divia"]]);
    assert.equal(await page.locator("#term-review").count(), 0);
    assert.equal((await finish())[0].text, "Ask Divia");
    assert.equal((await terms()).length, 2);
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("Sarma!")[0].saved), "Sharma");
    async function learned(text, expected, undo = false, discard = false) {
      await page.evaluate(text => {
        window.time = () => "00:05";
        window.result = SpeechPilot.review({segments: [{text, warnings:[], id:1, start_ms:0}]}, new Blob());
      }, text);
      const field = page.locator("#speech-lines textarea");
      assert.equal(await field.inputValue(), expected);
      if (undo) await page.click("#speech-lines button:text('Undo')");
      await page.click(discard ? "#speech-cancel" : "#speech-accept");
      const result = await finish();
      if (!discard) assert.equal(result[0].text, undo ? text : expected);
    }
    await page.reload();
    await review([["Nick Hill will call.", "Nikhil will call."]]);
    await finish();
    await page.reload();
    await learned("Nick Hill will call.", "Nikhil will call.", true);
    await learned("Nick Hill will call.", "Nick Hill will call.");
    await review([["May Friday", "Mayfriday"], ["John Cole", "Dev"]]);
    await finish();
    assert.equal((await terms()).length, 2);
    await learned("Sarma and Sarmana", "Sharma and Sarmana");
    await page.evaluate(() => {
      window.result = SpeechPilot.review({segments: [{id:1, text:"Sharma and Sarma", warnings:[], start_ms:0}]}, new Blob());
    });
    await page.locator("#speech-lines textarea").fill("Today Sharma and Sharma");
    await page.click("#speech-lines button:text('Undo')");
    assert.equal(await page.locator("#speech-lines textarea").inputValue(), "Today Sharma and Sarma");
    await page.click("#speech-cancel");
    await finish();
    await learned("Sarma", "Sharma", true, true);
    await learned("Sarma", "Sharma");
    await page.evaluate(() => WM.update({private:true}));
    await learned("Sarma", "Sarma");
    await page.evaluate(() => WM.update({private:false}));
    await review([["प्रोफेसर सरमा", "प्रोफेसर Sharma"]]);
    await finish();
    await learned("प्रोफेसर सरमा", "प्रोफेसर Sharma", true);
    await learned("प्रोफेसर सरमा", "प्रोफेसर सरमा");
    await settings();
    await page.click("#terms button:text('Divya')");
    assert.deepEqual(await pairs(), []);
    await page.fill("#heard-term", "सर्मा");
    await page.fill("#saved-term", "Sharma");
    await page.click("#save-term");
    await close();
    await review([["Call Jo", "Call Joe"]]);
    await finish();
    assert.equal((await terms()).length, 3);
    await settings();
    await page.uncheck("#learn-terms");
    assert.deepEqual(await pairs(), []);
    assert.equal(await page.locator("#terms button").count(), 3);
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("Jo").length), 0);
    await page.click("#terms button:text('Sarma')");
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("Sarma").length), 0);
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("सर्मा").length), 1);
    await close();
    await page.evaluate(() => {
      window.result = SpeechPilot.review({
        segments: [{ id:1, text:"First reading", warnings:[], start_ms:0 }],
        primary_segments: [{ id:1, text:"Original wording", warnings:[], start_ms:0 }],
        verification: { checked_ids:[1], segments:[] },
      }, new Blob());
    });
    await page.getByText("Original Qwen transcript").click();
    await page.getByText("Use original transcript and reset edits").click();
    await page.waitForFunction(() => document.querySelector("#speech-lines textarea")?.value === "Original wording");
    await page.click("#speech-accept");
    assert.equal((await finish())[0].text, "Original wording");
    await settings();
    await page.check("#learn-terms");
    await close();
    for (const action of ["cancel", "accept"]) {
      await page.evaluate(() => {
        window.result = SpeechPilot.review({segments: [{
          id:1, text:"प्रोफेसर वर्म्मा के साथ", start_ms:0, warnings:["Check time"],
          surname_candidate:{heard:"वर्म्मा", suggested:"Verma"}
        }]}, new Blob());
      });
      await page.getByText("Use Verma for वर्म्मा").click();
      assert.equal(await page.inputValue("#speech-lines textarea"), "प्रोफेसर Verma के साथ");
      await page.click("#speech-" + action);
      const result = await finish();
      if (result) assert.deepEqual(result[0].warnings, ["Check time"]);
      assert.equal((await terms()).some(([a,b]) => a === "वर्म्मा" && b === "Verma"), action === "accept");
    }
    const original = "Nikhil, Raahul and Priyaa will meet on Friday.";
    const fixed = "Nikhil, Rahul and Priya will meet on Friday.";
    await review([[original, fixed.replace("Friday", "Monday")]]);
    await finish();
    assert.equal((await terms()).some(([h])=>h==="Raahul"), false);
    await review([[original.replace("Nikhil", "Nick Hill"), fixed]]);
    await finish();
    await page.reload();
    await learned(original.replace("Nikhil", "Nick Hill"), fixed);
    const variants = text => page.evaluate(t=>SpeechPilot.suggestions(t).map(m=>[m.heard,m.saved,m.auto]),text);
    assert.deepEqual(await variants("Rahhul will call."), [["Rahhul", "Rahul", false]]);
    await page.evaluate(()=>WM.set("vocabulary", [...WM.get("vocabulary",[]),["Raahel","Rahel","auto"]]));
    assert.deepEqual(await variants("Rahhul will call."), []);
    await review([["Shreya and Nikhil are working on Wingman.", "Shreyansh and Nikhil are working on Wingman."],
      ["Sreans will design the mobile app.", "Shreyansh will design the mobile app."],
      ["Dipra will handle backend.", "Deepraj will handle backend."]]);
    await finish();
    await page.reload();
    // Sreans has identical consonant skeleton -> auto-replaces; Shreya & Dipra stay 1-tap suggestions so distinct people aren't overwritten.
    await learned("Shreya and Sreans talked with Dipra.", "Shreya and Shreyansh talked with Dipra.");
    assert.deepEqual(await variants("Shreya talked with Dipra."), [["Shreya", "Shreyansh", false], ["Dipra", "Deepraj", false]]);
    assert.deepEqual(await variants("Sreens will continue mobile work."), [["Sreens", "Shreyansh", false]]);
    assert.deepEqual(await variants("deep run on deep branch"), []);
    await page.evaluate(()=>WM.update({private:true}));
    assert.deepEqual(await variants(original), []);
    assert.deepEqual(errors, []);
    console.log("Vocabulary consent, automatic reuse, undo, privacy, forgetting and Turbo coverage passed.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
