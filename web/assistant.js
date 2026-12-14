(() => {
  "use strict";

  // Only the timeline is durable. The chat is a view onto turns in this session.
  const KEY = "activity";
  const apps = {
    gmail: ["Gmail", "mail"],
    calendar: ["Calendar", "calendar-days"],
    drive: ["Drive", "files"],
    whatsapp: ["WhatsApp", "message-circle"],
    spotify: ["Spotify", "music"],
    web: ["Web", "globe"],
    phone: ["Phone", "phone"],
    shopping: ["Shopping", "shopping-bag"],
    rides: ["Rides", "car"],
    notes: ["Notes", "notebook-text"],
    local: ["Wingman", "audio-lines"],
  };
  const states = {
    blocked: "Blocked",
    clarify: "Needs details",
    permission: "Needs access",
    draft: "Draft",
    confirm: "Needs approval",
    failed: "Failed",
    paused: "Paused",
    done: "Completed",
    cancelled: "Cancelled",
  };
  const examples = [
    ["gmail", "Find an email from Deepraj", "Find my emails from Deepraj"],
    ["notes", "Catch up on discussions", "What are my active discussions?"],
    ["drive", "Find the hardware brief", "Find the hardware brief in Drive"],
    ["calendar", "Plan a design review", "Schedule a design review for Friday at 4 PM"],
    ["whatsapp", "Message Deepraj", "WhatsApp Deepraj that I’ll send the specs by Friday"],
    ["spotify", "Play a focus mix", "Play my focus mix on Spotify"],
    ["web", "Look up SQLite", "Search the web for SQLite"],
    ["phone", "Call Deepraj", "Call Deepraj"],
    ["shopping", "Order a USB-C cable", "Order a USB-C cable"],
    ["rides", "Book a ride to the airport", "Book a ride to the airport"],
    ["drive", "Compare mail with a brief", "Compare Deepraj’s email with the hardware brief"],
    ["web", "Analyse a video", "How much music is in the sample YouTube video?"],
    ["local", "Practice focus mode", "Do not remind me about anything for two hours"],
    ["local", "Use a deadline rule", "Remind me 3 hours before this deadline"],
    ["local", "See this week’s email activity", "Show me all emails Wingman wrote this week"],
    ["local", "Try a failed lookup", "Simulate a failed Drive search for the hardware brief"],
    ["local", "Check task status", "What’s the status of my tasks?"],
  ];
  const $ = (selector) => document.querySelector(selector);
  const esc = (text) => WM.esc(String(text ?? ""));
  const icon = (name) => WM.icon(name);
  const date = (ms) =>
    new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const time = (ms) => new Date(ms).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  function dayKey(ms) {
    const d = new Date(ms);
    return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
  }
  const idle = (t) =>
    ["done", "cancelled", "blocked"].includes(t.state) || (t.personal && t.state === "clarify");
  const sample = (t) => !["local", "notes"].includes(t.app);
  const find = (id) => tasks.find((t) => t.id === id);
  const emptyFilters = () => ({ q: "", state: "", day: "", app: "" });
  let tasks = [],
    turns = [],
    current,
    privateMode,
    draftInput = "",
    filters = emptyFilters();
  let page,
    bound = false,
    recognition,
    speechTimer,
    speaking;

  function sync() {
    const mode = Boolean(WM.prefs().private);
    if (privateMode === mode) return;
    stop();
    privateMode = mode;
    tasks = mode ? [] : WM.get(KEY, []);
    if (!Array.isArray(tasks)) tasks = [];
    turns = [];
    current = null;
    filters = emptyFilters();
    draftInput = "";
  }

  function start(app, title, request, extra = {}) {
    return {
      id: crypto.randomUUID(),
      app,
      title,
      request,
      created: Date.now(),
      log: [],
      ...extra,
    };
  }

  function record(t, state, text, request = t.request) {
    t.state = state;
    t.revision = crypto.randomUUID();
    if (state !== "confirm") delete t.approval;
    if (
      ["permission", "failed", "confirm", "clarify", "blocked"].includes(state) &&
      WM.prefs().repeat &&
      WM.prefs().voice &&
      !privateMode
    ) {
      const version = t.log.length + 1;
      setTimeout(() => {
        const prefs = WM.prefs();
        if (
          prefs.focusUntil > Date.now() ||
          !prefs.repeat ||
          !prefs.voice ||
          prefs.private ||
          prefs.speech === "minimal" ||
          document.hidden ||
          $("#assistant").hidden ||
          document.querySelector("dialog[open]") ||
          recognition ||
          window.speechSynthesis?.speaking ||
          Date.now() - t.updated > 45000
        )
          return;
        if (t === find(current) && t.log.length === version && turns.at(-1)?.item === t.log.at(-1))
          promptIfNeeded(t);
      }, 30000);
    }
    t.updated = Date.now();
    const item = { at: t.updated, request, text, state, preview: t.preview };
    t.log.push(item);
    tasks = [t, ...tasks.filter((other) => other.id !== t.id)];
    if (!privateMode && !WM.prefs().private) {
      const latest = WM.get(KEY, []);
      tasks = [
        t,
        ...latest
          .filter((other) => other.id !== t.id)
          .map((other) => {
            const cached = find(other.id);
            return cached && cached.updated === other.updated ? cached : other;
          }),
      ];
      WM.set(KEY, tasks);
    }
    current = t.id;
    turns.push({ id: t.id, item });
  }

  function reply(request, text, links = []) {
    turns.push({ item: { request, text }, links });
  }

  function button(action, label, glyph, value = "", style = "btn") {
    return `<button type="button" class="${style}" data-wa="${action}" data-value="${esc(value)}"
      ${label ? "" : `title="${esc(action)}" aria-label="${esc(action)}"`}>
      ${glyph ? icon(glyph) : ""}${esc(label)}</button>`;
  }
  const chip = (text) => button("ask", text, null, text, "wa-chip");
  const badge = (t) => `<span class="wa-badge wa-${esc(t.state)}">${esc(states[t.state])}</span>`;
  const source = (t) => `${sample(t) ? "Sample · " : ""}${apps[t.app][0]}`;
  const taskButton = (t) => button("review", t.title, apps[t.app][1], t.id, "wa-chip");

  function preview(text) {
    return text ? `<div class="wa-preview">${esc(text)}</div>` : "";
  }
  function evidence(t) {
    if (t.personal) {
      const link = /^https:\/\/en\.wikipedia\.org\/wiki\//.test(t.url)
        ? `<a href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">Open Wikipedia source</a>`
        : "";
      return (
        link +
        (t.evidence ? `<details><summary>Sources and checks</summary>${preview(t.evidence)}</details>` : "")
      );
    }
    return t.evidence
      ? `<details><summary>Review sample sources</summary>${preview(t.evidence)}</details>`
      : "";
  }

  function actions(t, inSheet = false) {
    const act = (action, label, glyph, primary = false) =>
      button(action, label, glyph, t.id, primary ? "btn primary" : "btn");
    const parts = [];
    if (t.noteId) return act("openNote", "Open note", "notebook-text");
    if (t.personal) {
      if (t.state === "draft")
        return (
          act("edit", "Edit draft", "pencil") +
          act("download", "Download draft", "download", true) +
          act("cancel", "Discard", "x")
        );
      if (t.state === "clarify" && !inSheet)
        return (t.ref?.ids || [])
          .map((_, i) => chip(["First", "Second", "Third", "Fourth", "Fifth"][i] + " source"))
          .join("");
      if (t.state === "done" && !inSheet && !t.preview && t.ref?.ids.length && WingAgent.active)
        return chip("Summarize that") + chip("Draft a follow-up about that");
      return "";
    }
    if (t.state === "permission") {
      parts.push(
        act("allow", "Allow sample access", "check", true),
        button("integrations", "Integrations", "settings-2"),
      );
    } else if (t.state === "failed") {
      parts.push(act("retry", "Retry", "rotate-cw", true));
    } else if (t.state === "paused" || t.state === "cancelled") {
      parts.push(act("resume", "Resume", "play", true));
    } else if (t.state === "clarify") {
      if (inSheet) parts.push(act("continue", "Continue in chat", "arrow-up-right", true));
      else parts.push(...t.options.map(chip));
    } else if (t.state === "draft" || t.state === "confirm") {
      if (t.state === "draft") parts.push(act("propose", t.verb + "…", "arrow-up-right", true));
      else if (!inSheet)
        parts.push(
          act("voice", "Answer by voice", "mic", true),
          act("approve", "Yes, simulate " + t.verb.toLowerCase(), "check", true),
        );
      if (inSheet && t.state === "confirm")
        parts.push(act("continue", "Review in chat", "arrow-up-right", true));
      parts.push(act("edit", "Edit", "pencil"));
    } else if (t.state === "done" && t.thread && !t.preview) {
      if (inSheet) parts.push(act("continue", "Continue in chat", "arrow-up-right", true));
      else parts.push(chip("What did I promise?"), chip("What’s pending?"), chip("Draft a reply"));
    }
    if (!idle(t)) {
      if (t.state !== "paused") parts.push(act("pause", "Pause", "pause"));
      parts.push(act("cancel", t.state === "confirm" ? "No, cancel" : "Cancel", "x"));
    }
    return parts.join("");
  }

  function exampleList(all) {
    return `<div class="wa-examples ${all ? "wa-all" : ""}">${examples
      .slice(0, all ? examples.length : 4)
      .map(
        ([app, title, query]) => `<button type="button" data-wa="ask" data-value="${esc(query)}">
        <span class="wa-glyph">${icon(apps[app][1])}</span>
        <span><small>${app === "notes" ? "Your notes" : app === "local" ? "Wingman" : "Sample · " + apps[app][0]}</small>${esc(title)}</span>
        ${icon("arrow-up-right")}</button>`,
      )
      .join("")}</div>`;
  }

  function message(turn, i) {
    const t = find(turn.id);
    const { request, text, preview: content } = turn.item;
    const latest = t && t.log.at(-1) === turn.item;
    return `<article class="wa-turn">
      ${request ? `<p class="wa-request">${esc(request)}</p>` : ""}
      <div class="wa-answer">
        <div class="wa-meta">${icon(t ? apps[t.app][1] : "audio-lines")}
          <strong>${t ? source(t) : "Wingman"}</strong>
          ${latest ? badge(t) : ""}
          ${button("Read aloud", "", "volume-2", i, "icon-btn wa-read")}
        </div>
        <p>${esc(text)}</p>${preview(content || turn.detail)}
        ${latest ? evidence(t) : ""}
        <div class="wa-controls">
          ${latest && current === t.id ? actions(t) : ""}
          ${(turn.links || []).map(find).filter(Boolean).map(taskButton).join("")}
          ${t ? button("review", "Details", "history", t.id, "wa-chip") : ""}
        </div>
      </div>
    </article>`;
  }

  function chat() {
    const any = turns.length > 0 || WingAgent.active || WingAgent.busy;
    const open = tasks.filter((t) => !idle(t)).length;
    $("#assistant").innerHTML = `
      <div class="page-title"><h1>Assistant</h1>
        <div class="wa-controls">
          ${WM.prefs().continuous ? button("endTalk", "End conversation", "mic-off") : ""}
          ${open ? button("status", open + " open", "list-checks") : ""}
          ${any ? button("new", "New chat", "square-pen") : ""}
        </div>
      </div>
      <div class="wa-stage">
        ${
          any
            ? `<div class="wa-log" role="log" tabindex="0" aria-label="Conversation">
          ${turns.map(message).join("")}</div>`
            : `<div class="wa-welcome">
            <div class="wa-mark">${icon("audio-lines")}</div>
            <h2>What can I help with?</h2>
            <p>Ask about your notes or try a sample task.</p>
          </div>`
        }
        ${
          privateMode
            ? ""
            : `<div class="wa-controls agent-tools">
          ${WingAgent.busy ? button("abortLookup", "Cancel lookup", "x", "", "wa-chip") : button("sources", WingAgent.label(), "database", "", WingAgent.active ? "btn primary" : "wa-chip")}
          ${Recorder.agentReady && !WingAgent.busy ? button("article", "Wikipedia", "globe", "", "wa-chip") : ""}
          <small role="status">${WingAgent.busy ? "Checking evidence…" : WingAgent.active ? "Personal · " + Recorder.destination : ""}</small>
        </div>`
        }
        <form class="wa-compose">
          <textarea id="wa-question" rows="2" aria-label="Ask Wingman" maxlength="3000"
            placeholder="${any ? "Ask a follow-up or start a task…" : "Ask Wingman…"}">${esc(draftInput)}</textarea>
          <div class="wa-controls">
            ${WingAgent.active ? "" : button("examples", "Examples", "layout-grid", "", "wa-chip")}
            ${button("voice", "Voice check", "audio-lines", "", "wa-chip")}
            <span class="wa-spacer"></span>
            ${button("Dictate", "", "mic", "", "icon-btn")}
            <button class="icon-btn primary" aria-label="Send" title="Send" type="submit" ${draftInput.trim() ? "" : "disabled"}>${icon("arrow-up")}</button>
          </div>
          <div class="wa-listening" role="status"></div>
        </form>
        <div class="wa-foot">${icon(privateMode ? "lock" : "shield-check")}
          ${privateMode ? "Private · Activity stays in memory" : "Activity saved in this browser"} · ${WingAgent.active ? "Read-only sources · Drafts stay local" : "Connected app examples are simulated"}
        </div>
        ${any ? "" : exampleList(false)}
      </div>`;
    const form = $(".wa-compose"),
      input = $("#wa-question");
    form.onsubmit = (event) => {
      event.preventDefault();
      if (input.value.trim()) ask(input.value);
    };
    input.onkeydown = (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        form.requestSubmit();
      }
    };
    input.oninput = () => {
      draftInput = input.value;
      form.querySelector('[type="submit"]').disabled = !draftInput.trim();
      input.style.height = "auto";
      input.style.height = Math.min(160, input.scrollHeight) + "px";
    };
    const log = $(".wa-log");
    if (log) log.scrollTop = log.scrollHeight;
  }

  function activity() {
    const options = (items) =>
      Object.entries(items)
        .map(([value, label]) => `<option value="${value}">${label}</option>`)
        .join("");
    $("#activity").innerHTML = `
      <div class="page-title"><h1>Activity</h1>
        ${button("goto", "Ask Wingman", "arrow-up-right")}
      </div>
      <div class="wa-filters">
        <label>${icon("search")}<input type="search" placeholder="Search activity" aria-label="Search activity" data-filter="q"></label>
        <select aria-label="Filter by status" data-filter="state">
          <option value="">All statuses</option><option value="open">Open tasks</option>${options(states)}
        </select>
        <select aria-label="Filter by source" data-filter="app"><option value="">All sources</option>
          ${options(Object.fromEntries(Object.entries(apps).map(([id, [label]]) => [id, label])))}
        </select>
        <input aria-label="Updated on" type="date" data-filter="day">
      </div>
      <div id="wa-results"></div>`;
    for (const input of document.querySelectorAll("#activity [data-filter]")) {
      const key = input.dataset.filter;
      input.value = filters[key];
      input.oninput = () => {
        filters[key] = input.value;
        results();
      };
    }
    results();
  }

  function results() {
    let lastDay;
    const { q, state, app, day } = filters;
    const matches = tasks.filter(
      (t) =>
        (!app || app === t.app) &&
        (!day || day === dayKey(t.updated)) &&
        (!state || (state === "open" ? !idle(t) : state === t.state)) &&
        [
          t.title,
          t.evidence,
          source(t),
          states[t.state],
          date(t.updated),
          ...t.log.flatMap((l) => [l.request, l.text, l.preview]),
        ]
          .join(" ")
          .toLowerCase()
          .includes(q.trim().toLowerCase()),
    );
    const filtered = Object.values(filters).some(Boolean);
    const rows = matches
      .map((t) => {
        const heading =
          lastDay === dayKey(t.updated)
            ? ""
            : `<h2>${date(t.updated)}${dayKey(t.updated) === dayKey(Date.now()) ? " · Today" : ""}</h2>`;
        lastDay = dayKey(t.updated);
        return (
          heading +
          `<button class="wa-task" data-wa="review" data-value="${esc(t.id)}">
        <span class="wa-glyph">${icon(apps[t.app][1])}</span>
        <span class="wa-summary"><strong>${esc(t.title)}</strong>
          <small>${source(t)} · ${time(t.updated)} · ${esc(t.log.at(-1).text)}</small></span>
        ${badge(t)}${icon("chevron-right")}</button>`
        );
      })
      .join("");
    $("#wa-results").innerHTML = `
      <div class="wa-count"><span role="status">${matches.length} ${matches.length === 1 ? "task" : "tasks"} ·
        ${privateMode ? "Private session only" : "Saved in this browser"}</span>
        ${filtered ? button("reset", "Clear filters", "x", "", "wa-chip") : ""}</div>
      ${
        rows ||
        `<div class="wa-empty box">${icon(filtered ? "search" : "history")}
        <h2>${filtered ? "No matching tasks" : "No activity yet"}</h2>
        <p>${filtered ? "Try a different date, source or search." : "Review requests, drafts and approvals here."}</p>
        ${filtered ? button("reset", "Clear filters", "rotate-ccw") : button("examples", "Try a sample", "sparkles")}</div>`
      }`;
  }

  function review(id) {
    sync();
    const t = find(id);
    if (!t) return WM.toast("Task no longer available.");
    const last = t.log.at(-1);
    WM.modal(
      "Task details",
      `<div class="wa-sheet">
      <div class="wa-meta">${icon(apps[t.app][1])}${source(t)} ${badge(t)}</div>
      <h3>${esc(t.title)}</h3>
      <p>${esc(last.text)}</p>${preview(t.preview)}${evidence(t)}
      <div class="wa-controls">${actions(t, true)}</div>
      <h3>Timeline</h3>
      <ol class="wa-timeline">${t.log
        .map(
          (item, index) =>
            `<li><small>${date(item.at)} · ${time(item.at)} · ${states[item.state]}</small>
          <strong>${esc(item.request)}</strong><p>${esc(item.text)}</p>
          ${
            item.preview && item.preview !== t.log[index - 1]?.preview && item.preview !== t.preview
              ? `<details><summary>Earlier version</summary>${preview(item.preview)}</details>`
              : ""
          }</li>`,
        )
        .join("")}</ol>
      ${button("delete", "Delete activity", "trash-2", id, "btn danger")}
    </div>`,
    );
  }

  // Sample sources never call a provider. An access grant lasts for one task.
  function access(t, request, next) {
    if (t.allowed || WM.prefs().integrations[t.app]) return true;
    t.next = next;
    record(
      t,
      "permission",
      `Allow this task to use sample ${apps[t.app][0]}? No account is connected.`,
      request,
    );
    return false;
  }

  function mail(t, request) {
    const q = request.toLowerCase();
    t.person ||= /deepraj/.test(q);
    t.week ||= /last week|past week|previous week|last (seven|7) days/.test(q);
    t.topic ||= /hardware|prototype|specs/.test(q);
    if (t.person) t.title = "Email from Deepraj";
    if (!t.person || !t.week || !t.topic) {
      const [prompt, option] = !t.person
        ? ["Whose email should I look for?", "Deepraj"]
        : !t.week
          ? ["When did you hear from Deepraj?", "Last week"]
          : ["Which topic should I look for in last week’s messages?", "Hardware"];
      t.options = [option, "Show all sample mail"];
      return record(t, "clarify", prompt + " Choose a sample detail to continue.", request);
    }
    t.title = "Deepraj · Hardware prototype";
    if (!access(t, request, "mail")) return;
    t.thread = true;
    const monday = new Date(t.created);
    monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7) - 7);
    const friday = new Date(monday);
    friday.setDate(monday.getDate() + 4);
    const messages = `Hardware prototype · 3 messages\n\n${date(monday)} · Deepraj\nCan you share the final enclosure specs? I’ll confirm the supplier quote.\n\n${date(monday)} · You\nI’ll send the specs by Friday. Please hold the order until I approve the quote.\n\n${date(friday)} · Deepraj\nThe supplier can deliver next week. I’m still waiting for the final quote.`;
    t.preview = undefined;
    const text = /pending|outstanding|left|open items|unresolved|remaining|unfinished/.test(q)
      ? "Still open in this thread — your specs, Deepraj’s final quote and your approval. The order is on hold."
      : /promise|commit|owe|agreed|responsib/.test(q)
        ? /\b(he|deepraj) (promise|commit|owe|agree)/.test(q)
          ? "Deepraj promised to confirm the supplier quote. The last message says it’s still pending."
          : "You promised to send the enclosure specs by Friday. Deepraj promised to confirm the quote. The thread doesn’t show either was delivered."
        : /full|read|show (the )?(messages|thread)/.test(q)
          ? messages
          : "I found three messages from last week. You agreed to send the enclosure specs by Friday. Deepraj is waiting for a supplier quote. The hardware order is on hold until you approve it.";
    t.evidence = messages;
    record(t, "done", text, request);
  }

  function latestTask(t) {
    if (privateMode) return true;
    const last = WM.get(KEY, []).find((row) => row.id === t.id);
    return !!last && last.revision === t.revision && last.updated === t.updated;
  }
  function currentNote(t) {
    if (!t.origin) return true;
    return Recorder.loadNotes().some(
      (n) => n.id === t.origin.id && (n.revision || n.created) === t.origin.version,
    );
  }
  function propose(t, request) {
    if (!currentNote(t))
      return record(
        t,
        "blocked",
        "The original note changed or was removed. Create a new draft from the latest note.",
        request,
      );
    if (t.app === "gmail" && (!/^To: [^\s[]/m.test(t.preview) || t.preview.includes("[recipient]"))) {
      return edit(t);
    }
    if (!access(t, request, "propose")) return;
    t.approval = {
      id: crypto.randomUUID(),
      app: t.app,
      preview: t.preview,
      verb: t.verb,
      expires: Date.now() + 60000,
    };
    record(
      t,
      "confirm",
      `Simulate this action in ${apps[t.app][0]}? Review the details below. Nothing will happen outside Wingman.`,
      request,
    );
  }

  function writeDraft(t, request) {
    const extension = request.match(/extension request for\s+(.+)/i)?.[1];
    const recipient = request.match(/(?:email|mail|reply|message|write) (?:to )?([\w.@+-]+)/i)?.[1];
    const name =
      t.thread || /deepraj/i.test(request)
        ? "Deepraj"
        : recipient && !/^(a|an|about|for|to|asking|requesting|regarding|my|the|it)$/i.test(recipient)
          ? recipient
          : extension
            ? "Project lead"
            : /my team|the team/i.test(request)
              ? "Team"
              : "[recipient]";
    const subject = extension
      ? "Extension request · " + extension
      : t.thread
        ? "Re: Hardware prototype"
        : request.match(/(?:about|regarding) (.+)/i)?.[1] || "Following up";
    const body = extension
      ? `I’m writing about “${extension}”. Would it be possible to extend the deadline? Please let me know what timing would work.\n\nThank you for considering my request.`
      : t.thread
        ? "I’m following up on the enclosure specs. Could you share the final supplier quote when it’s ready? Please keep the order on hold until I approve it.\n\nThanks!"
        : request.match(/(?:saying|that|to say) (.+)/i)?.[1] ||
          (/hardware by friday/i.test(request)
            ? "I’m aiming to finish the hardware by Friday. Could you let me know if there’s anything else we need before the review?\n\nThanks!"
            : `Could you share an update${subject === "Following up" ? "" : " on " + subject} when you have a moment?\n\nThanks!`);
    t.title = extension ? subject : "Email to " + name;
    t.verb = "Send";
    t.preview = `To: ${name}\nSubject: ${subject}\n\nHi ${name},\n\n${body}`;
    record(t, "draft", "Here’s your draft. Edit any details before reviewing the sample send.", request);
  }

  function integration(t, request) {
    if (!access(t, request, "integration")) return;
    const q = t.request;
    if (t.fail) {
      t.fail = false;
      return record(
        t,
        "failed",
        "The sample Drive lookup timed out. Retry to reconnect to the example file.",
        request,
      );
    }
    const calendarRead = /show|what|find|check|list|agenda|upcoming/i.test(q);
    if (t.compare) {
      if (!WM.prefs().integrations.gmail && !t.mailAllowed) {
        t.next = "compare";
        return record(
          t,
          "permission",
          "The sample brief is available. Allow this task to compare it with sample Gmail messages?",
          request,
        );
      }
      t.evidence =
        "Hardware brief.pdf · Rev 1\nTarget price ₹45,000. Order by Friday.\n\nDeepraj · Friday\nThe supplier quoted ₹52,000. Hold the order until we approve it.";
      return record(
        t,
        "done",
        "The sample quote is ₹7,000 over budget. The brief says to order by Friday, but Deepraj’s update asks you to wait for approval.",
        request,
      );
    }
    if (t.app === "web" && /youtube|video/i.test(q)) {
      t.evidence = "Sample video · 06:00 total\nMusic at 00:00–00:15 and 05:30–06:00.";
      return record(
        t,
        "done",
        "Music covers 45 seconds of the six-minute example, or 12.5%. This uses sample timestamps.",
        request,
      );
    }
    if (t.app === "web") {
      return record(
        t,
        "done",
        /sqlite/i.test(q)
          ? "SQLite is an embedded relational database engine. It stores a database in one file and runs inside your application.\n\nSample excerpt · sqlite.org/about.html · No live lookup"
          : "There’s no live search in this demo. Try “Search the web for SQLite” for a sample result.",
        request,
      );
    }
    if (t.app === "drive" && !/share|create|write|edit|make|new|send/i.test(q)) {
      return record(
        t,
        "done",
        "Hardware brief.pdf · Sample Drive / Prototype\n\nThe enclosure needs a USB-C cutout and two mounting holes. Supplier quote and approval are still open.\n\nThis is an example document. No files were opened.",
        request,
      );
    }
    if (t.app === "calendar" && calendarRead) {
      return record(
        t,
        "done",
        "Sample agenda · Friday\n10:00 AM  Team check-in\n4:00 PM  Prototype review with Deepraj",
        request,
      );
    }
    const contact = /deepraj/i.test(q)
      ? "Deepraj"
      : q.match(/(?:message|whatsapp|call|dial|phone)\s+([\w+.-]+)/i)?.[1] || "Deepraj";
    const choices = {
      calendar: ["Add event", `Calendar · Personal\n${q.replace(/^schedule /i, "")}\nDuration · 30 minutes`],
      drive: [
        /share|send/i.test(q) ? "Share" : "Create",
        `Drive · Prototype / Hardware brief\n${q}\nAccess · Viewer`,
      ],
      whatsapp: [
        "Send",
        `To: ${contact} · WhatsApp\n\n${q.match(/(?:saying|that|to say|:)\s*(.+)/i)?.[1] || q}`,
      ],
      spotify: [
        "Play",
        `Spotify · This device\n${q.replace(/^play | on spotify/gi, "") || "Focus mix"}\nSample playback only`,
      ],
      phone: ["Call", `Phone · ${contact}\nExample contact · No number will be dialled`],
      shopping: [
        "Order",
        `Sample cart · ${q.replace(/^(buy|order) /i, "")}\nQuantity · 1\nDelivery · Home\nTotal · ₹499 including delivery\nNo payment will be taken`,
      ],
      rides: [
        "Book",
        `Sample ride · Current location → ${q.match(/\bto (.+)/i)?.[1] || "Airport"}\nStandard · Pickup in 6 min\nEstimated fare · ₹680`,
      ],
    };
    [t.verb, t.preview] = choices[t.app];
    if (["whatsapp", "drive"].includes(t.app))
      return record(t, "draft", "Here’s the sample draft for review.", request);
    propose(t, request);
  }

  function transition(t, action, request) {
    if (!latestTask(t))
      return reply(request || action, "This task changed in another tab. Reload Activity before continuing.");
    if (t.personal && action !== "cancel")
      return reply(request, "This is a local draft. No message was sent.");
    const name =
      request ||
      {
        allow: "Allow sample access",
        retry: "Retry",
        pause: "Pause",
        cancel: "Cancel",
        resume: "Resume",
        propose: t.verb,
        approve: "Yes, confirm simulation",
      }[action];
    if (action === "cancel" && !idle(t)) {
      if (t.state !== "paused") t.previous = t.state;
      record(t, "cancelled", "Cancelled. Nothing was sent or changed outside Wingman.", name);
    } else if (action === "pause" && !idle(t) && t.state !== "paused") {
      t.previous = t.state;
      record(t, "paused", "Paused. Resume when you’re ready.", name);
    } else if (action === "resume" && ["paused", "cancelled"].includes(t.state)) {
      if (t.previous === "confirm") return propose(t, name);
      const last = t.log.findLast((event) => event.state === t.previous);
      record(t, t.previous, last.text, name);
    } else if ((action === "allow" || action === "retry") && ["permission", "failed"].includes(t.state)) {
      if (action === "allow" && t.state === "permission") t.allowed = true;
      if (t.next === "compare") t.mailAllowed = true;
      if (t.next === "mail") mail(t, name);
      else if (t.next === "propose") propose(t, name);
      else integration(t, name);
    } else if (action === "propose" && t.state === "draft") {
      propose(t, name);
    } else if (action === "rejectVoice" && t.state === "confirm") {
      record(
        t,
        "confirm",
        "Unknown speaker in this simulation. Approval rejected. The action still needs your confirmation.",
        "Another person said yes",
      );
    } else if (action === "approve" && t.state === "confirm") {
      if (!currentNote(t))
        return record(t, "blocked", "Source changed. Nothing was approved. Create a new draft.", name);
      const grant = t.approval;
      if (
        !grant ||
        grant.preview !== t.preview ||
        grant.verb !== t.verb ||
        grant.app !== t.app ||
        Date.now() >= grant.expires
      ) {
        t.previous = "confirm";
        return record(t, "paused", "Approval expired. Resume to review the action again.", name);
      }
      if (access(t, name, "propose")) {
        t.simulationId = grant.id;
        record(t, "done", `${t.verb} simulation complete. No real action was taken.`, name);
      }
    } else
      return reply(name, "That step is no longer available. Check task details for the latest status.", [
        t.id,
      ]);
  }

  function edit(t) {
    WM.modal(
      "Edit " + (t.state === "draft" ? "draft" : "details"),
      `<div class="wa-sheet">
      <label>${t.personal ? "Local draft" : "Sample · " + apps[t.app][0]}<textarea id="wa-edit" rows="10">${esc(t.preview)}</textarea></label>
      <div class="wa-controls">${button("save", "Save changes", "check", t.id, "btn primary")}${button("close", "Discard changes")}</div></div>`,
    );
  }

  function status(request) {
    const open = tasks.filter((t) => !idle(t));
    const list = open.length ? open : tasks.slice(0, 3);
    reply(
      request,
      [
        open.length
          ? `${open.length} open ${open.length === 1 ? "task" : "tasks"}`
          : tasks.length
            ? "No open tasks. Most recent activity"
            : "You have no open tasks.",
        ...list.map((t) => `${t.title} · ${states[t.state]}`),
      ].join("\n"),
      list.map((t) => t.id),
    );
  }

  function local(request, title, text) {
    record(start("local", title, request), "done", text);
  }

  function preference(request, q) {
    if (/\b(draft|email|message|text|notes?|transcription)\b/.test(q)) return false;
    const no = /\b(off|stop|disable|don't|never|no|quiet|less)\b/.test(q);
    const updates = {};
    if (
      /speak less|talk less|short(er)? (answers|replies)|more concise|minimal|keep it (brief|short)|be brief|only (speak|talk)|don't (interrupt|talk|speak)/.test(
        q,
      )
    )
      updates.speech = "minimal";
    else if (/speak more|talk more|more detail|detailed|longer (answers|replies)/.test(q))
      updates.speech = "detailed";
    else if (/balanced/.test(q)) updates.speech = "balanced";
    if (/continuous (conversation|listening|mode)|always listen|keep listening/.test(q))
      updates.continuous = !no;
    if (/live (q&a|qa|questions|answers)|general (questions|answers)/.test(q)) updates.liveQA = !no;
    if (
      /voice (output|replies|responses|on|off)|read aloud|speak (out loud|aloud)|stop (talking|speaking)|turn (on|off) voice|spoken responses/.test(
        q,
      )
    )
      updates.voice = !no;
    if (!Object.keys(updates).length) return false;
    if (privateMode)
      reply(request, "Preferences aren’t saved in private mode. Open settings to make a lasting change.");
    else {
      WM.update(updates);
      const labels = {
        speech: "Speech length",
        voice: "Voice output",
        continuous: "Continuous conversation",
        liveQA: "Live Q&A",
      };
      local(
        request,
        "Preferences updated",
        Object.entries(updates)
          .map(([k, v]) => `${labels[k]} · ${typeof v === "boolean" ? (v ? "On" : "Off") : v}`)
          .join("\n"),
      );
    }
    return true;
  }

  function remind(request, q) {
    if (privateMode) return reply(request, "Reminders need local storage. Leave private mode to save one.");
    const duration = q.match(/(\d+|three|two|one)\s*(h|hrs?|hours?|m(?:in(?:ute)?s?)?)\b/);
    const count = duration && (Number(duration[1]) || { one: 1, two: 2, three: 3 }[duration[1]]);
    const mins = count * (duration?.[2].startsWith("h") ? 60 : 1);
    if (mins && /this|particular/.test(q)) {
      const upcoming = WM.get("reminders", []).filter((r) => !r.done && r.due > Date.now());
      if (upcoming.length) {
        WM.modal(
          "Which deadline?",
          "<p>Only this reminder will change. Your default stays the same.</p>" +
            upcoming
              .map(
                (r, i) =>
                  '<button class="btn" data-pick-reminder="' +
                  i +
                  '">' +
                  esc(r.title) +
                  " · " +
                  date(r.due) +
                  "</button>",
              )
              .join(""),
        );
        document.querySelectorAll("[data-pick-reminder]").forEach(
          (b) =>
            (b.onclick = () => {
              const r = upcoming[Number(b.dataset.pickReminder)];
              Planner.create("", { ...r, lead: mins }, null, (updated) => {
                local(
                  request,
                  "Reminder updated",
                  updated.title +
                    " · Alert " +
                    date(updated.due - updated.lead * 60000) +
                    " at " +
                    time(updated.due - updated.lead * 60000) +
                    ". Other reminders are unchanged.",
                );
                navigate();
              });
            }),
        );
        return;
      }
    }
    if (mins && /before(?: (?:my |the |a )?(?:deadline|event|meeting)s?)?$/.test(q)) {
      WM.update({ lead: mins });
      return local(request, "Reminder preference", `I’ll use a ${mins}-minute lead time for new reminders.`);
    }
    if (mins && /\bin\b/.test(q) && !/before/.test(q)) {
      const at = Date.now() + mins * 60000;
      const title =
        request
          .replace(/^.*?remind me\s*/i, "")
          .replace(/\bin\s+(\d+|one|two|three)\s*\w+/i, "")
          .trim()
          .replace(/^to /i, "") || "Reminder";
      if (!WM.remind(title, at))
        return reply(request, "The reminder couldn’t be saved. Check your browser storage and try again.");
      return local(request, "Reminder set", `${title} · ${date(at)} at ${time(at)}`);
    }
    const title =
      request.match(/(?:before (?:my |the )?|remind me to )(.+?)$/i)?.[1] || find(current)?.title || "";
    WM.modal(
      "Set a reminder",
      `<div class="wa-sheet">
      <p>Choose the deadline so I can calculate the reminder.</p>
      <label>What’s due?<input id="wa-due-title" value="${esc(title)}" maxlength="200"></label>
      <label>Deadline · local time<input id="wa-due" type="datetime-local"></label>
      <label>Minutes before<input type="number" min="0" id="wa-before" value="${mins || Number(WM.prefs().lead ?? 180)}"></label>
      <span id="wa-warning" role="alert"></span>
      ${button("remind", "Set reminder", "bell", request, "btn primary")}
    </div>`,
    );
  }

  function recall(request, discussions) {
    const hits = privateMode
      ? []
      : discussions
        ? WM.notes()
            .slice(0, 5)
            .map((note) => ({
              title: note.title,
              text: note.items
                .filter((item) => !item.uncertain && !/question|command|suggested/i.test(item.kind))
                .slice(0, 3)
                .map((item) => item.text)
                .join(" · "),
              source: date(note.created),
            }))
        : WM.recall(request).slice(0, 4);
    const open = discussions ? tasks.filter((t) => !idle(t)) : [];
    const thread = discussions && tasks.find((t) => t.thread && t.state === "done" && !t.preview);
    if (thread) open.push(thread);
    if (!hits.length && !open.length)
      return reply(
        request,
        discussions
          ? "I couldn’t find saved discussions or open tasks. Record a conversation or add a note first."
          : "I couldn’t match that to your notes or a sample command. Try a name, a topic or one of the examples.",
      );
    const text = hits.map((hit) => `${hit.title} · ${hit.source}\n${hit.text}`).join("\n\n");
    // Avoid copying note contents to durable history.
    const t = start("notes", discussions ? "Active discussions" : "Search notes", request);
    record(
      t,
      "done",
      `${hits.length} matching ${hits.length === 1 ? "note" : "notes"}${discussions ? " · " + open.length + " related activities" : ""}`,
    );
    turns.at(-1).detail = text;
    turns.at(-1).links = open.map((task) => task.id);
  }

  function lookup(request, web = false) {
    if (WingAgent.busy) return WM.toast("A lookup is already running.");
    const question = web ? "Wikipedia · " + request : request;
    WingAgent.run(
      request,
      (result) => {
        const labels = result.labels || [];
        const task = start("notes", web ? "Wikipedia lookup" : "Personal · " + result.skill, question, {
          personal: true,
          ref: result.ref,
          url: result.url,
          evidence: [...labels, ...(result.checks || [])].join("\n"),
          preview: result.draft,
          options: [],
        });
        const done = result.state === "done";
        record(
          task,
          result.state,
          done
            ? web
              ? "Article retrieved."
              : "Found " + labels.length + " supporting source" + (labels.length === 1 ? "." : "s.")
            : result.text,
        );
        if (done) turns.at(-1).detail = result.text;
        if (location.hash === "#assistant") {
          chat();
          const p = WM.prefs();
          if (
            p.voice &&
            !document.hidden &&
            !$("#sheet").open &&
            !(p.focusUntil > Date.now()) &&
            (p.continuous || p.speech !== "minimal")
          )
            read($(".wa-turn:last-child .wa-read"), turns.at(-1), p.speech !== "detailed" && !p.continuous);
        } else if (location.hash === "#activity") activity();
      },
      web,
    );
  }
  function article() {
    if (!Recorder.agentReady) return WM.toast("Pair the Mac backend first.");
    WM.form(
      "Look up a public topic",
      `<p class="subtle">Only the article title below goes to Wikipedia through your Mac. Leave personal details out. Requests appear in Activity.</p>
      <label>Wikipedia article title<input required maxlength="150" name="topic" placeholder="Linked list"></label>`,
      "Look up article",
      ({ topic }) => {
        if (!topic.trim()) return;
        WM.close();
        lookup(topic.trim(), true);
        chat();
      },
    );
  }
  function sources(selected) {
    WingAgent.choose(() => {
      current = null;
      chat();
      $("#wa-question").focus();
    }, selected);
  }
  async function exportDraft(t) {
    const body = t.preview;
    if (
      !(await WingAgent.valid(t.ref)) ||
      !latestTask(t) ||
      t.preview !== body ||
      find(t.id) !== t ||
      t.state !== "draft"
    )
      return WM.toast("Source unavailable or changed. Generate a fresh draft first.");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], { type: "text/plain;charset=utf-8" }));
    a.download = "wingman-draft.txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    record(t, "done", "Draft download requested. Nothing was sent.", "Download draft");
    WM.close();
    show(page);
  }

  function handle(request) {
    const q = request
      .toLowerCase()
      .replace(/[’]/g, "'")
      .replace(/[.!?]+$/, "")
      .trim();
    const t = find(current);
    const remember = request.match(
      /^(?:please )?(?:remember that|take a note(?: that)?|save (?:a |this )?note|note that)[: ,]+([\s\S]+)/i,
    );
    if (remember) {
      if (privateMode) return reply(request, "Private mode is on. Leave it to save a note.");
      const text = remember[1].trim();
      if (!text) return reply(request, "What should I remember?");
      const title = text.split(/\s+/).slice(0, 7).join(" ");
      try {
        const id = Recorder.saveNote(
          title,
          [{ kind: text.endsWith("?") ? "Questions" : "Notes", text }],
          "Assistant",
        );
        return record(
          start("notes", "Saved note", "Save a note", { noteId: id }),
          "done",
          "Note saved. Open the note to review it.",
        );
      } catch {
        return reply(request, "Couldn't save the note. Check browser storage.");
      }
    }
    if (
      /^(?:show|find|list|what).*\b(?:drafts?|emails?)\b.*\b(?:wingman|wrote|drafted|history|activity)\b/.test(
        q,
      )
    ) {
      const monday = new Date();
      monday.setHours(0, 0, 0, 0);
      monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
      const matches = tasks.filter(
        (task) =>
          task.preview &&
          (task.personal || task.app === "gmail") &&
          (!q.includes("this week") || task.updated >= +monday),
      );
      return reply(
        request,
        matches.length
          ? "Draft history · Includes local drafts and labeled simulations. No delivery is verified."
          : "No matching drafts in your history.",
        matches.map((t) => t.id),
      );
    }
    if (
      WingAgent.active &&
      /^(?:turn (?:on|off) voice|speak less|speak more|stop speaking|voice (?:on|off)|keep it brief)$/.test(q)
    )
      return preference(request, q);
    const rule = WingRules.handle(request);
    if (rule)
      return rule.state === "done"
        ? local(request, "Reminder preferences", rule.text)
        : reply(request, rule.text);
    if (
      WingAgent.active &&
      !/^(?:talk to me|end conversation|stop talking|what.s the status of my tasks|status|remind me|set a reminder|do not remind me|don't remind me)\b/.test(
        q,
      )
    ) {
      if (t?.personal && t.state === "draft" && /^(cancel|discard|no)$/.test(q))
        return transition(t, "cancel", request);
      if (/^(yes|send it|approve|go ahead|confirm)$/.test(q))
        return reply(request, "Personal mode prepares drafts only. Nothing was sent.");
      return lookup(request);
    }
    if (/compare/.test(q) && /email|mail/.test(q) && /brief|drive|document/.test(q)) {
      return integration(start("drive", "Hardware brief and email", request, { compare: true }), request);
    }
    if (/youtube|sample video/.test(q)) return integration(start("web", "Video analysis", request), request);
    if (/emails?/.test(q) && /this week|activity|history/.test(q)) {
      const monday = new Date();
      monday.setHours(0, 0, 0, 0);
      monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
      const matches = tasks.filter(
        (t) =>
          t.app === "gmail" &&
          t.preview &&
          (!q.includes("this week") || t.updated >= +monday) &&
          (!/sent|delivered/.test(q) || t.state === "done"),
      );
      return reply(
        request,
        matches.length
          ? "These sample email tasks match your history. Open one for the draft and timeline."
          : "No matching email tasks in your activity.",
        matches.map((t) => t.id),
      );
    }
    if (/^(talk to me|let's talk|start conversation|end conversation|stop talking)/.test(q)) {
      if (privateMode) return reply(request, "Leave private mode to change voice preferences.");
      const enabled = !/^(stop|end)/.test(q);
      WM.update({ continuous: enabled, voice: enabled });
      return local(
        request,
        "Conversation mode",
        enabled ? "Conversation mode on. Tap the microphone for each request." : "Conversation mode off.",
      );
    }
    if (/^draft an extension request for /.test(q))
      return writeDraft(start("gmail", "Extension", request), request);
    if (
      !/\b(draft|write|send|message|email)\b/.test(q) &&
      /\b(status|progress|open tasks|active tasks|task list)\b|what are you (doing|working on)/.test(q)
    )
      return status(request);
    if (/active discussions|current discussions|what (did we|are we) discuss|recent conversations/.test(q))
      return recall(request, true);
    if (/^(?:do not|don't) remind me (?:about |for )?(?:this|that|the) .*(?:until|before)/.test(q))
      return remind(request, q.replace(/that|the deadline/, "this"));
    if (/^(?:please |only |always )*(?:remind|set (?:a )?reminder)/.test(q)) return remind(request, q);
    if (
      /^(?:please )?(?:mute|snooze|silence|unmute|don't disturb|do not disturb|don't remind me about anything|do not remind me about anything|for the next .+do not remind)/.test(
        q,
      )
    ) {
      if (privateMode) return reply(request, "Mute settings won’t be saved in private mode.");
      const duration = q.match(/(\d+|two|one|three)\s*(h|m)/);
      const count = duration ? Number(duration[1]) || { one: 1, two: 2, three: 3 }[duration[1]] : 0;
      const minutes = /unmute/.test(q) ? 0 : count ? count * (duration[2] === "h" ? 60 : 1) : 120;
      WM.mute(minutes);
      return local(
        request,
        "Mute settings",
        minutes ? `Reminders muted for ${minutes} minutes.` : "Reminders unmuted.",
      );
    }
    if (preference(request, q)) return;
    if (
      /^(?:yes|yes please|confirm|approve|do it|go ahead|send|send it|confirm send|send now|no|no thanks|cancel|cancel it|pause|resume|retry|allow|allow access)$/.test(
        q,
      )
    ) {
      if (t?.personal) return reply(request, "Personal drafts cannot send messages.");
      if (!t || (idle(t) && q !== "resume"))
        return reply(request, "There’s no current action to approve. Open a task in Activity to review it.");
      const action = /^(no|cancel)/.test(q)
        ? "cancel"
        : /^(pause|resume|retry)$/.test(q)
          ? q
          : t.state === "permission"
            ? "allow"
            : t.state === "draft"
              ? "propose"
              : "approve";
      return transition(t, action, request);
    }
    if (
      t &&
      ["draft", "confirm"].includes(t.state) &&
      /^(please )?(make|edit|change|replace|add|rewrite|shorten|update|revise|say|instead|actually|more |shorter)/.test(
        q,
      )
    ) {
      const addition = request.match(/^add\s+(.+)$/i)?.[1];
      const replace = request.match(/(?:replace|change) (.+?) (?:with|to) (.+)/i);
      if (addition) t.preview += "\n" + addition;
      else if (replace && t.preview.includes(replace[1]))
        t.preview = t.preview.replace(replace[1], () => replace[2]);
      else if (t.thread && /short|brief|concise|formal|polite|friendly/.test(q)) {
        const concise = /short|brief|concise/.test(q);
        t.preview =
          t.preview.split("\n\n")[0] +
          (concise
            ? "\n\nHi Deepraj, could you send the quote and hold the order for my approval? Thanks!"
            : "\n\nDear Deepraj,\n\nCould you please share the supplier quote once available and wait for my approval before placing the order?\n\nMany thanks.");
      } else if (t.app === "gmail" && /short|brief|concise|formal|polite|friendly/.test(q)) {
        const [headers, greeting, ...body] = t.preview.split("\n\n");
        if (!body.length) return edit(t);
        const first = body[0].split(/(?<=[.!?])\s+/)[0];
        t.preview = /short|brief|concise/.test(q)
          ? `${headers}\n\n${greeting} ${first} Thanks!`
          : `${headers}\n\n${greeting.replace(/^Hi /, "Dear ")}\n\n${body[0]}\n\nThank you for your time.`;
      } else return edit(t);
      return record(t, "draft", "Updated. Review the new version before continuing.", request);
    }
    if (/\b(whatsapp|message|text)\b/.test(q) && !/email|gmail|messages|notes/.test(q))
      return integration(start("whatsapp", "WhatsApp message", request), request);
    if (
      /\b(draft|compose|write|reply|respond|follow[ -]?up|send)\b/.test(q) &&
      !/drive|document|doc\b|file|calendar|invite/.test(q)
    ) {
      const inThread =
        t?.thread &&
        !t.preview &&
        !/\b(about|regarding)\b/.test(q) &&
        (!/\bto \w+/.test(q) || /deepraj|to (him|that|the|this|it)/.test(q));
      return writeDraft(inThread ? t : start("gmail", "Email", request), request);
    }
    if (
      t?.state === "clarify" &&
      /deepraj|last week|past week|hardware|prototype|show all sample mail|^last (7|seven) days/.test(q)
    ) {
      if (q === "show all sample mail") t.person = t.week = t.topic = true;
      return mail(t, request);
    }
    if (
      t?.thread &&
      !t.preview &&
      /promis|commit|pending|owe|agreed|outstanding|left|open items|responsib|full|message|thread|hardware|unresolved|remaining|unfinished/.test(
        q,
      )
    )
      return mail(t, request);
    const services = [
      ["drive", "Hardware brief", /\b(drive|document|docs?|pdf|file|hardware brief)\b/],
      ["calendar", "Calendar", /\b(schedule|calendar|meeting|agenda|event|invite)\b/],
      ["spotify", "Music", /\b(spotify|music|song|playlist|play)\b/],
      ["phone", "Phone call", /^(?:please )?(call|dial|phone|make a call)\b/],
      ["rides", "Ride preview", /\b(ride|taxi|cab|uber|ola)\b/],
      ["shopping", "Sample cart", /\b(order|shopping|buy|purchase|cart)\b/],
      ["web", "Web lookup", /\b(web|internet|online|google|youtube|sqlite)\b/],
      ["gmail", "Find email", /\b(e-?mails?|inbox|gmail|mails?|deepraj)\b/],
    ];
    if (!/\bnotes?\b/.test(q)) {
      const match = services.find(([, , pattern]) => pattern.test(q));
      if (match) {
        const [app, title] = match;
        const task = start(app, title, request, { fail: app === "drive" && /fail|timeout|offline/.test(q) });
        if (app === "gmail") return mail(task, request);
        return integration(task, request);
      }
    }
    recall(request, false);
  }

  function stop() {
    const rec = recognition;
    recognition = null;
    rec?.abort();
    if (speaking) {
      window.speechSynthesis?.cancel();
      speaking.innerHTML = icon("volume-2");
      speaking.setAttribute("aria-label", "Read aloud");
      speaking.title = "Read aloud";
      speaking = null;
    }
    clearInterval(speechTimer);
    const bar = $(".wa-listening");
    if (bar) bar.textContent = "";
  }

  function read(btn, turn, brief = false) {
    const playing = btn === speaking;
    stop();
    if (playing) return;
    speaking = btn;
    btn.innerHTML = icon("square");
    btn.title = "Stop reading";
    btn.setAttribute("aria-label", "Stop reading");
    const parts = brief ? [turn.item.text] : [turn.item.text, turn.item.preview, turn.detail];
    WM.speak(parts.filter(Boolean).join(". "));
    speechTimer = setInterval(() => {
      if (!window.speechSynthesis?.speaking && !window.speechSynthesis?.pending) stop();
    }, 500);
  }

  function voice(mic) {
    stop();
    const t = find(current);
    const confirm = !mic && t?.state === "confirm";
    WM.modal(
      mic ? "Dictate a request" : "Owner voice · Simulation",
      `<div class="wa-sheet">
      <p>${
        mic
          ? Recorder.agentReady
            ? "Dictation uses Whisper on your " +
              Recorder.destination +
              ". Record with consent. Review the text before sending."
            : "Your browser may send microphone audio to its speech recognition service. Only dictate with consent. Review the text before sending."
          : "This is a simulation. Voice identity is not verified. If you start listening, your browser may send audio to its speech service. Only speak with consent."
      }</p>
      ${
        confirm
          ? `<strong>${esc(t.title)} · Simulate ${esc(t.verb)}?</strong>${preview(t.preview)}
        <div class="wa-controls">${button("voiceReply", "Listen for yes or no", "mic", t.id, "btn primary")}${button("approve", "Yes, simulate", "check", t.id, "btn primary")}${button("cancel", "No, cancel", "x", t.id)}
          ${button("rejectVoice", "Another person says yes", "user-x", t.id)}</div>`
          : `<p>Are you the owner and do you consent to this ${mic ? "dictation" : "voice simulation"}? This is a self-check.</p>
         <div class="wa-controls">${button(mic ? "listen" : "owner", mic ? "Yes, start dictation" : "Yes, try a sample", "mic", "", "btn primary")}
         ${button("decline", "No", "x")}</div>`
      }
    </div>`,
    );
  }

  // Use the paired recorder for requests. Never submit a transcription automatically.
  async function whisperRequest() {
    stop();
    const bar = $(".wa-listening");
    const input = $("#wa-question");
    const session = {
      abort: () => {
        clearTimeout(session.timer);
        session.stream?.getTracks().forEach((track) => track.stop());
      },
    };
    recognition = session;
    const active = () => recognition === session && input.isConnected && location.hash === "#assistant";
    const finish = () => {
      if (session.capture?.state === "recording") session.capture.stop();
    };
    const cancel = button("stop", "Cancel", "x", "", "wa-chip");
    bar.innerHTML = "Waiting for microphone permission… " + cancel;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      session.stream = stream;
      if (!active()) return session.abort();
      const capture = (session.capture = new MediaRecorder(stream));
      const chunks = [];
      capture.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      capture.onerror = () => {
        if (active()) {
          stop();
          WM.toast("Recording failed. Check the microphone.");
        }
      };
      capture.onstop = async () => {
        session.abort();
        if (!active()) return;
        bar.innerHTML = "Transcribing on Mac… " + cancel;
        try {
          const text = await Recorder.dictation(new Blob(chunks, { type: capture.mimeType }), active);
          if (!active()) return;
          if (!text) return WM.toast("No clear speech detected. Please try again.");
          input.value = [input.value, text].filter(Boolean).join(" ").slice(0, 3000);
          input.oninput();
          input.focus();
        } catch (e) {
          if (active()) WM.toast(e.message);
        } finally {
          if (active()) stop();
        }
      };
      capture.start();
      session.timer = setTimeout(finish, 60000);
      bar.innerHTML =
        "Listening · 60 s limit " + button("finishMic", "Transcribe", "square", "", "wa-chip") + cancel;
      session.finish = finish;
    } catch {
      session.abort();
      if (active()) {
        stop();
        WM.toast("Microphone unavailable. Allow microphone access or type your request.");
      }
    }
  }

  function dictate(task) {
    if (!task && Recorder.agentReady) return whisperRequest();
    const revision = task?.log.length;
    if (task && (current !== task.id || task.state !== "confirm" || Date.now() - task.updated > 60000))
      return WM.toast("Review this action again before using voice.");
    window.speechSynthesis?.cancel();
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition)
      return WM.toast("Dictation isn’t available in this browser. Type your request instead.");
    stop();
    try {
      const rec = (recognition = new Recognition());
      rec.lang = WM.prefs().locale || navigator.language;
      rec.continuous = false;
      rec.interimResults = false;
      rec.onresult = (event) => {
        if (recognition !== rec) return;
        if (task) {
          const word = event.results[0][0].transcript
            .trim()
            .toLowerCase()
            .replace(/[.!?।]+$/, "");
          stop();
          if (
            task !== find(current) ||
            revision !== task.log.length ||
            task.state !== "confirm" ||
            document.hidden ||
            $("#sheet").open ||
            page !== "assistant" ||
            $("#assistant").hidden ||
            Date.now() - task.updated > 60000
          )
            return WM.toast("Voice reply expired or the action changed. Review the action again.");
          if (!["yes", "no", "हाँ", "हां", "नहीं"].includes(word))
            return WM.toast("Please answer only yes or no. Nothing changed.");
          transition(
            task,
            ["yes", "हाँ", "हां"].includes(word) ? "approve" : "cancel",
            "Voice reply · " + word,
          );
          return navigate();
        }
        const input = $("#wa-question");
        input.value = [draftInput, event.results[0][0].transcript].filter(Boolean).join(" ").slice(0, 3000);
        input.oninput();
        input.focus();
      };
      rec.onerror = () => {
        if (recognition === rec) WM.toast("Couldn’t hear you. Check microphone permission or type instead.");
      };
      rec.onend = () => {
        if (recognition !== rec) return;
        recognition = null;
        $(".wa-listening").textContent = "";
      };
      rec.start();
      $(".wa-listening").innerHTML = `Listening… ${button("stop", "Stop", "square", "", "wa-chip")}`;
    } catch {
      recognition = null;
      WM.toast("Couldn’t start dictation. You can still type.");
    }
  }

  function promptIfNeeded(t) {
    const pref = WM.prefs();
    if (
      !t ||
      !["permission", "failed", "confirm", "clarify", "blocked"].includes(t.state) ||
      pref.focusUntil > Date.now() ||
      !pref.voice ||
      privateMode ||
      document.hidden ||
      (pref.speech === "minimal" && !pref.continuous) ||
      $("#sheet").open ||
      $("#assistant").hidden
    )
      return;
    read($(".wa-turn:last-child .wa-read"), turns.at(-1), true);
  }

  function draftNote(entry, recipient, body) {
    stop();
    sync();
    const task = start("gmail", "Email to " + recipient, "Follow up on " + entry.title, {
      verb: "Send",
      origin: { id: entry.id, version: entry.revision || entry.created },
      evidence: "Saved note · " + entry.title + "\n" + body,
    });
    task.preview =
      "To: " +
      recipient +
      "\nSubject: " +
      entry.title +
      "\n\nHi " +
      recipient +
      ",\n\nHere are the points from our discussion.\n\n" +
      body;
    record(task, "draft", "Review the selected note excerpts and recipient before simulating a send.");
    navigate();
  }

  function navigate() {
    if (location.hash !== "#assistant") location.hash = "assistant";
    show("assistant");
  }

  function ask(text) {
    const request = String(text ?? "")
      .trim()
      .slice(0, 3000);
    if (!request) return;
    if (WingAgent.busy) {
      if (/^(?:what.s the )?status[?]?$/i.test(request)) return WM.toast("Checking the selected evidence.");
      return WM.toast("Cancel the current lookup first.");
    }
    if (location.hash !== "#assistant") {
      WM.close();
      window.addEventListener(
        "hashchange",
        () => {
          if (location.hash === "#assistant") ask(request);
        },
        { once: true },
      );
      location.hash = "assistant";
      return;
    }
    const typing = document.activeElement?.id === "wa-question";
    if ($("#sheet")?.open) WM.close();
    stop();
    sync();
    draftInput = "";
    const previous = turns.length;
    handle(request);
    navigate();
    if (typing && !$("#sheet")?.open) $("#wa-question").focus({ preventScroll: true });
    const prefs = WM.prefs();
    if (
      turns.length > previous &&
      prefs.voice &&
      !privateMode &&
      !(prefs.focusUntil > Date.now()) &&
      (prefs.continuous || prefs.speech !== "minimal") &&
      page === "assistant" &&
      !$("#assistant").hidden &&
      !$("#sheet")?.open
    ) {
      read($(".wa-turn:last-child .wa-read"), turns.at(-1), prefs.speech !== "detailed");
    }
  }

  function click(event) {
    const btn = event.target.closest("[data-wa]");
    if (!btn || !btn.closest("#assistant, #activity, #sheet")) return;
    const { wa: action, value } = btn.dataset;
    if (Boolean(WM.prefs().private) !== privateMode) {
      WM.close();
      show(page);
      return;
    }
    const t = find(value);
    if (action === "finishMic") return recognition?.finish?.();
    if (recognition) stop();
    if (action === "openNote" && t?.noteId) return WM.openNote(t.noteId);
    if (action === "sources") return sources();
    if (action === "article") return article();
    if (action === "download" && t?.personal) return exportDraft(t);
    if (action === "abortLookup") {
      WingAgent.cancel();
      record(
        start("notes", "Lookup cancelled", "Cancel lookup", { personal: true }),
        "cancelled",
        "Stopped waiting. Any late answer will be ignored.",
      );
      return chat();
    }
    if (action === "review") return review(value);
    if (action === "endTalk") return ask("End conversation");
    if (action === "ask") return ask(value);
    if (action === "Read aloud") return read(btn, turns[Number(value)]);
    if (action === "stop") return stop();
    if (action === "voice" || action === "Dictate") return voice(action === "Dictate");
    if (action === "examples")
      return WM.modal(
        "Try a command",
        `<div class="wa-sheet">
      <p>Only your notes and task status use your own data. All connected apps use examples.</p>
      ${exampleList(true)}</div>`,
      );
    if (action === "reset") {
      filters = emptyFilters();
      return activity();
    }
    if (action === "edit" && t) return edit(t);
    if (action === "delete" && t)
      return WM.modal(
        "Delete this activity?",
        `<div class="wa-sheet"><p>
      This removes “${esc(t.title)}” and its timeline from Activity and chat. It won’t undo settings or reminders.</p>
      <div class="wa-controls">${button("remove", "Delete", "trash-2", value, "btn danger")}${button("review", "Keep", null, value)}</div></div>`,
      );
    if (action === "remind") {
      const title = $("#wa-due-title").value.trim();
      const lead = $("#wa-before").valueAsNumber;
      const at = new Date($("#wa-due").value).getTime() - lead * 60000;
      if (!title || !(lead >= 0 && at > Date.now())) {
        $("#wa-warning").textContent = "Enter a title and choose a reminder time in the future.";
        return;
      }
      if (!WM.remind(title, at)) {
        $("#wa-warning").textContent = "Couldn’t save the reminder. Check browser storage and try again.";
        return;
      }
      local(value, "Reminder set", `${title} · ${date(at)} at ${time(at)}`);
    }
    if (action === "save" && t) {
      if (!latestTask(t)) return WM.toast("This draft changed elsewhere. Reload Activity.");
      if (t.personal && t.state !== "draft") return WM.toast("This draft is closed.");
      const changed = $("#wa-edit").value.trim();
      if (!changed) return WM.toast("Add details before saving.");
      t.preview = changed;
      record(t, "draft", "Changes saved. Review this version before continuing.", "Edit details");
    }
    const inSheet = Boolean(btn.closest("#sheet"));
    if (inSheet) WM.close();
    if (action === "close") return;
    if (action === "integrations") return WM.action("integrations");
    if (action === "voiceReply" && t) return dictate(t);
    if (action === "listen") return dictate();
    if (action === "decline") return WM.toast("Voice request declined. Nothing was recorded.");
    if (action === "owner") return ask("Call Deepraj");
    if (action === "status") return ask("What’s the status of my tasks?");
    stop();
    if (action === "remove") {
      tasks = (privateMode ? tasks : WM.get(KEY, [])).filter((task) => task.id !== value);
      turns = turns.filter((turn) => turn.id !== value && !turn.links?.includes(value));
      if (current === value) current = null;
      if (!privateMode) WM.set(KEY, tasks);
      WM.toast("Activity deleted.");
      return show(page);
    }
    if (action === "new") {
      WingAgent.reset();
      turns = [];
      current = null;
      draftInput = "";
    }
    if (action === "continue" && t) {
      current = t.id;
      turns = turns.filter((turn) => turn.id !== t.id);
      turns.push(...t.log.map((item) => ({ id: t.id, item })));
    }
    if (
      ["allow", "retry", "approve", "rejectVoice", "propose", "pause", "cancel", "resume"].includes(action) &&
      t
    ) {
      transition(t, action);
      if (page === "activity" && action !== "resume") {
        activity();
        return review(t.id);
      }
    }
    navigate();
    if (t && action !== "continue" && turns.at(-1)?.item === t.log.at(-1)) promptIfNeeded(t);
    if (action === "new" || action === "continue") $("#wa-question").focus();
  }

  function show(next) {
    if (!["assistant", "activity"].includes(next)) return;
    if (!bound) {
      document.addEventListener("click", click);
      bound = true;
    }
    sync();
    if (page !== next) stop();
    page = next;
    if (page === "activity") activity();
    else chat();
  }

  function clear() {
    WingAgent.reset();
    stop();
    tasks = [];
    current = null;
    turns = [];
    filters = emptyFilters();
    draftInput = "";
    for (const id of ["#activity", "#assistant"]) $(id)?.replaceChildren();
    // The shell calls clear just before applying a privacy change.
    if (page) queueMicrotask(() => show(page));
  }

  function forNote(id) {
    window.addEventListener(
      "hashchange",
      () => {
        if (location.hash === "#assistant") sources(id);
      },
      { once: true },
    );
    location.hash = "assistant";
  }
  function prepare(text) {
    stop();
    sync();
    draftInput = text.slice(0, 3000);
    navigate();
  }
  window.Assistant = { prepare, forNote, show, ask, review, clear, stop, draftNote };
})();
