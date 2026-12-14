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
    by("speaker-option").hidden = !status.speakers;
    by("speech-language").querySelector('[value="mixed"]').disabled = !choices.length;
    by("speech-language").value = "auto";
    by("model-status").textContent = choices.length
      ? "Local processing. Mixed language rechecks short sections and may retry with another installed model. Speaker labels are estimates, not identity checks."
      : "Whisper Base runs in this browser. First use downloads the model. Mixed language and speaker estimates require the local server.";
    by("engine").textContent = choices.length
      ? "Local Whisper" + (status.notes ? " + Qwen" : " · Highlights")
      : "Browser Whisper · 5 min limit";
  }
  function options() {
    return {
      model: by("speech-model").value,
      language: by("speech-language").value,
      speakers: state.speakers && by("speech-speakers").checked,
      review: by("speech-review").checked,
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
        report.elapsed_ms && (report.elapsed_ms / 1000).toFixed(1) + " s processing",
        ...(report.notices || []),
      ]
        .filter(Boolean)
        .join(" · ");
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
  return { configure, options, run, review };
})();
