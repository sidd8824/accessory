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
  const learning = () => !WM.prefs().private && WM.get("learnTerms", true) === true;
  const pending = () => learning() ? WM.get("termPairs", []) : [];
  const segmenter = Intl.Segmenter && new Intl.Segmenter(undefined, { granularity: "word" });
  const protectedWords = new Set(`zero one two three four five six seven eight nine ten eleven twelve thirteen
    fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety
    hundred thousand million billion lakh crore शून्य एक दो तीन चार पाँच पांच छह सात आठ नौ दस सौ हजार हज़ार लाख करोड़
    not no yes never now later before after on off send sent cancel approve reject can cannot do did
    today tomorrow yesterday monday tuesday wednesday thursday friday saturday sunday am pm rupee rupees
    day days week weeks month months hour hours minute minutes kg km usd inr nahi nahin haan मत नहीं कल आज
    सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार बजे दिन महीने साल घंटे रुपये
    वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन टेन`.split(/\s+/));

  function editDistance(a, b) {
    let row = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (const x of a) {
      const next = [row[0] + 1];
      b.forEach((y, j) => next.push(Math.min(next[j] + 1, row[j + 1] + 1, row[j] + (x !== y))));
      row = next;
    }
    return row[b.length];
  }
  function phoneticNorm(word) {
    return word.toLowerCase()
      .replace(/sh|ch|ph|th|dh|bh|kh|gh|jh|zh|ck|ee|oo|aa|ie|ei/g, m => ({
        sh: "s", ch: "c", ph: "f", th: "t", dh: "d", bh: "b", kh: "k", gh: "g",
        jh: "j", zh: "z", ck: "k", ee: "i", oo: "u", aa: "a", ie: "i", ei: "i",
      }[m]))
      .replace(/[yv]/g, c => (c === "y" ? "i" : "w"))
      .replace(/(.)\1+/g, "$1");
  }
  function consonantKey(word) {
    const norm = phoneticNorm(word);
    return norm[0] + norm.slice(1).replace(/[aeiou]/g, "");
  }
  function learnMode(before, after) {
    if (joinedName(before, after)) return "auto";
    const latin = word => /^\p{Script=Latin}+$/u.test(word);
    const devanagari = word => /^\p{Script=Devanagari}+$/u.test(word);
    if ((devanagari(before) && latin(after)) || (latin(before) && devanagari(after)))
      return before.length >= 3 && after.length >= 3 ? "auto" : null;
    const a = Array.from(before.toLowerCase()), b = Array.from(after.toLowerCase());
    const limit = Math.max(a.length, b.length) >= 6 ? 2 : 1;
    if (Math.abs(a.length - b.length) <= limit && editDistance(a, b) <= limit) return "auto";
    if (/^[A-Z][a-z]{3,29}$/.test(before) && /^[A-Z][a-z]{3,29}$/.test(after) &&
        !protectedWords.has(before.toLowerCase()) && !protectedWords.has(after.toLowerCase())) {
      const na = phoneticNorm(before), nb = phoneticNorm(after);
      if (na[0] !== nb[0] || Math.abs(before.length - after.length) > 4) return null;
      const ka = consonantKey(before), kb = consonantKey(after);
      // Exact consonant skeleton match (e.g. Sreans -> Shreyansh) can auto-apply with Undo.
      if (ka.length >= 3 && ka === kb) return "auto";
      // Truncated/shorter names (e.g. Shreya -> Shreyansh, Dipra -> Deepraj) could be
      // a distinct real person, so keep them as 1-tap suggestions rather than auto-overwriting.
      if (ka.length >= 3 && kb.length >= 3 && editDistance(Array.from(ka), Array.from(kb)) <= 1) return "suggest";
      const short = na.length <= nb.length ? na : nb, long = na.length <= nb.length ? nb : na;
      if (short.length >= 4 && long.startsWith(short) && long.length - short.length <= 3) return "suggest";
    }
    return null;
  }
  // Reject changes of meaning such as swapping unrelated task owners.
  function spellingVariant(before, after) {
    return Boolean(learnMode(before, after));
  }
  // A recognizer may split a name into two similar-sounding words. Require
  // matching context, title case and a close spelling after joining the words.
  function joinedName(before, after) {
    const pair = before.split(" ");
    if (pair.length !== 2 || ![...pair, after].every(word =>
      /^[A-Z][a-z]{1,24}$/.test(word) && !protectedWords.has(word.toLowerCase()))) return false;
    return after.length >= 4 && before.slice(0, 2) === after.slice(0, 2) &&
      spellingVariant(pair.join(""), after);
  }
  // Never persist the surrounding sentence.
  function correction(before, after) {
    if (!segmenter || before === after) return;
    const words = text => text.trim().split(/\s+/);
    const original = words(before), edited = words(after);
    if (original.length === edited.length + 1) {
      const i = edited.findIndex((word, j) => word !== original[j]);
      if (i < 0 || edited.slice(i+1).some((word, j) => word !== original[i+2+j])) return;
      const clean = value => value.replace(/[.,!?।]+$/u, "");
      const heard = clean(original.slice(i, i+2).join(" ")), saved = clean(edited[i]);
      if (joinedName(heard, saved)) return [heard, saved];
      return;
    }
    if (original.length !== edited.length) return;
    const i = original.findIndex((word, j) => word !== edited[j]);
    if (i < 0 || original.some((word, j) => j !== i && word !== edited[j])) return;
    const pair = [original[i], edited[i]].map(word => word.replace(/^[“"'(]+|[”"'),.!?।]+$/gu, ""));
    if (pair[0] === pair[1] || pair.some(word =>
      !/^\p{L}[\p{L}\p{M}]{1,39}$/u.test(word) ||
      protectedWords.has(word.toLowerCase()) || [...segmenter.segment(word)].length !== 1)) return;
    if (spellingVariant(...pair)) return pair;
  }
  // Align only spelling edits. A change to the surrounding words, punctuation,
  // order or numbers makes the whole multi-name edit ineligible for learning.
  function nameEdits(before, after) {
    const split = s => s.match(/[\p{L}\p{M}]+|[^\p{L}\p{M}]+/gu) || [];
    const a = split(before), b = split(after), pairs = [];
    let i = 0, j = 0;
    while (i < a.length && j < b.length) {
      if (a[i] === b[j]) { i++; j++; continue; }
      if (!/^[A-Z][a-z]{2,30}$/.test(b[j])) return [];
      if (a[i+1] === " " && joinedName(a[i] + " " + a[i+2], b[j])) {
        pairs.push([a[i] + " " + a[i+2], b[j]]);
        i += 3;
      } else {
        if (!/^[A-Z][a-z]{2,30}$/.test(a[i]) || phoneticNorm(a[i])[0] !== phoneticNorm(b[j])[0] ||
            !correction(a[i], b[j])) return [];
        pairs.push([a[i++], b[j]]);
      }
      j++;
    }
    if (i !== a.length || j !== b.length || pairs.length > 10 ||
        pairs.some(([h, s]) => b.includes(h) || a.includes(s))) return [];
    return pairs;
  }
  function learnEdits(lines, fields, undo) {
    if (!learning()) return;
    const edits = new Map();
    fields.forEach((field, i) => {
      if (suggestions(lines[i].text).some(m => undo.has(m.heard))) return;
      const baseline = field.defaultValue;
      if (field.value === baseline) return;
      // A manually reverted replacement should not recur on the next recording.
      for (const m of suggestions(lines[i].text)) {
        if (m.auto && field.value.search(m.pattern) >= 0 && baseline.search(m.pattern) < 0)
          removeTerm(m.heard);
      }
      const pair = correction(lines[i].text, field.value) || correction(baseline, field.value);
      for (const [heard, saved] of pair ? [pair] : nameEdits(baseline, field.value)) {
        const key = heard.toLowerCase();
        edits.set(key, edits.has(key) && edits.get(key)?.[1] !== saved ? null : [heard, saved]);
      }
    });
    for (const [key, pair] of edits) {
      if (!pair) continue;
      const [heard, saved] = pair;
      const mode = learnMode(heard, saved) || "auto";
      const known = vocabulary().find(([h]) => h.toLowerCase() === key);
      if (known && (!["auto", "suggest"].includes(known[2]) || known[1] === saved)) continue;
      saveTerm(heard, saved, mode);
    }
  }
  // Only learn a spelling from a successful, owner-only review of a
  // recording. A new assignment or deadline must never become vocabulary.
  function learnOwner(item, next) {
    if (!learning() || !item?.uncertain || !item.source || item.kind !== "Action items" ||
        next.kind !== item.kind || item.text !== next.text) return;
    const [heard, deadline, extra] = (item.detail || "").split(" · ");
    const [saved, after, more] = next.detail.split(" · ");
    if (deadline !== after || extra !== undefined || more !== undefined ||
        !/^[A-Z][a-z]{1,30}(?: [A-Z][a-z]{1,30})?$/.test(heard) ||
        !/^[A-Z][a-z]{2,30}$/.test(saved) || phoneticNorm(heard)[0] !== phoneticNorm(saved)[0] ||
        !correction(heard, saved) || vocabulary().some(([h]) => h.toLowerCase() === heard.toLowerCase())) return;
    saveTerm(heard, saved, learnMode(heard, saved) || "auto");
  }
  function removeTerm(heard) {
    if (!WM.prefs().private) WM.set("vocabulary", vocabulary().filter(([h]) => h !== heard));
  }
  function forget(heard, saved) {
    if (learning()) WM.set("termPairs", pending().filter(([h, s]) =>
      h.toLowerCase() !== heard.toLowerCase() || (saved && saved !== s)));
  }
  function drawPairs(list) {
    list.replaceChildren();
    for (const [heard, saved] of pending()) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn";
      button.textContent = heard + " → " + saved + " · Previous edit · Forget";
      button.onclick = () => { forget(heard, saved); drawTerms(); };
      list.append(button);
    }
  }
  by("learn-terms").onchange = function () {
    if (!WM.prefs().private && WM.set("learnTerms", this.checked) && !this.checked) WM.set("termPairs", []);
    drawTerms();
  };
  function drawTerms() {
    by("learn-terms").disabled = !segmenter;
    by("learn-terms").checked = learning();
    drawPairs(by("pending-terms"));
    by("vocab").hidden = WM.prefs().private;
    const list = by("terms");
    list.replaceChildren();
    for (const [heard, saved, mode] of vocabulary()) {
      const remove = document.createElement("button");
      remove.className = "btn";
      remove.textContent = heard + " → " + saved + (mode === "auto" ? " · Learned" : mode === "suggest" ? " · Suggested" : "") + " · Remove";
      remove.onclick = () => {
        removeTerm(heard);
        drawTerms();
      };
      list.append(remove);
    }
  }
  by("preferences").addEventListener("toggle", drawTerms);
  by("save-term").onclick = () => {
    const heard = by("heard-term").value.trim(), saved = by("saved-term").value.trim();
    if (saveTerm(heard, saved)) {
      by("heard-term").value = by("saved-term").value = "";
      drawTerms();
    }
  };
  function saveTerm(heard, saved, mode) {
    if (WM.prefs().private || !heard || !saved || heard === saved) return WM.toast("Enter two different spellings.");
    const terms = vocabulary().filter(([h]) => h.toLowerCase() !== heard.toLowerCase());
    if (terms.length >= 200) return WM.toast("Remove a spelling before adding another.");
    if (!WM.set("vocabulary", [...terms, mode ? [heard, saved, mode] : [heard, saved]])) return false;
    forget(heard);
    return true;
  }
  function suggestions(text) {
    const terms = vocabulary();
    const matches = terms.flatMap(([heard, saved, mode]) => {
      if ((mode === "auto" || mode === "suggest") && (!learning() || !learnMode(heard, saved))) return [];
      const literal = heard.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const pattern = new RegExp("(?<![\\p{L}\\p{M}\\p{N}])" + literal + "(?![\\p{L}\\p{M}\\p{N}])", mode === "auto" || mode === "suggest" ? "gu" : "giu");
      return text.search(pattern) < 0 ? [] : [{ heard, saved, pattern, auto: mode === "auto" }];
    });
    // A new variant is a suggestion only. Never silently merge two people.
    if (learning()) {
      const names = [...new Set(terms.map(t => t[1]).filter(s => /^[A-Z][a-z]{3,29}$/.test(s)))];
      for (const hit of text.matchAll(/(?<![\p{L}\p{M}\p{N}])[A-Z][a-z]{3,29}(?![\p{L}\p{M}\p{N}])/gu)) {
        const heard = hit[0];
        if (names.includes(heard) || terms.some(t => t[0] === heard) || matches.some(m => m.heard === heard) ||
            protectedWords.has(heard.toLowerCase())) continue;
        const options = names.filter(n => phoneticNorm(n)[0] === phoneticNorm(heard)[0]
          && !text.includes(n) && correction(heard, n));
        if (options.length === 1) matches.push({heard, saved:options[0], auto:false, variant:true,
          pattern:new RegExp("(?<![\\p{L}\\p{M}\\p{N}])"+heard+"(?![\\p{L}\\p{M}\\p{N}])","u")});
      }
    }
    return matches;
  }
  function remember() {
    if (WM.prefs().private) return;
    try {
      const saved = JSON.parse(localStorage.getItem(key) || "{}");
      saved[this.id] = this.type === "checkbox" ? this.checked : this.value;
      localStorage.setItem(key, JSON.stringify(saved));
    } catch { /* Storage can be blocked. */ }
  }
  // A paired backend must never receive the profile saved on localhost.
  const localVoice = () => VoiceStore.local && !state.remote;
  const ready = "Ready · Saved in this browser on this Mac.";
  let savedVoice = false, voiceVersion = 0;
  const changes = VoiceStore.local && window.BroadcastChannel ? new BroadcastChannel("wingman-voice") : null;
  let voiceProfile = "", capture;
  function voiceStatus(message) {
    by("voice-status").textContent = message;
    by("voice-sample").textContent = capture ? "Cancel sample" : (voiceProfile || savedVoice) ? "Forget my voice" : "Record 12 seconds";
  }
  function releaseVoice(job) {
    clearTimeout(job.timer);
    job.stream?.getTracks().forEach(track => track.stop());
    if (job.context && job.context.state !== "closed") job.context.close().catch(() => {});
  }
  function resetVoice() {
    voiceVersion++;
    savedVoice = false;
    if (capture) releaseVoice(capture);
    capture = null;
    voiceProfile = "";
    voiceStatus("No voice sample in this tab.");
  }
  async function restoreVoice() {
    resetVoice();
    if (!localVoice() || !state.voice_match) return;
    const version = voiceVersion;
    try {
      const stored = await VoiceStore.load();
      if (version !== voiceVersion) return;
      savedVoice = !!stored;
      voiceStatus(savedVoice ? ready : "No voice profile saved.");
    } catch {
      if (version === voiceVersion) {
        savedVoice = true;
        voiceStatus("Cannot read the saved profile. Forget it to enroll again.");
      }
    }
  }
  if (changes) changes.onmessage = () => restoreVoice();
  window.addEventListener("pageshow", e => { if (e.persisted) restoreVoice(); });
  by("preferences").addEventListener("close", () => { if (capture) resetVoice(); });
  window.addEventListener("pagehide", resetVoice);
  by("voice-sample").onclick = async () => {
    if (capture || voiceProfile) return resetVoice();
    if (savedVoice) {
      try {
        await VoiceStore.clear();
        resetVoice();
        changes?.postMessage("changed");
        voiceStatus("Voice profile removed from this browser.");
      } catch {
        voiceStatus("Couldn’t remove the profile. Try again or clear site data.");
      }
      return;
    }
    voiceVersion++;
    if (WM.prefs().private) return voiceStatus("Voice matching is paused in private mode.");
    const job = capture = {};
    voiceStatus("Waiting for microphone permission…");
    try {
      const device = by("mic").value;
      job.stream = await navigator.mediaDevices.getUserMedia({
        audio: device ? { deviceId: { exact: device } } : true,
      });
      if (capture !== job) return releaseVoice(job);
      const ctx = job.context = new AudioContext({ sampleRate: 16000 });
      await ctx.audioWorklet.addModule("/captions-worklet.js");
      if (capture !== job) return;
      const input = new AudioWorkletNode(ctx, "caption-input", { channelCount: 1, channelCountMode: "explicit" });
      const pcm = new Float32Array(12 * 16000);
      let offset = 0;
      job.timer = setTimeout(() => {
        if (capture === job) {
          resetVoice();
          voiceStatus("Microphone timed out. Check your input and retry.");
        }
      }, 20000);
      input.port.onmessage = async ({ data }) => {
        if (capture !== job || offset >= pcm.length) return;
        pcm.set(data, offset);
        offset += data.length;
        voiceStatus("Speak naturally · " + Math.ceil((pcm.length - offset) / 16000) + " seconds left");
        if (offset < pcm.length) return;
        releaseVoice(job);
        voiceStatus("Checking the sample on your Mac…");
        try {
          const result = await request("/api/voice-sample", { method: "POST", body: wav(pcm) });
          if (capture !== job) return;
          capture = null;
          if (!result.profile || WM.prefs().private) return resetVoice();
          if (localVoice()) {
            const version = voiceVersion;
            by("voice-sample").disabled = true;
            try {
              await VoiceStore.save(result.profile);
              changes?.postMessage("changed");
              if (version !== voiceVersion) return;
              savedVoice = true;
            } catch {
              if (version !== voiceVersion) return;
              voiceProfile = result.profile;
            } finally {
              by("voice-sample").disabled = false;
            }
          } else voiceProfile = result.profile;
          by("speech-speakers").checked = true;
          remember.call(by("speech-speakers"));
          voiceStatus(savedVoice ? ready : localVoice()
            ? "Ready in this tab only. Browser storage unavailable."
            : "Ready for review in this tab. Look for “Possibly you” after recording.");
        } catch (error) {
          if (capture !== job) return;
          resetVoice();
          voiceStatus(error.message);
        }
      };
      ctx.createMediaStreamSource(job.stream).connect(input).connect(ctx.destination);
      await ctx.resume();
    } catch (error) {
      if (capture !== job) return;
      resetVoice();
      voiceStatus("Couldn’t capture a sample. Check the microphone and permissions.");
    }
  };
  function configure(status) {
    by("voice-setup").hidden = !(status.voice_match && status.speakers);
    // Carry forward unambiguous, previously accepted single edits on upgrade.
    const legacy = pending();
    for (const [heard, saved] of legacy) {
      const key = heard.toLowerCase();
      if (legacy.filter(([h]) => h.toLowerCase() === key).length !== 1 ||
          vocabulary().some(([h]) => h.toLowerCase() === key) || !correction(heard, saved)) continue;
      if (!saveTerm(heard, saved, "auto")) break;
    }
    state = status;
    if (localVoice()) by("voice-info").textContent =
      "The 12-second sample is temporary. This browser saves your voice profile locally for future reviews on this Mac. Anyone using this browser profile can use it. Private mode pauses matching. Forget my voice removes it. A match cannot approve actions.";
    restoreVoice();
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
    const headers = {};
    if (!preview && opts.speakers && !WM.prefs().private) {
      let profile = voiceProfile;
      const version = voiceVersion;
      if (localVoice() && !profile) {
        try { profile = await VoiceStore.load(); }
        catch { WM.toast("Voice profile unavailable. Using anonymous speakers."); }
      }
      if (version === voiceVersion && profile && !WM.prefs().private)
        headers["X-Wingman-Voice"] = profile;
    }
    return request("/api/transcribe?" + query, { method: "POST", headers, body: wav(pcm) });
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
        const checked = report.verification.checked_ids;
        heading.textContent = Array.isArray(checked)
          ? "Whisper Turbo · Rechecked " + checked.length + " of " + (report.primary_segments || report.segments).length + " lines"
          : "Compare with Whisper Turbo";
        comparison.append(heading);
        for (const segment of report.verification.segments) {
          const passage = document.createElement("p");
          passage.textContent = (Number.isFinite(segment.start_ms) ? time(segment.start_ms) + " · " : "") + segment.text;
          comparison.append(passage);
        }
        body.append(comparison);
      }
      let fallback;
      if (report.primary_segments) {
        const original = document.createElement("details");
        const heading = document.createElement("summary");
        heading.textContent = "Original Qwen transcript";
        original.append(heading);
        for (const segment of report.primary_segments) {
          const passage = document.createElement("p");
          passage.textContent = time(segment.start_ms) + " · " + segment.text;
          original.append(passage);
        }
        const restore = document.createElement("button");
        restore.className = "btn";
        restore.textContent = "Use original transcript and reset edits";
        restore.onclick = () => {
          fallback = {...report, segments: report.primary_segments, primary_segments: null};
          dialog.close();
        };
        original.append(restore);
        body.append(original);
      }
      const undo = new Set();
      const fields = report.segments.map((line) => {
        const label = document.createElement("label");
        const info = document.createElement("span");
        info.textContent = [time(line.start_ms), line.language, line.speaker, line.possible_owner && "Possibly you", ...line.warnings]
          .filter(Boolean)
          .join(" · ");
        if (line.warnings.length) info.className = "speech-warning";
        const input = document.createElement("textarea");
        input.value = line.text;
        input.rows = Math.min(8, Math.max(2, Math.ceil(line.text.length / 40)));
        input.dir = "auto";
        label.append(info, input);
        body.append(label);
        if (line.original_text && line.original_text !== line.text) {
          const restore = document.createElement("button");
          restore.className = "btn";
          restore.textContent = "Restore original amount";
          restore.onclick = () => {
            const amount = line.text.match(/₹[\d,]+(?=[.!?]?\s*$)/u);
            if (!amount) return;
            const original = line.original_text.slice(amount.index).replace(/[.!?]?\s*$/, "");
            const at = input.value.lastIndexOf(amount[0]);
            if (at >= 0 && /^[.!?]?\s*$/.test(input.value.slice(at + amount[0].length))) {
              input.setRangeText(original, at, at + amount[0].length, "preserve");
              trackChanges();
              restore.remove();
            } else WM.toast("Amount already edited. Check the final wording.");
          };
          body.append(restore);
        }
        const matches = suggestions(line.text);
        const learned = matches.filter(m => m.auto);
        // Track each occurrence so Undo never changes an already-correct name.
        let spans = learned.flatMap(m => [...line.text.matchAll(m.pattern)]
          .map(hit => ({ ...m, start: hit.index }))).sort((a,b) => a.start - b.start || b.heard.length - a.heard.length);
        let boundary = 0;
        spans = spans.filter(span => {
          if (span.start < boundary) return false;
          boundary = span.start + span.heard.length;
          return true;
        });
        let delta = 0;
        for (const span of spans) {
          span.start += delta;
          input.setRangeText(span.saved, span.start, span.start + span.heard.length, "preserve");
          delta += span.saved.length - span.heard.length;
        }
        let previous = input.defaultValue = input.value;
        function trackChanges() {
          const next = input.value;
          if (previous === next) return;
          let start = 0, end = previous.length, shift = next.length - end;
          while (start < end && previous[start] === next[start]) start++;
          while (end > start && end + shift > start && previous[end-1] === next[end+shift-1]) end--;
          spans = spans.filter(span => {
            if (span.start >= end) { span.start += shift; return true; }
            return span.start + span.saved.length <= start;
          });
          previous = next;
        }
        input.addEventListener("input", trackChanges);
        const candidate = line.surname_candidate;
        if (candidate && /^\p{Script=Devanagari}{2,40}$/u.test(candidate.heard) &&
            /^[A-Z][a-z]{1,39}$/.test(candidate.suggested) &&
            !matches.some(m => m.heard === candidate.heard)) {
          const context = " " + candidate.heard + " के साथ";
          const apply = document.createElement("button");
          apply.type = "button";
          apply.className = "btn";
          apply.textContent = "Use " + candidate.suggested + " for " + candidate.heard;
          apply.onclick = () => {
            const at = input.value.indexOf(context);
            if (at < 0 || at !== input.value.lastIndexOf(context))
              return WM.toast("Check the edited name in the transcript.");
            input.setRangeText(candidate.suggested, at + 1, at + 1 + candidate.heard.length, "preserve");
            trackChanges();
            apply.remove();
          };
          body.append(apply);
        }
        for (const { heard, saved, pattern, auto } of matches) {
          const apply = document.createElement("button");
          apply.className = "btn";
          if (auto) {
            if (!spans.some(span => span.heard === heard)) continue;
            apply.textContent = heard + " → " + saved + " · Undo";
            apply.onclick = () => {
              undo.add(heard);
              for (const button of body.querySelectorAll("[data-learned]")) {
                if (button.dataset.learned === heard) button.remove();
              }
              for (const field of fields) field.revertLearned(heard);
            };
            apply.dataset.learned = heard;
            body.append(apply);
            continue;
          }
          apply.textContent = "Use " + saved + " for " + heard;
          apply.onclick = () => {
            input.value = input.value.replace(pattern, () => saved);
            trackChanges();
            apply.remove();
          };
          body.append(apply);
        }
        input.revertLearned = heard => {
          trackChanges();
          for (const span of [...spans].reverse()) {
            if (span.heard !== heard) continue;
            input.setRangeText(heard, span.start, span.start + span.saved.length, "preserve");
            trackChanges();
          }
        };
        return input;
      });
      const optedIn = learning();
      let result = null;
      by("speech-accept").textContent = WM.prefs().private ? "Preview note" : "Create notes";
      by("speech-accept").onclick = () => {
        const segments = fields.flatMap((field, i) =>
          field.value.trim() ? [{ ...report.segments[i], text: field.value.trim() }] : [],
        );
        if (!segments.length) return WM.toast("Keep at least one line or discard this recording.");
        result = segments;
        if (optedIn && learning()) {
          learnEdits(report.segments, fields, undo);
          for (const heard of undo) removeTerm(heard);
        }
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
        resolve(fallback ? review(fallback, blob) : result);
      };
      dialog.showModal();
      dialog.scrollTop = 0;
    });
  }
  function learnPair(heard, saved) {
    const mode = learnMode(heard, saved);
    if (!learning() || !heard || !saved || heard === saved || !mode) return false;
    if (vocabulary().some(([h]) => h.toLowerCase() === heard.toLowerCase())) return false;
    return saveTerm(heard, saved, mode);
  }
  return { configure, suggestions, learnOwner, learnPair, options, run, start, pause, stop, review };
})();
