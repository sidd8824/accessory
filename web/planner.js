"use strict";
window.Planner = (() => {
  const { icon, esc, prefs, get, set, modal, close, setting, toast, update } = WM;
  const $ = (id) => document.getElementById(id),
    minute = 60000;
  let filter = "Active",
    query = "",
    lastDay = "",
    lastCheck = 0;
  const date = (ms) =>
    new Date(ms).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  const saved = () => get("reminders", []);
  const muted = () => Number(prefs().focusUntil) > Date.now();
  const localTime = (ms) => {
    const d = new Date(ms);
    return new Date(ms - d.getTimezoneOffset() * minute).toISOString().slice(0, 16);
  };
  const dueAt = (r) => r.due - r.lead * minute;
  const defaultLead = () =>
    prefs().temporaryLead?.until > Date.now() ? prefs().temporaryLead.lead : prefs().lead;
  const alertAt = (r) => Math.max(r.pauseUntil || 0, r.snooze || dueAt(r));
  const numbers = {
    a: 1,
    an: 1,
    one: 1,
    two: 2,
    three: 3,
    four: 4,
    five: 5,
    six: 6,
    seven: 7,
    eight: 8,
    nine: 9,
    ten: 10,
    fifteen: 15,
    thirty: 30,
  };
  const duration =
    /^(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|thirty)\s*(minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?)$/i;
  function minutes(value) {
    const match = value.toLowerCase().match(duration);
    if (!match) return 0;
    const count = Number(match[1]) || numbers[match[1]];
    const total = count * ({ h: 60, d: 1440, w: 10080 }[match[2][0]] || 1);
    return total > 0 && total <= 525600 ? total : 0;
  }

  // Relative dates in a note are anchored to when it was recorded.
  function clockTime(value, base) {
    const m = value.match(
      /^(?:(today|tomorrow|sunday|monday|tuesday|wednesday|thursday|friday|saturday|\d{4}-\d\d-\d\d)\s+(?:at |by )?)?(\d{1,2})(?::(\d\d))?\s*(am|pm)?$/i,
    );
    if (!m || (!m[4] && !m[3])) return 0;
    const day = m[1]?.toLowerCase(),
      hour = Number(m[2]),
      min = Number(m[3] || 0);
    if (min > 59 || (m[4] ? hour < 1 || hour > 12 : hour > 23)) return 0;
    const d = new Date(base);
    if (day?.includes("-")) {
      const [y, month, date] = day.split("-").map(Number);
      d.setFullYear(y, month - 1, date);
      if (d.getMonth() !== month - 1 || d.getDate() !== date) return 0;
    } else if (day === "tomorrow") d.setDate(d.getDate() + 1);
    else if (day && day !== "today") {
      const index = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"].indexOf(
        day,
      );
      d.setDate(d.getDate() + ((index - d.getDay() + 7) % 7));
    }
    const h = m[4] ? (hour % 12) + (m[4].toLowerCase() === "pm" ? 12 : 0) : hour;
    d.setHours(h, min, 0, 0);
    return d.getHours() === h ? d.getTime() : 0;
  }

  const done = (text) => ({ state: "done", text });
  const clarify = (text) => ({ state: "clarify", text });
  const locked = () => clarify("Leave private mode to change reminders or focus rules.");
  function handle(query) {
    const q = query
      .trim()
      .replace(/’/g, "'")
      .replace(/^please\s+/i, "")
      .replace(/[.!?]+$/, "")
      .replace(/\s+/g, " ");
    const delay = q.match(
      /^(?:(?:do not|don't) remind me about|(?:pause|mute|snooze) reminders? for) (.+?) (for|until) (.+)$/i,
    );
    const resume =
      /^(?:unmute(?: reminders)?|resume reminders|(?:stop|end|disable|turn off) focus(?: mode)?)$/i.test(q);
    const pause = q.match(
      /^(?:focus(?: mode)?|(?:start|enable|turn on) focus(?: mode)?|do not disturb|don't disturb(?: me)?|(?:mute|pause|silence|snooze) (?:all )?reminders|(?:don't|do not) remind me about anything) (for|until) (.+)$/i,
    );
    if (resume || (pause && (!delay || delay[1].toLowerCase() === "anything"))) {
      if (prefs().private) return locked();
      const now = Date.now();
      const mins = resume
        ? 0
        : pause[1].toLowerCase() === "for"
          ? minutes(pause[2].replace(/^the next /i, ""))
          : (clockTime(pause[2], now) - now) / minute;
      if (!resume && !(mins > 0))
        return clarify("Choose a duration or future time, like “focus until 5 pm”.");
      mute(mins);
      return done(
        resume
          ? "Reminders unmuted."
          : `Reminders muted for ${Math.ceil(mins)} minutes, until ${date(prefs().focusUntil)}.`,
      );
    }
    if (/^(?:reset|remove|cancel) (?:my |the )?temporary (?:reminder|lead)(?: rule)?$/i.test(q)) {
      if (prefs().private) return locked();
      update({ temporaryLead: null });
      return done("New reminders use your regular default again.");
    }
    const remaining =
      delay &&
      delay[2].toLowerCase() === "until" &&
      delay[3].match(/^(?:only )?(.+?) (?:remains?|(?:is |are )?left)$/i);
    const lead = remaining
      ? [null, remaining[1], delay[1]]
      : q.match(/^(?:always |only )?remind me (?:only )?(.+?) before (.+)$/i);
    const restore = q.match(/^(?:resume|unmute) reminders? for (.+)$/i);
    if (!lead && !delay && !restore) return null;
    const target = lead?.[2] || delay?.[1] || restore[1];
    if (/^(?:this|that|the particular)\b/i.test(target)) {
      if (lead) return null; // The assistant owns the interactive deadline picker.
      return clarify("Name the reminder you want to change.");
    }
    if (prefs().private) return locked();
    const now = Date.now();
    const mins = lead && minutes(lead[1]);
    if (lead && !mins) return clarify("Specify how long before the deadline to alert you.");
    const all = target.match(
      /^(?:(?:all|my|new|every|each) )?(?:new )?(?:deadlines?|reminders?)(?: for (?:the next )?(.+))?$/i,
    );
    if (lead && all && !delay) {
      const period = all[1] && minutes(all[1]);
      if (all[1] && !period) return clarify("How long should the temporary default last?");
      const until = period ? now + period * minute : 0;
      update(period ? { temporaryLead: { lead: mins, until } } : { lead: mins, temporaryLead: null });
      return done(
        `New reminders will alert ${mins} minutes before the deadline${period ? " until " + date(until) : ""}. Existing reminders are unchanged.`,
      );
    }
    const name = target
      .replace(/^(?:my|the) /i, "")
      .replace(/ deadline$/i, "")
      .toLowerCase();
    const matches = saved().filter(
      (r) =>
        !r.done &&
        !r.sample &&
        r.title
          .toLowerCase()
          .replace(/^(?:my|the) /i, "")
          .replace(/ deadline$/i, "") === name,
    );
    if (matches.length !== 1)
      return clarify("Use the exact title of one active reminder or select it in Reminders.");
    const r = matches[0];
    let message;
    if (lead) {
      if (r.due - mins * minute <= now)
        return clarify("That alert would be in the past. Choose a shorter lead time.");
      Object.assign(r, { lead: mins, chosenLead: true, notified: false, snooze: 0 });
      message = `${r.title} · Alert at ${date(alertAt(r))}. Other reminders are unchanged.`;
    } else {
      const until = restore
        ? 0
        : delay[2].toLowerCase() === "for"
          ? now + minutes(delay[3]) * minute
          : clockTime(delay[3], now);
      if (!restore && !(until > now)) return clarify("Choose a duration or future time for this reminder.");
      r.pauseUntil = until;
      message = restore ? `Resumed ${r.title}.` : `Paused only ${r.title} until ${date(until)}.`;
    }
    if (!write(r)) return clarify("Couldn’t save that reminder change.");
    if (location.hash === "#reminders") show();
    return done(message);
  }
  window.WingRules = { handle };
  function write(record, remove = false) {
    if (prefs().private) return false;
    const list = saved().filter((r) => r.id !== record.id);
    if (!remove) list.push(record);
    return set("reminders", list);
  }
  function mute(minutes) {
    if (prefs().private) return toast("Exit private mode to change focus.");
    const end = minutes > 0 ? Date.now() + minutes * minute : 0;
    update({ focusUntil: end });
    if (location.hash === "#reminders") show();
  }
  function focus() {
    modal(
      "Reminders & focus",
      `<p class="subtle">${muted() ? "Reminders paused until " + date(prefs().focusUntil) : "Reminders are on while the website is open."} The assistant can still answer direct requests.</p>
 <div class="row plan-options">${[30, 120, 240, 0].map((v, i) => `<button class="btn" data-plan="mute" data-id="${v}">${["30 min", "2 hours", "4 hours", "Unmute"][i]}</button>`).join("")}</div>
 <label>Pause reminders until<input type="datetime-local" id="mute-end" value="${localTime(muted() ? prefs().focusUntil : Date.now() + 120 * minute)}"></label>
 <button class="btn" data-plan="custom">Apply pause</button>` +
        WM.inputSelect(
          "lead",
          "Default deadline reminder",
          [
            [0, "At deadline"],
            [15, "15 minutes before"],
            [60, "1 hour before"],
            [180, "3 hours before"],
            [1440, "1 day before"],
            ...([0, 15, 60, 180, 1440].includes(prefs().lead)
              ? []
              : [[prefs().lead, prefs().lead + " min before"]]),
          ],
          prefs().lead,
        ) +
        (prefs().temporaryLead?.until > Date.now()
          ? `<p class="subtle">New reminders use ${defaultLead()} minutes until ${date(prefs().temporaryLead.until)}.</p><button class="btn" data-plan="reset-lead">End temporary rule</button>`
          : "") +
        setting(
          "lightbulb",
          "Contextual suggestions",
          "Offer help on missed deadlines and repeated preferences.",
          "switch-discover",
          prefs().discover,
        ) +
        '<p class="subtle">A task-specific reminder overrides the default. Focus mode pauses all reminders until it ends.</p>',
    );
    $("wm-lead").onchange = (e) =>
      prefs().private
        ? toast("Exit private mode to change defaults.")
        : update({ lead: Number(e.target.value), temporaryLead: null });
  }
  function remind(title, at) {
    if (prefs().private) return toast("Exit private mode to save reminders.");
    if (!title?.trim() || !Number.isFinite(at)) return toast("Enter a title and date.");
    const r = { id: crypto.randomUUID(), title, lead: 0, due: at, priority: "Normal", created: Date.now() };
    if (write(r)) {
      toast("Reminder saved for " + date(at));
      if (location.hash === "#reminders") show();
      return r.id;
    }
  }
  function noteTiming(item, created) {
    const dates = [item.detail, item.text].join(" · ").replace(/, +/g, " ").match(
      /\b(today|tomorrow|(?:sun|mon|tues|wednes|thurs|fri|satur)day|\d{4}-\d\d-\d\d)\s+(?:(?:at|by) )?\d{1,2}(?::\d\d)?\s*(?:am|pm)?\b/gi);
    const due = dates?.length === 1 ? clockTime(dates[0], created) : null;
    const lead = item.leadMinutes;
    if (!due || !Number.isInteger(lead) || lead <= 0 || lead > 1440) return {due};
    return {due, lead, alert:due - lead * minute};
  }
  function create(title = "", r = null, noteId = null, onSave = null, offer = null, timing = null) {
    if (prefs().private) return toast("Exit private mode to change reminders.");
    const dueTime = r?.due ?? (timing?.due || offer?.due || Date.now() + 1440 * minute);
    const lead = r?.lead ?? timing?.lead ?? offer?.lead ?? (dueTime - defaultLead() * minute > Date.now() ? defaultLead() : 0);
    const previousLead = r ? saved().find((item) => item.id === r.id)?.lead : lead;
    const options = [...new Set([0, 15, 60, 180, 1440, lead])];
    WM.form(
      r ? "Edit reminder" : "New reminder",
      `<label>Task<input name="title" required maxlength="200" placeholder="Send the prototype brief" value="${esc(r?.title ?? title)}"></label>
 <label>Deadline<input name="due" type="datetime-local" required value="${(offer && !offer.due) || (timing && !timing.due) ? "" : localTime(dueTime)}"></label>
 <label>Remind me<select name="lead">${options.map((n) => `<option value="${n}" ${n === lead ? "selected" : ""}>${{ 0: "At deadline", 15: "15 minutes before", 60: "1 hour before", 180: "3 hours before", 1440: "1 day before" }[n] || n + " min before"}</option>`).join("")}</select></label>
 <label>Priority<select name="priority"><option>Normal</option><option ${r?.priority === "Important" ? "selected" : ""}>Important</option></select></label>
 <p class="subtle" id="plan-info">Alerts appear while Wingman is open. Choose a time in your local time zone.</p>`,
      r ? "Update reminder" : "Create reminder",
      (d) => {
        if (prefs().private || (offer && !currentOffer(offer))) {
          $("plan-info").textContent =
            "This suggestion is no longer available. Close and review Reminders again.";
          return;
        }
        const due = new Date(d.due).getTime();
        if (!Number.isFinite(due) || !d.title.trim()) return;
        if (due - Number(d.lead) * minute <= Date.now()) {
          $("plan-info").textContent =
            "The alert would be in the past. Pick a later deadline or a shorter lead time.";
          return;
        }
        const next = {
          id: r?.id || crypto.randomUUID(),
          title: d.title.trim(),
          priority: d.priority,
          lead: Number(d.lead),
          due,
          created: r?.created || Date.now(),
          noteId: r?.noteId || noteId,
          sample: r?.sample,
          pauseUntil: r?.pauseUntil,
          chosenLead: Number(d.lead) !== previousLead || Boolean(r?.chosenLead),
          offerKey: offer?.key ?? r?.offerKey,
        };
        if (!write(next)) return;
        close();
        if (onSave) return onSave(next);
        location.hash = "reminders";
        filter = "Active";
        query = "";
        show();
        toast("Reminder saved");
      },
    );
  }
  function sample() {
    if (prefs().private) return toast("Exit private mode to create a sample.");
    const existing = saved().find((r) => r.sample && !r.done);
    if (!existing)
      write({
        id: crypto.randomUUID(),
        title: "Submit the Wingman project report",
        created: Date.now() - 360 * minute,
        due: Date.now() - 30 * minute,
        priority: "Important",
        lead: 180,
        sample: true,
        notified: true,
      });
    filter = "Overdue";
    query = "";
    location.hash = "reminders";
    show();
  }
  function canSuggest() {
    return prefs().discover && !prefs().private && !muted() && !window.Recorder?.busy;
  }
  function repeatedLead(rows) {
    const counts = new Map();
    for (const r of rows) {
      if (
        r.sample ||
        !r.chosenLead ||
        r.lead === defaultLead() ||
        prefs().dismissedLeads?.includes(r.lead) ||
        (r.lead === 180 && prefs().dismissLead)
      )
        continue;
      counts.set(r.lead, (counts.get(r.lead) || 0) + 1);
    }
    return [...counts].filter(([, n]) => n >= 2).sort((a, b) => b[1] - a[1])[0]?.[0];
  }
  function noteOffers(rows) {
    const offers = [];
    const ignored = get("dismissedSchedule", []);
    const seen = new Set(rows.map((r) => r.title.trim().toLowerCase()));
    for (const note of WM.notes()) {
      if (note.engine === "Sample" || note.sample || note.draft) continue;
      for (const item of note.items || []) {
        const title = item.text?.trim();
        if (
          !["Action items", "Schedule"].includes(item.kind) ||
          !title ||
          seen.has(title.toLowerCase()) ||
          item.uncertain ||
          /\b(?:cancelled|canceled|completed|do not|don't)\b/i.test(title)
        )
          continue;
        const source = JSON.stringify([note.id, note.created, note.title, item]);
        // Keep dismissed note text out of the preferences store.
        let hash = 0;
        for (let i = 0; i < source.length; i++) hash = (Math.imul(31, hash) + source.charCodeAt(i)) | 0;
        const key = note.id + ":" + hash;
        if (ignored.includes(key) || rows.some((r) => r.offerKey === key)) continue;
        const { due, lead } = noteTiming(item, note.created);
        if (due && due <= Date.now()) continue;
        seen.add(title.toLowerCase());
        offers.push({ key, source, title, noteId: note.id, label: note.title, detail: item.detail, due, lead });
        if (offers.length === 3) return offers;
      }
    }
    return offers;
  }
  function currentOffer(offer) {
    return canSuggest() && noteOffers(saved()).some((o) => o.source === offer.source);
  }
  let displayedOffers = [];
  function suggestions(rows) {
    displayedOffers = [];
    if (!canSuggest()) return "";
    const lead = repeatedLead(rows);
    displayedOffers = noteOffers(rows);
    const label = lead === 0 ? "at the deadline" : lead + " minutes before";
    return (
      (lead == null
        ? ""
        : `<div class="box stack"><h3>Make “${label}” your default?</h3><p class="subtle">You chose that alert time for multiple deadlines.</p><div class="row"><button class="btn primary" data-plan="adopt" data-id="${lead}">Use for new reminders</button><button class="btn" data-plan="dismiss-lead" data-id="${lead}">Dismiss</button></div></div>`) +
      displayedOffers
        .map(
          (o, i) =>
            `<div class="box stack"><small>From ${esc(o.label)}</small><h3>${esc(o.title)}</h3><p class="subtle">${esc(o.detail || "")} ${o.due ? esc(date(o.due)) : "Choose a deadline to set a reminder."}</p><div class="row"><button class="btn primary" data-plan="review-note" data-id="${i}">Review reminder</button><button class="btn" data-plan="dismiss-note" data-id="${i}">Dismiss</button></div></div>`,
        )
        .join("")
    );
  }
  function show() {
    const rows = saved(),
      now = Date.now();
    const active = rows.filter((r) => !r.done),
      over = active.filter((r) => r.due <= now);
    const p = prefs();
    const focusText = muted() ? "Paused until " + date(p.focusUntil) : "Focus mode";
    $("reminders").innerHTML = `
   <div class="page-title"><h1>Reminders</h1><div class="row"><button class="btn" data-plan="focus">${icon("moon")}${focusText}</button><button class="btn primary" data-plan="create">${icon("plus")}New reminder</button></div></div>
   ${suggestions(rows)}
   <div class="find">${icon("search")}<input type="search" id="plan-search" aria-label="Search reminders" placeholder="Search reminders" value="${esc(query)}"></div>
   <div class="tab-list">${[
     ["Active", active.length],
     ["Overdue", over.length],
     ["Completed", rows.length - active.length],
   ]
     .map(
       ([k, count]) =>
         `<button aria-pressed="${filter === k}" data-plan="filter" data-id="${k}">${k} · ${count}</button>`,
     )
     .join("")}</div>
   <div class="stack" id="deadline-list"></div>
   <p class="subtle plan-foot">Alerts run while this site is open. Background tabs may delay them. No extension request is sent automatically.</p>`;
    $("plan-search").oninput = (e) => {
      query = e.target.value;
      renderList();
    };
    renderList();
  }
  function renderList() {
    const now = Date.now(),
      p = prefs();
    const rows = saved()
      .filter(
        (r) =>
          (filter === "Completed" ? r.done : !r.done) &&
          (filter !== "Overdue" || r.due <= now) &&
          r.title.toLowerCase().includes(query.toLowerCase()),
      )
      .sort((a, b) => a.due - b.due);
    const btn = (r, key, glyph, text, style = "btn") =>
      `<button class="${style}" data-plan="${key}" data-id="${esc(r.id)}" aria-label="${esc(text)}" title="${esc(text)}">${icon(glyph)}${style === "icon-btn" ? "" : esc(text)}</button>`;
    $("deadline-list").innerHTML =
      rows
        .map((r) => {
          const overdue = !r.done && r.due <= now;
          const showHelp = overdue && canSuggest() && !r.dismissed && !(r.pauseUntil > now || r.snooze > now);
          const alert = alertAt(r);
          return `<article class="box deadline stack">
   <div class="row"><div class="grow"><small class="${overdue ? "danger" : ""}">${r.sample ? "Sample · " : ""}${r.done ? "Completed" : overdue ? "Overdue" : r.priority} · ${date(r.due)}</small><h3>${esc(r.title)}</h3></div>
   ${btn(r, "edit", "pencil", "Edit reminder", "icon-btn")}${btn(r, "delete", "trash-2", "Delete reminder", "icon-btn")}</div>
   <div class="row plan-options">${btn(r, "done", r.done ? "undo-2" : "check", r.done ? "Reopen" : "Mark done")}${!r.done ? btn(r, "snooze", "alarm-clock", "Snooze 15 min") : ""}${!p.private && r.noteId && WM.notes().some((n) => n.id === r.noteId) ? btn(r, "note", "notebook-text", "Source note") : ""}</div>
   ${!r.done ? `<small>${r.notified ? "Alert shown" : alert <= now ? "Alert due" : "Alert · " + date(alert)}${muted() ? " · Paused" : r.pauseUntil > now ? " · Paused until " + date(r.pauseUntil) : ""}</small>` : ""}
   ${showHelp ? `<div class="plan-help stack"><strong>Need more time?</strong><p class="subtle">Prepare an extension request and review it before taking any action.</p><div class="row plan-options">${btn(r, "extension", "mail", "Draft request")}${btn(r, "dismiss", "x", "Dismiss")}</div></div>` : ""}
  </article>`;
        })
        .join("") ||
      `<div class="empty">${icon("calendar-check")}<h2>${query ? "No matching reminders" : filter === "Active" ? "You’re all caught up" : "Nothing here yet"}</h2>${!query && filter === "Active" ? '<p>Set a deadline or try the missed-deadline workflow.</p><button class="btn" data-plan="sample">Try a sample deadline</button>' : ""}</div>`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-plan]");
    if (!b) return;
    const key = b.dataset.plan,
      id = b.dataset.id;
    if (key === "focus") return focus();
    if (key === "mute") {
      mute(Number(id));
      return focus();
    }
    if (key === "custom") {
      const minutes = (Date.parse($("mute-end").value) - Date.now()) / minute;
      if (!(minutes > 0)) return toast("Choose a future time.");
      mute(minutes);
      return focus();
    }
    if (key === "filter") {
      filter = id;
      return show();
    }
    if (key === "create") return create();
    if (key === "sample") return sample();
    if (key === "reset-lead") {
      if (!prefs().private) update({ temporaryLead: null });
      return focus();
    }
    if (key === "review-note" || key === "dismiss-note") {
      const offer = displayedOffers[Number(id)];
      if (!offer || !currentOffer(offer)) return show();
      if (key === "review-note") return create(offer.title, null, offer.noteId, null, offer);
      set("dismissedSchedule", [...get("dismissedSchedule", []), offer.key]);
      return show();
    }
    if (key === "adopt" || key === "dismiss-lead") {
      const lead = Number(id);
      if (!canSuggest() || repeatedLead(saved()) !== lead) return show();
      update(
        key === "adopt"
          ? { lead, temporaryLead: null }
          : { dismissedLeads: [...(prefs().dismissedLeads || []), lead] },
      );
      return show();
    }
    const r = saved().find((item) => item.id === id);
    if (!r) return;
    if (prefs().private) return toast("Exit private mode to change saved reminders.");
    if (key === "note") return WM.openNote(r.noteId);
    if (key === "extension") return Assistant.ask("Draft an extension request for " + r.title);
    if (key === "edit") return create("", r);
    if (key === "delete")
      return WM.confirm("Delete reminder?", r.title, "Delete", () => {
        write(r, true);
        show();
      });
    if (key === "done") r.done = !r.done;
    if (key === "dismiss") r.dismissed = true;
    if (key === "snooze") {
      r.snooze = Date.now() + 15 * minute;
      r.notified = false;
      toast("Snoozed for 15 minutes");
    }
    write(r);
    show();
  });
  function tick() {
    const p = prefs(),
      now = Date.now();
    if (
      location.hash === "#reminders" &&
      !document.querySelector("dialog[open]") &&
      document.activeElement?.id !== "plan-search" &&
      now - lastCheck > 30000
    ) {
      show();
      lastCheck = now;
    }
    if (
      p.private ||
      muted() ||
      document.hidden ||
      window.Recorder?.busy ||
      document.querySelector("dialog[open]")
    )
      return;
    const r = saved().find((r) => !r.done && !r.notified && alertAt(r) <= now);
    if (!r) return;
    const msg = "Reminder · " + r.title;
    toast(msg);
    if (p.voice && p.speech !== "minimal") WM.speak(msg);
    write({ ...r, notified: true });
    if (location.hash === "#reminders") renderList();
  }
  setInterval(tick, 5000);
  return { show, focus, create, sample, remind, mute, noteTiming };
})();
