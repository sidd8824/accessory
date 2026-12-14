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
  function write(record, remove = false) {
    const list = saved().filter((r) => r.id !== record.id);
    if (!remove) list.push(record);
    return set("reminders", list);
  }
  function mute(minutes) {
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
          ],
          prefs().lead,
        ) +
        setting(
          "lightbulb",
          "Contextual suggestions",
          "Offer help on missed deadlines and repeated preferences.",
          "switch-discover",
          prefs().discover,
        ) +
        '<p class="subtle">A task-specific reminder overrides the default. Focus mode pauses all reminders until it ends.</p>',
    );
    $("wm-lead").onchange = (e) => update({ lead: Number(e.target.value) });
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
  function create(title = "", r = null, noteId = null, onSave = null) {
    if (prefs().private) return toast("Exit private mode to change reminders.");
    const lead = r?.lead ?? prefs().lead;
    const options = [...new Set([0, 15, 60, 180, 1440, lead])];
    WM.form(
      r ? "Edit reminder" : "New reminder",
      `<label>Task<input name="title" required maxlength="200" placeholder="Send the prototype brief" value="${esc(r?.title ?? title)}"></label>
 <label>Deadline<input name="due" type="datetime-local" required value="${localTime(r?.due ?? Date.now() + 1440 * minute)}"></label>
 <label>Remind me<select name="lead">${options.map((n) => `<option value="${n}" ${n === lead ? "selected" : ""}>${{ 0: "At deadline", 15: "15 minutes before", 60: "1 hour before", 180: "3 hours before", 1440: "1 day before" }[n] || n + " min before"}</option>`).join("")}</select></label>
 <label>Priority<select name="priority"><option>Normal</option><option ${r?.priority === "Important" ? "selected" : ""}>Important</option></select></label>
 <p class="subtle" id="plan-info">Alerts appear while Wingman is open. Choose a time in your local time zone.</p>`,
      r ? "Update reminder" : "Create reminder",
      (d) => {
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
  function show() {
    const rows = saved(),
      now = Date.now();
    const active = rows.filter((r) => !r.done),
      over = active.filter((r) => r.due <= now);
    const p = prefs();
    const suggestion =
      p.discover &&
      !p.private &&
      !muted() &&
      rows.filter((r) => !r.sample && r.lead === 180).length >= 2 &&
      p.lead !== 180 &&
      !p.dismissLead;
    const focusText = muted() ? "Paused until " + date(p.focusUntil) : "Focus mode";
    $("reminders").innerHTML = `
   <div class="page-title"><h1>Reminders</h1><div class="row"><button class="btn" data-plan="focus">${icon("moon")}${focusText}</button><button class="btn primary" data-plan="create">${icon("plus")}New reminder</button></div></div>
   ${suggestion ? `<div class="box stack"><h3>Make three hours your default?</h3><p class="subtle">You chose that lead time for multiple deadlines.</p><div class="row"><button class="btn primary" data-plan="adopt">Use three hours</button><button class="btn" data-plan="dismiss-lead">Dismiss</button></div></div>` : ""}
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
          const showHelp = overdue && p.discover && !p.private && !muted() && !r.dismissed;
          const alert = r.snooze || dueAt(r);
          return `<article class="box deadline stack">
   <div class="row"><div class="grow"><small class="${overdue ? "danger" : ""}">${r.sample ? "Sample · " : ""}${r.done ? "Completed" : overdue ? "Overdue" : r.priority} · ${date(r.due)}</small><h3>${esc(r.title)}</h3></div>
   ${btn(r, "edit", "pencil", "Edit reminder", "icon-btn")}${btn(r, "delete", "trash-2", "Delete reminder", "icon-btn")}</div>
   <div class="row plan-options">${btn(r, "done", r.done ? "undo-2" : "check", r.done ? "Reopen" : "Mark done")}${!r.done ? btn(r, "snooze", "alarm-clock", "Snooze 15 min") : ""}${r.noteId && WM.notes().some((n) => n.id === r.noteId) ? btn(r, "note", "notebook-text", "Source note") : ""}</div>
   ${!r.done ? `<small>${r.notified ? "Alert shown" : alert <= now ? "Alert due" : "Alert · " + date(alert)}${muted() ? " · Paused" : ""}</small>` : ""}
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
    if (key === "adopt" || key === "dismiss-lead") {
      update(key === "adopt" ? { lead: 180 } : { dismissLead: true });
      return show();
    }
    const r = saved().find((item) => item.id === id);
    if (!r) return;
    if (key === "note") return WM.openNote(r.noteId);
    if (prefs().private) return toast("Exit private mode to change saved reminders.");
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
    const r = saved().find((r) => !r.done && !r.notified && (r.snooze || dueAt(r)) <= now);
    if (!r) return;
    const msg = "Reminder · " + r.title;
    toast(msg);
    if (p.voice && p.speech !== "minimal") WM.speak(msg);
    write({ ...r, notified: true });
    if (location.hash === "#reminders") renderList();
  }
  setInterval(tick, 5000);
  return { show, focus, create, sample, remind, mute };
})();
