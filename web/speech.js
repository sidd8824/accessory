"use strict";
window.SpeechPilot = (() => {
  const by = (id) => document.getElementById(id);
  let state = {},
    session;
  const fields = ["speech-model", "speech-language", "speech-review", "speech-speakers", "speech-live"];
  const key = "wingman.speech.settings";
  function vocabulary() {
    return WM.prefs().private ? [] : WM.get("vocabulary", []);
  }
  function drawTerms() {
    by("vocab").hidden = WM.prefs().private;
    const list = by("terms");
    list.replaceChildren();
    for (const [heard, saved] of vocabulary()) {
      const remove = document.createElement("button");
      remove.className = "btn";
      remove.textContent = heard + " → " + saved + " · Remove";
      remove.onclick = () => {
        if (!WM.prefs().private) WM.set("vocabulary", vocabulary().filter(([h]) => h !== heard));
        drawTerms();
      };
      list.append(remove);
    }
  }
  by("preferences").addEventListener("toggle", drawTerms);
  by("save-term").onclick = () => {
    const heard = by("heard-term").value.trim(), saved = by("saved-term").value.trim();
    if (WM.prefs().private || !heard || !saved || heard === saved) return WM.toast("Enter two different spellings.");
    const terms = vocabulary().filter(([h]) => h !== heard);
    if (terms.length >= 200) return WM.toast("Remove a spelling before adding another.");
    if (WM.set("vocabulary", [...terms, [heard, saved]])) {
      by("heard-term").value = by("saved-term").value = "";
      drawTerms();
    }
  };
  function suggestions(text) {
    return vocabulary().flatMap(([heard, saved]) => {
      const literal = heard.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const pattern = new RegExp("(?<![\\p{L}\\p{M}\\p{N}])" + literal + "(?![\\p{L}\\p{M}\\p{N}])", "giu");
      return text.search(pattern) < 0 ? [] : [{ heard, saved, pattern }];
    });
  }
  function remember() {
    if (WM.prefs().private) return;
    try {
      const saved = JSON.parse(localStorage.getItem(key) || "{}");
      saved[this.id] = this.type === "checkbox" ? this.checked : this.value;
      localStorage.setItem(key, JSON.stringify(saved));
    } catch { /* Storage can be blocked. */ }
  }
  function configure(status) {
    state = status;
    const choices = Object.entries(status.models || {});
    const select = by("speech-model");
    const seen = new Set();
    select.replaceChildren();
    for (const [key, name] of choices) {
      if (seen.has(name)) continue;
      seen.add(name);
      const label = key.startsWith("qwen-") ? "Qwen3-ASR " + key.slice(5).toUpperCase()
        : key === "turbo" ? "Whisper Large v3 Turbo" : "Whisper " + name.replace(/^ggml-/, "");
      select.add(new Option(label, key));
    }
    by("local-speech").hidden = !choices.length;
    by("speaker-option").hidden = !status.speakers;
    by("speech-language").querySelector('[value="mixed"]').disabled = !choices.length;
    if (status.models?.["qwen-1.7b"]) select.value = "qwen-1.7b";
    else if (status.models?.["qwen-0.6b"]) select.value = "qwen-0.6b";
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch {}
    for (const id of fields) {
      const field = by(id);
      if (field.type === "checkbox") field.checked = saved[id] === true;
      else if ([...field.options].some(o => !o.disabled && o.value === saved[id])) field.value = saved[id];
      else if (id === "speech-language") field.value = "auto";
      field.onchange = remember;
    }
    function describe() {
      const unsupported = ["bn", "ta", "te", "mr", "gu", "ur"].includes(by("speech-language").value);
      for (const option of select.options) {
        if (option.value.startsWith("qwen-")) option.disabled = unsupported;
      }
      if (unsupported && select.value.startsWith("qwen-")) select.value = status.models.small ? "small" : "default";
      const qwen = select.value.startsWith("qwen-");
      by("engine").textContent = choices.length
        ? (status.remote ? "Mac " : "Local ") + select.selectedOptions[0].text + (status.notes ? " + Qwen notes" : " · Highlights")
        : "Browser Whisper · 5 min limit";
      by("model-status").textContent = choices.length
        ? (status.remote === "cloud" ? "Audio sent via Cloudflare to your Mac. " : "Local processing. ") +
          (qwen ? "Use Auto for Hinglish. Live captions use Whisper. " : "Mixed mode may retry with another installed Whisper model. ") +
          "Speaker labels are estimates."
        : "Browser Whisper Base downloads on first use. Mixed language, speakers and live preview require a local server.";
    }
    by("speech-language").onchange = select.onchange = function () { remember.call(this); describe(); };
    describe();

  }
  function options() {
    return {
      model: by("speech-model").value,
      language: by("speech-language").value,
      speakers: state.speakers && by("speech-speakers").checked,
      review: by("speech-review").checked,
      captions: !!state.models && by("speech-live").checked,
      notes: state.notes,
    };
  }
  async function run(pcm, opts, preview = false) {
    const query = new URLSearchParams({
      model: opts.model,
      language: opts.language,
      speakers: !preview && opts.speakers ? "1" : "0",
      verify: !preview && opts.model === "qwen-1.7b" ? "1" : "0",
      preview: preview ? "1" : "0",
    });
    return request("/api/transcribe?" + query, { method: "POST", body: wav(pcm) });
  }
  async function start(stream, opts) {
    if (!opts.model || !opts.captions) return;
    const label = by("live-words");
    const active = (session = { frames: [], busy: false, epoch: 0 });
    label.hidden = false;
    label.textContent = "Live preview · Listening…";
    try {
      const ctx = (active.context = new AudioContext({ sampleRate: 16000 }));
      await ctx.audioWorklet.addModule("/captions-worklet.js");
      if (session !== active) return;
      const source = ctx.createMediaStreamSource(stream);
      const processor = new AudioWorkletNode(ctx, "caption-input", {
        channelCount: 1,
        channelCountMode: "explicit",
      });
      source.connect(processor).connect(ctx.destination);
      let count = 0,
        quiet = 0,
        spoken = false,
        serial = 0;
      processor.port.onmessage = async (e) => {
        if (session !== active || active.paused) return;
        // Each worklet frame is 250 ms. Three quiet frames are a tentative
        // boundary. Discard a pending final if speech resumes during inference.
        const rms = Math.sqrt(e.data.reduce((sum, n) => sum + n * n, 0) / e.data.length);
        if (rms > 0.006) {
          if (!spoken) {
            window.WingLive?.update("", false);
            active.frames = [];
            serial++;
          }
          spoken = true;
          quiet = 0;
        } else if (spoken) quiet++;
        if (!spoken) return;
        active.frames.push(e.data);
        if (active.frames.length > 32) active.frames.shift();
        const final = quiet >= 3;
        if (active.busy || (!final && ++count < 10)) return;
        const pcm = new Float32Array(active.frames.length * 4000);
        active.frames.forEach((f, i) => pcm.set(f, i * 4000));
        const epoch = active.epoch,
          turn = serial;
        if (final) spoken = false;
        count = 0;
        active.busy = true;
        try {
          const { segments } = await run(pcm, opts, true);
          if (session !== active || active.epoch !== epoch || turn !== serial) return;
          const clean = segments.every((s) => !s.warnings.length);
          const text = segments
            .filter((s) => !s.warnings.length)
            .map((s) => s.text)
            .join(" ")
            .trim();
          label.textContent = "Preview · " + (text.slice(-150) || "Listening…");
          if (clean && text && !WM.prefs().private) window.WingLive?.update(text, final);
          else window.WingLive?.clear();
        } catch {
          if (session === active && active.epoch === epoch) {
            window.WingLive?.clear();
            label.textContent = "Preview unavailable. Recording continues.";
          }
        } finally {
          active.busy = false;
        }
      };
    } catch {
      if (session === active) label.textContent = "Live captions unavailable here. Recording continues.";
    }
  }
  function pause(value) {
    if (!session) return;
    window.WingLive?.clear();
    session.paused = value;
    session.frames = [];
    session.epoch++;
    by("live-words").textContent = value ? "Preview paused" : "Preview · Listening…";
  }
  function stop() {
    window.WingLive?.clear();
    session?.context?.close().catch(() => {});
    session = null;
    by("live-words").hidden = true;
    by("live-words").textContent = "";
  }
  // Review is temporary. Closing the dialog discards the audio and draft transcript.
  function review(report, blob) {
    return new Promise((resolve) => {
      const dialog = by("speech-sheet"),
        body = by("speech-lines");
      body.replaceChildren();
      const audio = by("speech-playback");
      const url = URL.createObjectURL(blob);
      audio.src = url;
      const languages = [...new Set(report.segments.map((s) => s.language).filter(Boolean))];
      by("speech-info").textContent = [
        report.model,
        ...languages,
        report.duration_ms && (report.duration_ms / 1000).toFixed(2) + " s this clip",
        report.elapsed_ms && (report.elapsed_ms / 1000).toFixed(1) + " s processing",
        ...(report.notices || []),
      ]
        .filter(Boolean)
        .join(" · ");
      if (report.verification) {
        const comparison = document.createElement("details");
        const heading = document.createElement("summary");
        heading.textContent = "Compare with Whisper Turbo";
        comparison.append(heading, report.verification.segments.map(s => s.text).join(" "));
        body.append(comparison);
      }
      const fields = report.segments.map((line) => {
        const label = document.createElement("label");
        const info = document.createElement("span");
        info.textContent = [time(line.start_ms), line.language, line.speaker, ...line.warnings]
          .filter(Boolean)
          .join(" · ");
        if (line.warnings.length) info.className = "speech-warning";
        const input = document.createElement("textarea");
        input.value = line.text;
        input.rows = Math.min(8, Math.max(2, Math.ceil(line.text.length / 40)));
        input.dir = "auto";
        label.append(info, input);
        body.append(label);
        for (const { heard, saved, pattern } of suggestions(line.text)) {
          const apply = document.createElement("button");
          apply.className = "btn";
          apply.textContent = "Use " + saved + " for " + heard;
          apply.onclick = () => {
            input.value = input.value.replace(pattern, () => saved);
            apply.remove();
          };
          body.append(apply);
        }
        return input;
      });
      let result = null;
      by("speech-accept").textContent = WM.prefs().private ? "Preview note" : "Create notes";
      by("speech-accept").onclick = () => {
        const segments = fields.flatMap((field, i) =>
          field.value.trim() ? [{ ...report.segments[i], text: field.value.trim() }] : [],
        );
        if (!segments.length) return WM.toast("Keep at least one line or discard this recording.");
        result = segments;
        dialog.close();
      };
      by("speech-cancel").onclick = () => dialog.close();
      dialog.onclose = () => {
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
        URL.revokeObjectURL(url);
        body.replaceChildren();
        by("speech-info").textContent = "";
        dialog.onclose = by("speech-accept").onclick = by("speech-cancel").onclick = null;
        resolve(result);
      };
      dialog.showModal();
      dialog.scrollTop = 0;
    });
  }
  return { configure, suggestions, options, run, start, pause, stop, review };
})();
