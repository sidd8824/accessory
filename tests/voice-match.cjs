// Pass a WAV with at least 12 seconds of continuous, single-speaker speech.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
(async () => {
  const browser = await chromium.launch({ channel: "chrome", args: [
    "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
    "--use-file-for-fake-audio-capture=" + path.resolve(process.argv[2]),
  ] });
  try {
    const page = await browser.newPage();
    const open = async () => {
      await page.goto("http://127.0.0.1:8000/#record");
      await page.waitForSelector("#import:enabled");
      await page.click(".rec-tools button");
      await page.click("#voice-setup summary");
    };
    await open();
    await page.click("#voice-sample");
    await page.click("#voice-sample");
    assert.match(await page.innerText("#voice-status"), /No voice/);
    await page.click("#voice-sample");
    await page.waitForFunction(() => /Ready|differ|quiet|unavailable|Couldn/.test(document.querySelector("#voice-status").textContent));
    assert.match(await page.innerText("#voice-status"), /Ready/);
    assert(await page.isChecked("#speech-speakers"));
    const send = async () => page.evaluate(async () => {
      const original = window.request;
      window.request = (_, opts) => Boolean(opts.headers["X-Wingman-Voice"]);
      try {
        return [await SpeechPilot.run([], {speakers:true}), await SpeechPilot.run([], {speakers:true}, true),
          await SpeechPilot.run([], {speakers:false})];
      } finally { window.request = original; }
    });
    assert.deepEqual(await send(), [true, false, false]);
    await page.click("#voice-sample");
    assert.deepEqual(await send(), [false, false, false]);
    console.log("Voice capture, cancel, enrollment, request scope and forgetting passed.");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
