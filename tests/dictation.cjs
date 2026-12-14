// Run with a clear WAV file as the sole argument. No physical microphone access.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
(async () => {
  const browser = await chromium.launch({
    channel: "chrome",
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
      "--use-file-for-fake-audio-capture=" + path.resolve(process.argv[2]),
    ],
  });
  try {
    const p = await browser.newPage();
    p.setDefaultTimeout(15000);
    await p.goto((process.env.WINGMAN_URL || "http://127.0.0.1:8000/") + "#assistant");
    await p.waitForFunction(() => Recorder.agentReady);
    const start = async () => {
      await p.click("[data-wa=Dictate]");
      await p.click("[data-wa=listen]");
      await p.waitForSelector("[data-wa=finishMic]");
    };
    await start();
    await p.click("[data-wa=stop]");
    assert.equal(await p.inputValue("#wa-question"), "");
    await start();
    await p.waitForTimeout(5900);
    await p.click("[data-wa=finishMic]");
    await p.waitForFunction(() => !!document.getElementById("wa-question").value);
    assert.equal(await p.locator(".wa-turn").count(), 0);
    assert.equal(await p.evaluate(() => Recorder.notes().length), 0);
    console.log("Whisper dictation, cancellation and review before submission passed.");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
