"use strict";
window.WM = (() => {
  const by = (id) => document.getElementById(id);
  const prefix = "wingman.ui.",
    sheet = by("sheet");
  const esc = (value) =>
    String(value ?? "").replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
    );
  const icon = (name) =>
    lucide.createElement(
      lucide.icons[name.replace(/(^|-)(\w)/g, (_, gap, c) => c.toUpperCase())] || lucide.icons.Circle,
      { "aria-hidden": "true" },
    ).outerHTML;
  document.querySelectorAll("[data-i]").forEach((el) => {
    const tmp = document.createElement("template");
    tmp.innerHTML = icon(el.dataset.i);
    const svg = tmp.content.firstChild;
    if (el.id) svg.id = el.id;
    el.replaceWith(svg);
  });
  by("nav").innerHTML = [
    ["record", "house", "Home"],
    ["notes", "notebook-text", "Notes"],
    ["memory", "brain", "Memory"],
    ["activity", "activity", "Activity"],
    ["reminders", "bell", "Reminders"],
  ]
    .map(([k, i, n]) => `<a href="#${k}">${icon(i)}${n}</a>`)
    .join("");
  let timer;
  function toast(text) {
    const t = by("toasts");
    const parent = document.querySelector("dialog[open]") || document.body;
    if (t.parentNode !== parent) parent.append(t);
    t.textContent = text;
    clearTimeout(timer);
    timer = setTimeout(() => {
      t.textContent = "";
      document.body.append(t);
    }, 3900);
  }
  function get(k, fallback) {
    try {
      return JSON.parse(localStorage.getItem(prefix + k)) ?? fallback;
    } catch {
      return fallback;
    }
  }
  function set(k, v) {
    try {
      localStorage.setItem(prefix + k, JSON.stringify(v));
      return true;
    } catch {
      toast("Storage unavailable. Changes may be lost on reload.");
      return false;
    }
  }
  const services = {
    gmail: "Gmail",
    calendar: "Calendar",
    drive: "Drive & documents",
    whatsapp: "WhatsApp",
    spotify: "Spotify",
    web: "Web & YouTube",
    phone: "Calls & SMS",
    shopping: "Shopping & food",
    rides: "Rides & maps",
  };
  const defaults = {
    private: false,
    speech: "balanced",
    voice: false,
    continuous: false,
    liveQA: false,
    questions: false,
    discover: true,
    integrations: Object.fromEntries(Object.keys(services).map((k) => [k, false])),
    name: "Siddharth",
    rate: 1,
    locale: "en-IN",
    lead: 180,
    focusUntil: 0,
    voiceId: "",
    device: false,
  };
  const stored = get("prefs", {});
  const pref = { ...defaults, ...stored, integrations: { ...defaults.integrations, ...stored.integrations } };
  try {
    pref.questions = localStorage.getItem("wingman.questions") === "true";
  } catch {}
  function prefs() {
    return pref;
  }
  function update(change) {
    if (change.integrations) change.integrations = { ...pref.integrations, ...change.integrations };
    if ("private" in change && change.private !== pref.private) {
      speechSynthesisSafe()?.cancel();
      window.Assistant?.stop();
      window.Vault?.stop();
      window.Assistant?.clear();
      window.Vault?.clear();
    }
    Object.assign(pref, change);
    set("prefs", pref);
    by("profile").textContent = pref.name.trim().slice(0, 1).toUpperCase() || "W";
    by("questions").checked = pref.questions;
    if ("questions" in change)
      try {
        localStorage.setItem("wingman.questions", String(change.questions));
      } catch {}
    by("private-toggle").setAttribute("aria-checked", String(pref.private));
    by("privacy-line").textContent = pref.private
      ? "Private session · Notes disappear when closed"
      : "Notes only · Record with permission";
    document.body.classList.toggle("private", pref.private);
    window.DevRuns?.refresh();
    if (!pref.voice) speechSynthesisSafe()?.cancel();
  }
  function speechSynthesisSafe() {
    return window.speechSynthesis;
  }
  function speak(text) {
    if (!speechSynthesisSafe()) return toast("Voice playback is unavailable in this browser.");
    const u = new SpeechSynthesisUtterance(String(text));
    u.lang = pref.locale;
    u.rate = Number(pref.rate);
    const voice = speechSynthesis.getVoices().find((v) => v.localService && v.voiceURI === pref.voiceId);
    if (voice) u.voice = voice;
    u.onerror = (e) => {
      if (!["canceled", "interrupted"].includes(e.error))
        toast("Voice unavailable. Check your device audio.");
    };
    speechSynthesis.cancel();
    speechSynthesis.speak(u);
  }
  function close() {
    for (const d of document.querySelectorAll("dialog[open]")) d.close();
  }
  function modal(title, html) {
    document.body.append(by("toasts"));
    sheet.innerHTML = `<div class="modal-title"><h2 id="sheet-title">${esc(title)}</h2><button class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>${html}`;
    if (!sheet.open) sheet.showModal();
    sheet.scrollTop = 0;
    return sheet;
  }
  for (const d of document.querySelectorAll("dialog")) {
    d.addEventListener("click", (e) => {
      if (e.target.closest("[data-close]")) d.close();
      if (e.target === d) {
        const b = d.getBoundingClientRect();
        if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) d.close();
      }
    });
    d.addEventListener("close", () => {
      document.body.append(by("toasts"));
      if (!d.open && d === sheet) sheet.replaceChildren();
    });
  }
  function setting(i, t, sub, act, checked) {
    const toggle = checked !== undefined;
    return `<button type="button" class="setting" data-action="${esc(act)}" ${toggle ? 'role="switch" aria-checked="' + Boolean(checked) + '"' : ""}><span class="setting-icon">${icon(i)}</span><span class="grow"><strong>${esc(t)}</strong><small>${esc(sub)}</small></span>${toggle ? '<span class="toggle-track"></span>' : icon("chevron-right")}</button>`;
  }
  function list(title, rows, caption = "") {
    modal(
      title,
      (caption ? `<p class="subtle">${esc(caption)}</p>` : "") +
        `<div class="setting-list">${rows.map((args) => setting(...args)).join("")}</div>`,
    );
  }
  function inputSelect(id, label, values, current) {
    return `<label>${esc(label)}<select id="wm-${id}">${values.map(([v, n]) => `<option value="${esc(v)}" ${String(v) === String(current) ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>`;
  }
  function bindSelect(id, number = false) {
    by("wm-" + id).onchange = (e) => update({ [id]: number ? Number(e.target.value) : e.target.value });
  }
  function form(title, fields, submit, handler) {
    modal(
      title,
      `<form class="stack" id="wm-form">${fields}<button class="btn primary" type="submit">${esc(submit)}</button></form>`,
    );
    by("wm-form").onsubmit = (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target));
      handler(data);
    };
  }
  function confirm(title, text, button, fn) {
    modal(
      title,
      `<p>${esc(text)}</p><div class="row"><button class="btn" data-close>Cancel</button><button class="btn danger" id="confirm-go">${esc(button)}</button></div>`,
    );
    by("confirm-go").onclick = () => {
      close();
      fn();
    };
  }
  function enablePrivate() {
    if (window.Recorder?.busy) return toast("Finish or discard the recording first.");
    const to = !pref.private;
    update({ private: to });
    close();
    window.Recorder?.redraw();
    toast(
      to
        ? "Private mode on. New session content is temporary."
        : "Private mode off. Temporary session cleared.",
    );
  }
  function action(key) {
    if (key.startsWith("service-")) {
      const id = key.slice(8);
      update({ integrations: { [id]: !pref.integrations[id] } });
      return action("integrations");
    }
    if (key.startsWith("switch-")) {
      const field = key.slice(7);
      update({ [field]: !pref[field] });
      const el = sheet.querySelector('[data-action="' + key + '"]');
      el?.setAttribute("aria-checked", String(pref[field]));
      return;
    }
    switch (key) {
      case "profile":
        form(
          "Your profile",
          `<div class="row"><span class="avatar">${esc(pref.name.slice(0, 1))}</span><div>Local profile<br><small>Stored only in this browser</small></div></div><label>Display name<input required maxlength="48" name="name" value="${esc(pref.name)}"></label><button type="button" class="btn" data-action="owner">Owner verification preview</button>`,
          "Save profile",
          (d) => {
            if (!d.name.trim()) return;
            update({ name: d.name.trim() });
            close();
          },
        );
        break;
      case "mac":
        return Recorder.pairMac();
      case "settings":
        list("Settings", [
          ...(location.origin === "https://accessory-five.vercel.app"
            ? [["laptop", "Mac backend", "Pair, test or disconnect your Mac", "mac"]]
            : []),
          ["flask-conical", "Try a workflow", "Explore features with sample data", "demo"],
          ["mic", "Recording", "Microphone, transcription and questions", "recording"],
          ["volume-2", "Voice & conversation", "Speech, interruptions and live answers", "speech"],
          ["bell", "Reminders & focus", "Lead times, temporary rules and suggestions", "focus"],
          ["blocks", "Connected apps", "Simulate permissions for nine services", "integrations"],
          ["headphones", "Accessory & audio", "Pairing preview and playback check", "device"],
          ["fingerprint", "Owner verification", "Try a voice approval scenario", "owner"],
          ["shield-check", "Privacy & storage", "Private sessions, export and deletion", "privacy"],
        ]);
        break;
      case "demo":
        list(
          "Try a workflow",
          [
            [
              "notebook-text",
              "Review a planning session",
              "Sample decisions, questions, owners and deadlines",
              "examples",
            ],
            [
              "scan-line",
              "Test live assistance",
              "Change topics, correct a budget or stay silent",
              "go-copilot",
            ],
            ["brain", "Resolve a disputed fact", "Browse personal memory and test conflicts", "try-conflict"],
            ["files", "Compare sources", "Find where the brief and email disagree", "try-compare"],
            ["mail", "Explore an inbox", "Ask about Deepraj’s emails and follow up", "try-inbox"],
            ["send", "Approve a draft", "Try missing permissions, editing and confirmation", "try-draft"],
            [
              "alarm-clock",
              "Recover a missed deadline",
              "Prepare an extension request for review",
              "try-deadline",
            ],
            ["activity", "Review command history", "Search tasks and inspect outcomes", "go-activity"],
            ["settings", "Explore all settings", "Voice, focus, access and privacy", "settings"],
          ],
          "The recorder uses real speech recognition. Assistant tools and device connections are simulations. No messages, bookings or purchases leave this page.",
        );
        break;
      case "try-inbox":
      case "try-draft":
        close();
        Assistant.ask(
          key === "try-inbox"
            ? "Analyse all the emails I sent Deepraj last week"
            : "Draft an email to Deepraj about finishing the hardware by Friday",
        );
        break;
      case "try-conflict":
        close();
        if (location.hash === "#memory") Vault.example();
        else {
          window.addEventListener(
            "hashchange",
            () => {
              if (location.hash === "#memory") Vault.example();
            },
            { once: true },
          );
          location.hash = "memory";
        }
        break;
      case "try-compare":
        close();
        Assistant.ask("Compare Deepraj’s email with the hardware brief");
        break;
      case "try-deadline":
        close();
        Planner.sample();
        break;
      case "examples":
        window.Recorder.sample();
        break;
      case "recording":
        close();
        window.Recorder.settings();
        break;
      case "private":
        enablePrivate();
        break;
      case "speech": {
        const voices = speechSynthesisSafe()?.getVoices() || [];
        modal(
          "Voice & conversation",
          inputSelect(
            "speech",
            "Communication",
            [
              ["minimal", "Minimal · Only on request"],
              ["balanced", "Balanced · Results and blockers"],
              ["detailed", "Detailed · Read results and drafts"],
            ],
            pref.speech,
          ) +
            inputSelect(
              "locale",
              "Playback language",
              [
                ["en-IN", "English · India"],
                ["hi-IN", "Hindi"],
                ["en-US", "English · US"],
                ["en-GB", "English · UK"],
              ],
              pref.locale,
            ) +
            inputSelect(
              "voiceId",
              "Voice",
              [
                ["", "System default"],
                ...voices.filter((v) => v.localService).map((v) => [v.voiceURI, v.name + " · " + v.lang]),
              ],
              pref.voiceId,
            ) +
            inputSelect(
              "rate",
              "Speaking speed",
              [
                [0.8, "Slower"],
                [1, "Normal"],
                [1.25, "Faster"],
              ],
              pref.rate,
            ) +
            "<div>" +
            setting(
              "volume-2",
              "Spoken responses",
              "Uses the current audio output. Wear headphones for privacy.",
              "switch-voice",
              pref.voice,
            ) +
            setting(
              "bell",
              "Repeat blocked requests once",
              "After 30 seconds in Assistant, when spoken responses are on.",
              "switch-repeat",
              pref.repeat,
            ) +
            setting(
              "messages-square",
              "Continuous conversation",
              "Speak follow-up replies when voice is on. The mic still starts only on request.",
              "switch-continuous",
              pref.continuous,
            ) +
            setting(
              "globe",
              "Live general answers",
              "Offer a public fact in co-pilot examples. Tap to reveal.",
              "switch-liveQA",
              pref.liveQA,
            ) +
            '</div><button class="btn" data-action="sound">Test voice</button>',
        );
        ["locale", "voiceId", "speech"].forEach((id) => bindSelect(id));
        bindSelect("rate", true);
        break;
      }
      case "sound":
        speak(
          pref.locale === "hi-IN" ? "नमस्ते, मैं विंगमैन हूँ।" : "Hi, I’m Wingman. Your audio is working.",
        );
        break;
      case "integrations":
        list(
          "Connected apps",
          Object.entries(services).map(([k, name]) => [
            {
              gmail: "mail",
              drive: "file-text",
              calendar: "calendar-days",
              web: "globe",
              whatsapp: "message-circle",
              phone: "phone",
              spotify: "music",
              shopping: "shopping-bag",
              rides: "car",
            }[k],
            name,
            pref.integrations[k] ? "Simulated access allowed" : "Simulated access off",
            "service-" + k,
            pref.integrations[k],
          ]),
          "Preview permissions only. These controls never sign in or access real accounts. Sending and spending still require review.",
        );
        break;
      case "device":
        list(
          "Accessory & audio",
          [
            [
              "headphones",
              "Wingman One",
              pref.device ? "Demo paired · Tap to disconnect" : "Simulate Bluetooth pairing",
              "pair",
            ],
            ["volume-2", "Check output", "Play a short sample on this device", "sound"],
            ["mic", "Audio input", "Select a browser microphone", "recording"],
            ["scan-line", "Test the tap control", "Open a live cue scenario", "go-copilot"],
          ],
          "Accessory preview. Pair real earphones in your device settings. Browser audio follows your system output.",
        );
        break;
      case "pair":
        update({ device: !pref.device });
        action("device");
        break;
      case "owner":
        list(
          "Owner verification",
          [
            ["audio-lines", "Try voice enrolment", "Walk through a sample voice setup", "enrol"],
            ["user-check", "Owner says yes", "Simulate a matching voice and valid consent", "owner-ok"],
            ["user-x", "Another person says yes", "Simulate a rejected confirmation", "owner-no"],
            ["clock", "Approval expires", "Simulate a late response", "owner-late"],
          ],
          "Simulation only. No voiceprint is created. A real purchase would require device authentication.",
        );
        break;
      case "owner-ok":
      case "owner-no":
      case "owner-late":
        modal(
          "Approval check",
          `<p>${key === "owner-ok" ? "Owner matched in the sample. Approval applies only to this unchanged draft." : key === "owner-no" ? "Unknown speaker. The draft stays pending." : "Confirmation timed out. Ask for a fresh approval."}</p><button class="btn" data-action="owner">Try another response</button>`,
        );
        break;
      case "enrol":
      case "enrol2":
      case "enrol3": {
        const n = Number(key.at(-1)) || 1;
        modal(
          "Voice setup preview",
          `<span class="subtle">Sample ${n} of 3 · No audio captured</span><h2>“${["Wingman, start a conversation.", "What’s on my schedule today?", "Please read my latest note."][n - 1]}”</h2><button class="btn primary" data-action="${n < 3 ? "enrol" + (n + 1) : "owner"}">${n < 3 ? "Simulate sample" : "Finish preview"}</button>`,
        );
        break;
      }
      case "focus":
        Planner.focus();
        break;
      case "privacy":
        list(
          "Privacy & storage",
          [
            [
              "shield",
              "Private mode",
              "Temporary sessions. Settings and existing notes remain.",
              "private",
              pref.private,
            ],
            [
              "download",
              "Export saved data",
              "Download notes, preferences and app history as JSON",
              "export",
            ],
            [
              "trash-2",
              "Clear app data",
              "Remove saved data and legacy recordings from this browser",
              "wipe",
            ],
          ],
          "Data is stored in this browser without encryption or cloud sync. Each domain has its own storage. Never use sensitive data in a shared browser.",
        );
        break;
      case "export": {
        const data = { notes: window.Recorder.notes().map(({ transcript, ...n }) => n) };
        for (const k of Object.keys(localStorage))
          if (k.startsWith(prefix)) data[k.slice(prefix.length)] = get(k, null);
        const url = URL.createObjectURL(
          new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
        );
        const link = document.createElement("a");
        link.href = url;
        link.download = "wingman-export.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 5000);
        break;
      }
      case "wipe":
        confirm(
          "Clear Wingman data?",
          "All notes, activity, preferences, reminders, memory, the local voice profile and legacy audio from this app on this domain will be removed. This can’t be undone.",
          "Clear data",
          async () => {
            if (window.VoiceStore?.local) {
              try { await VoiceStore.clear(); }
              catch { return toast("Couldn’t remove the voice profile. Clear browser site data."); }
            }
            for (const k of Object.keys(localStorage))
              if (k.startsWith(prefix) || ["wingman.questions", "wingman.saved-recording-notes"].includes(k))
                localStorage.removeItem(k);
            const req = indexedDB.deleteDatabase("wingman-recordings");
            req.onsuccess = () => location.reload();
            req.onerror = req.onblocked = () =>
              toast("Close other tabs and clear site data to remove legacy audio.");
          },
        );
        break;
      default:
        if (key.startsWith("go-")) {
          close();
          location.hash = key.slice(3);
        }
    }
  }
  document.addEventListener("click", (e) => {
    const button = e.target.closest("[data-action]");
    if (button && (!button.closest(".page") || button.closest("#notes"))) action(button.dataset.action);
  });
  by("private-toggle").onclick = enablePrivate;
  update({});
  return {
    icon,
    esc,
    get,
    set,
    update,
    prefs,
    toast,
    speak,
    modal,
    close,
    action,
    setting,
    confirm,
    form,
    inputSelect,
    notes: () => window.Recorder?.notes() || [],
    openNote: (id) => Recorder.openNote(id),
    saveNote: (...args) => Recorder.saveNote(...args),
    recall: (q) => window.Vault?.recall(q) || [],
    remind: (...args) => Planner.remind(...args),
    mute: (m) => Planner.mute(m),
  };
})();
