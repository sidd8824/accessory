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
      return ["index.html", "assets/lucide.min.js", "shell.js", "speech.js", "styles.css"].includes(file)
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
    await review();
    await finish();
    assert.deepEqual(await pairs(), []);
    await settings();
    await page.check("#learn-terms");
    await close();
    await review([edit], "cancel");
    assert.equal(await finish(), null);
    assert.deepEqual(await pairs(), []);
    await review([edit, edit, ["Pay १२", "Pay १३"], ["two", "three"], ["ID42", "ID43"],
      ["Replace this sentence", "Completely different text"], ["Mary", "Mary Jane"], ["明天去北京", "明天去上海"]]);
    await finish();
    assert.deepEqual(await pairs(), [["Sarma", "Sharma", 1]]);
    await page.reload();
    await page.evaluate(() => WM.update({ private: true }));
    await review();
    await finish();
    assert.deepEqual(await pairs(), [["Sarma", "Sharma", 1]]);
    await page.evaluate(() => WM.update({ private: false }));
    await review([edit, ["Ask Divya", "Ask Divia"]]);
    await page.waitForSelector("#term-review[open]");
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("Sarma").length), 0);
    await page.click("#repeat-terms button:text('Confirm')");
    assert.equal((await finish())[0].text, edit[1]);
    assert.deepEqual(await pairs(), [["Divya", "Divia", 1]]);
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("Sarma!")[0].saved), "Sharma");
    await settings();
    await page.click("#pending-terms button:text('Forget')");
    assert.deepEqual(await pairs(), []);
    await page.fill("#heard-term", "सर्मा");
    await page.fill("#saved-term", "Sharma");
    await page.click("#save-term");
    await close();
    await review([["Call Jo", "Call Joe"]]);
    await finish();
    assert.equal((await pairs()).length, 1);
    await settings();
    await page.uncheck("#learn-terms");
    assert.deepEqual(await pairs(), []);
    assert.equal(await page.locator("#terms button").count(), 2);
    await page.click("#terms button:text('Sarma')");
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("Sarma").length), 0);
    assert.equal(await page.evaluate(() => SpeechPilot.suggestions("सर्मा").length), 1);
    assert.deepEqual(errors, []);
    console.log("Vocabulary consent, review, confirmation, privacy, forgetting and Turbo coverage passed.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
