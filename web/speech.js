"use strict";
window.SpeechPilot = (() => {
  const by = (id) => document.getElementById(id);
  let state = {};
  function configure(status) {
    state = status;
    const choices = Object.entries(status.models || {});
    const select = by("speech-model");
    const seen = new Set();
    select.replaceChildren();
    for (const [key, name] of choices) {
      if (seen.has(name)) continue;
      seen.add(name);
      select.add(new Option("Whisper " + name.replace(/^ggml-/, ""), key));
    }
    by("local-speech").hidden = !choices.length;
    by("speech-language").querySelector('[value="mixed"]').disabled = !choices.length;
    by("speech-language").value = "auto";
    by("model-status").textContent = choices.length
      ? "Local processing. Mixed language rechecks short sections and may retry with another installed model."
      : "Whisper Base runs in this browser. First use downloads the model. Mixed language requires the local server.";
    by("engine").textContent = choices.length
      ? "Local Whisper" + (status.notes ? " + Qwen" : " · Highlights")
      : "Browser Whisper · 5 min limit";
  }
  function options() {
    return {
      model: by("speech-model").value,
      language: by("speech-language").value,
      notes: state.notes,
    };
  }
  async function run(pcm, opts, preview = false) {
    const query = new URLSearchParams({
      model: opts.model,
      language: opts.language,
      speakers: !preview && opts.speakers ? "1" : "0",
      preview: preview ? "1" : "0",
    });
    return request("/api/transcribe?" + query, { method: "POST", body: wav(pcm) });
  }
  return { configure, options, run };
})();
