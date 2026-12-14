// Run with serve_web.py on port 8000 and an installed local Whisper model.
// An isolated profile uses the provided WAV as both an import and a simulated microphone.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
if (!process.argv[2]) throw new Error("Supply a test WAV with at least five seconds of clear speech.");
const clip = path.resolve(process.argv[2]);
(async () => {
  const browser = await chromium.launch({
    channel: "chrome",
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
      "--use-file-for-fake-audio-capture=" + clip,
    ],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    page.on("pageerror", (err) => errors.push(err.message));
    page.setDefaultTimeout(45000);
    const click = (s) => page.locator(s).first().click();
    const stored = () =>
      page.evaluate(() => JSON.parse(localStorage.getItem("wingman.saved-recording-notes") || "[]"));
    let finals = 0;
    page.on("request", (request) => {
      if (request.url().includes("/api/transcribe?") && request.url().includes("preview=0")) finals++;
    });
    await page.route("**/api/recording/status", async (route) => {
      const response = await route.fetch(),
        state = await response.json();
      await route.fulfill({ json: { ...state, notes: true } });
    });
    await page.route("**/api/notes", (route) =>
      route.fulfill({ status: 502, json: { error: "Simulated note service outage" } }),
    );
    await page.goto("http://127.0.0.1:8000/");
    await page.waitForSelector("#import:enabled");
    await click(".rec-tools button");
    assert(await page.isVisible("#speech-model"), "Local Whisper required");
    await page.check("#speech-review");
    await page.check("#speech-live");
    await click("#preferences [data-close]");
    await page.setInputFiles("#file", clip);
    await page.waitForSelector("#speech-sheet[open]");
    await click("#speech-cancel");
    await page.waitForSelector("#import:enabled");
    assert.deepEqual(await stored(), []);
    assert.equal(await page.locator("#speech-playback").getAttribute("src"), null);
    await click("#record-button");
    await page.waitForFunction(() =>
      /^Preview · (?!Listening)/.test(document.querySelector("#live-words").textContent),
    );
    await click("#pause");
    await click("#pause");
    await click("#record-button");
    await page.waitForSelector("#speech-sheet[open]");
    const fields = page.locator("#speech-lines textarea");
    for (const field of await fields.all()) await field.fill("");
    await fields.first().fill("Project Atlas is due Friday at 4pm.");
    await click("#speech-accept");
    await page.waitForSelector("#use-highlights:visible");
    await click("#use-highlights");
    await page.waitForSelector(".panel[open]");
    const notes = await stored();
    assert.equal(notes.length, 1);
    assert.match(notes[0].items[0].text, /Friday at 4pm/);
    assert(!("transcript" in notes[0]) && !("audio" in notes[0]));
    assert.equal(finals, 2, "The note fallback should reuse the reviewed transcript");
    assert.deepEqual(errors, []);
    console.log("Speech review, discard, preview, pause, correction and fallback passed.");
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
