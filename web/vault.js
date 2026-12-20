(() => {
  "use strict";

  // Use the shell lazily. Recall also works before either page has been opened.
  const wm = () => window.WM;
  const esc = (value) => wm().esc(String(value ?? ""));
  const icon = (name) => wm().icon(name);
  const byId = (id) => document.getElementById(id);
  const button = (act, glyph, label, style = "btn", arg = "") =>
    `<button type="button" class="${style}" data-vault="${act}" data-arg="${esc(arg)}">${glyph ? icon(glyph) : ""}${esc(label)}</button>`;
  const glyphButton = (act, glyph, label, id) =>
    `<button type="button" class="icon-btn" title="${esc(label)}" aria-label="${esc(label)}" data-vault="${act}" data-arg="${esc(id)}">${icon(glyph)}</button>`;
  const kinds = { Fact: "bookmark", Preference: "sliders-horizontal", Person: "user", Project: "folder" };
  const memoryKey = "memory";
  const saved = () => wm().get(memoryKey, []);
  const normalize = (s) =>
    String(s ?? "")
      .normalize("NFKC")
      .toLowerCase()
      .trim()
      .replace(/\s+/g, " ");
  const identity = (item) => item.kind + "/" + normalize(item.title);
  const valueKey = (s) => normalize(s).replace(/[.!。]+$/, "");
  const uid = () => crypto.randomUUID?.() || Date.now() + "-" + Math.random();
  const date = (value) =>
    value
      ? new Date(value).toLocaleDateString(undefined, {
          day: "numeric",
          month: "short",
          year: "numeric",
        })
      : "Undated";
  const time = (value) =>
    date(value) +
    " · " +
    new Date(value).toLocaleTimeString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  const noteById = (notes, id) => notes.find((n) => String(n.id) === String(id));
  const noteText = (item) => [item.text, item.detail].filter(Boolean).join(" ").trim();
  // Detect source edits without saving a second copy of the note.
  function stamp(note) {
    let hash = 0;
    for (const c of JSON.stringify([note.title, note.items]))
      hash = (Math.imul(hash, 31) + c.charCodeAt(0)) | 0;
    return String(hash);
  }
  function evidence(source, notes) {
    if (!source.note) return { label: source.name, valid: true };
    const note = noteById(notes, source.note);
    if (!note) return { label: "Note removed", valid: false };
    const valid = stamp(note) === source.stamp;
    return { label: note.title + (valid ? "" : " · changed"), note, valid };
  }
  const verified = (item, notes) => item.sources.some((s) => evidence(s, notes).valid);
  const contested = (record) => record.current.length > 1;
  function related(record, records) {
    return records.filter(
      (r) =>
        r !== record &&
        (record.current.some((i) => i.links.includes(r.id)) ||
          r.current.some((i) => i.links.includes(record.id))),
    );
  }

  // Retrieval uses actual item text. Unresolved versions and stale links never enter the answer list.
  const ignored = new Set(
    (
      "a an and are at about actually be by can could did do does for from have hey how i in is it " +
      "last me my notes of on or our please remind remember say tell that the this to us was we were what when where " +
      "which who will with would you your wingman much s"
    ).split(" "),
  );
  const labels = new Map(Object.entries({
    स्टूडियो: "studio", स्टुडियो: "studio", सर्वर: "server", प्रोटोटाइप: "prototype",
    बजट: "budget", कीमत: "price", लागत: "cost", छूट: "discount", डिस्काउंट: "discount",
    डेडलाइन: "deadline", तारीख: "date", समय: "time", डेटाबेस: "database",
  }));
  for (const w of ("का की के था थी थे है हैं कितना कितनी कितने क्या कब हुआ हुई तय फाइनल और " +
    "बताओ बताना याद में पर हमें हमारा हमने लिए मुझे ka ki ke tha thi hai hain kitna kitni kitne kya kab hua hui tay final batao batana yaad").split(" "))
    ignored.add(w);
  const hindiRequest = /(?:^|\s)(?:कितना|कितनी|कितने|क्या|कब|बताओ|kitna|kitni|kitne|kya|kab|batao)(?=$|[\s?।])/i;
  const hindiUnsure = /शायद|नहीं|नही|अनिश्चित|अपुष्ट/;
  const numbers = (s) => s.normalize("NFC").replace(/[०-९]/g, (n) => String(n.charCodeAt(0) - 0x966))
    .replace(/प्रतिशत/g, "percent")
    .replace(/(\d)\s*(?:हज़?ार|haza{1,2}r)(?=$|[\s.,।?!])/gi, "$1k");
  function words(text) {
    return [...new Set((normalize(text).match(/[\p{L}\p{M}\d]+/gu) || []).map((w) => labels.get(w) || w).filter((w) => !ignored.has(w)))];
  }
  function personalRows(records, notes) {
    const rows = [];
    for (const record of records) {
      const item = record.current[0];
      const sources = item.sources.map((s) => evidence(s, notes)).filter((s) => s.valid);
      rows.push({
        id: record.id,
        title: item.title,
        text: item.text,
        source: sources.map((s) => s.label).join(" · "),
        tags: [...item.labels, ...related(record, records).map((r) => r.current[0].title)],
        blocked: contested(record) || !sources.length || !!item.uncertain,
        revision: item.at,
      });
    }
    for (const note of notes) {
      for (const [index, item] of note.items.entries()) {
        const text = noteText(item);
        if (
          item.uncertain ||
          !text ||
          /question|command|suggested transcript/i.test(item.kind) ||
          /\?$/.test(item.text?.trim())
        )
          continue;
        rows.push({
          id: "note:" + note.id + "/" + index,
          note: note.id,
          kind: item.kind,
          revision: note.created,
          excerpt: item.text,
          title: item.title || note.title,
          text,
          tags: [note.title],
          source: note.title + " · " + date(note.created),
        });
      }
    }
    return rows;
  }
  function ranked(query, rows, strict = false) {
    const terms = words(query);
    if (!terms.length) return [];
    const results = [];
    for (const row of rows) {
      const title = words(row.title);
      const body = words(row.text + " " + (row.tags || []).join(" "));
      const hits = terms.filter((t) => title.includes(t) || body.includes(t));
      if (!hits.length || (strict && hits.length !== terms.length)) continue;
      const score = hits.length * 10 + hits.filter((t) => title.includes(t)).length;
      results.push({ row, score });
    }
    return results.sort((a, b) => b.score - a.score);
  }
  function recall(query) {
    if (wm().prefs().private) return [];
    const matches = ranked(query, personalRows(saved(), wm().notes()));
    const seen = new Set();
    const out = [];
    for (const { row, score } of matches) {
      if (row.blocked && score === matches[0].score) return [];
      const key = valueKey(row.text);
      if (row.blocked || seen.has(key)) continue;
      seen.add(key);
      out.push({ title: row.title, text: row.text, source: row.source });
    }
    return out;
  }

  let page,
    examples,
    filter = "All",
    label = "",
    search = "";
  const records = () => examples || saved();
  const liveNotes = () => (examples ? [] : wm().notes());
  function sampleRecords() {
    const now = Date.now();
    const make = (kind, title, text, source, labels, links = [], days = 0) => ({
      kind,
      title,
      text,
      sources: [{ name: source }],
      labels,
      links,
      at: now - days * 86400000,
    });
    const project = make(
      "Project",
      "Studio launch",
      "The prototype is due Friday at 4 PM.",
      "Example kickoff",
      ["Design"],
      ["maya"],
      2,
    );
    const budget = make(
      "Fact",
      "Studio budget",
      "₹90,000 with 5% off.",
      "Example planning call",
      ["Finance"],
      ["studio"],
      1,
    );
    return [
      {
        id: "budget",
        current: [
          budget,
          { ...budget, text: "₹60,000 with 5% off.", sources: [{ name: "Example estimate" }] },
        ],
        past: [],
      },
      {
        id: "maya",
        current: [
          make(
            "Person",
            "Maya Rao",
            "Design lead for the studio launch.",
            "Example introduction",
            ["Design"],
            [],
            4,
          ),
        ],
        past: [],
      },
      {
        id: "studio",
        current: [project],
        past: [
          {
            ...project,
            text: "The prototype is due Thursday.",
            at: now - 6 * 86400000,
            end: project.at,
            outcome: "Replaced",
          },
        ],
      },
      {
        id: "reminder",
        current: [
          make(
            "Preference",
            "Deadline reminders",
            "Only remind me three hours before the deadline.",
            "Example instruction",
            ["Reminders"],
            ["studio"],
          ),
        ],
        past: [],
      },
    ];
  }
  function commit(next, message) {
    if (examples) examples = next;
    else {
      if (wm().prefs().private) return wm().toast("Private mode is on. Changes weren’t saved.");
      try {
        if (wm().set(memoryKey, next) === false) throw Error();
        clearLive();
      } catch {
        return wm().toast("Couldn’t save memory in this browser.");
      }
    }
    wm().close();
    resetFilters();
    memoryPage();
    wm().toast(examples ? "Example updated for this session" : message);
  }
  function resetFilters() {
    filter = "All";
    label = search = "";
  }
  function sourcesHTML(item, notes) {
    return item.sources
      .map((source) => {
        const e = evidence(source, notes);
        return e.note
          ? button("note", "file-text", e.label, "v-link", e.note.id)
          : `<span class="v-line">${icon("link-2")}${esc(e.label)}</span>`;
      })
      .join("");
  }
  function matches(terms, parts) {
    const content = normalize(parts.join(" "));
    return terms.every((t) => content.includes(t));
  }
  function noteRow(note, terms = []) {
    const snippet = note.items.find((i) => terms.length && matches(terms, [noteText(i)])) || note.items[0];
    return `<button type="button" class="v-note" data-vault="note" data-arg="${esc(note.id)}">
      ${icon("file-text")}<span><strong>${esc(note.title)}</strong><small>${esc(snippet ? noteText(snippet) : date(note.created))}</small></span>${icon("arrow-up-right")}
    </button>`;
  }
  function memoryCard(record, all, notes) {
    const i = record.current[0];
    const links = related(record, all);
    const conflict = contested(record);
    const changed = !verified(i, notes);
    return `<article class="v-record">
      <div class="v-record-head">
        <span class="v-symbol">${icon(kinds[i.kind])}</span>
        <div class="v-grow"><small>${esc(i.kind)} · ${date(i.at)}</small>
          <button class="v-title" data-vault="details" data-arg="${esc(record.id)}">${esc(i.title)}</button>
        </div>
        ${glyphButton("details", "history", "History and sources for " + i.title, record.id)}
        ${glyphButton(conflict ? "details" : "edit", conflict ? "git-merge" : "pencil", conflict ? "Review conflict" : "Edit " + i.title, record.id)}
      </div>
      ${conflict || changed ? `<div class="v-alert">${icon("triangle-alert")}${conflict ? "Conflicting versions" : "Source needs review"} · Recall paused</div>` : ""}
      <p class="v-value">${esc(conflict ? record.current.map((c) => c.text).join("  /  ") : i.text)}</p>
      <div class="v-inline">${i.labels.map((t) => button("label", "", "#" + t, "v-chip", t)).join("")}
      ${links.map((r) => button("details", kinds[r.current[0].kind], r.current[0].title, "v-chip", r.id)).join("")}</div>
      <div class="v-bottom">${
        conflict
          ? button("details", "git-merge", "Resolve conflict", "v-link", record.id)
          : sourcesHTML(i, notes)
      }${button("details", "chevron-right", record.past.length ? "History (" + (1 + record.past.length) + ")" : "Details", "v-link v-end", record.id)}</div>
    </article>`;
  }
  const filters = {
    All: "All",
    Fact: "Facts",
    Preference: "Preferences",
    Person: "People",
    Project: "Projects",
    Review: "Review",
    Notes: "Notes",
  };
  function memoryPage() {
    const all = records();
    const labels = [...new Set(all.flatMap((r) => r.current.flatMap((i) => i.labels)))].sort();
    const priv = wm().prefs().private;
    byId("memory").innerHTML = `
      <div class="page-title"><h1>Memory</h1>${button("add", "plus", "Add memory", "btn primary")}</div>
      <div class="v-space">
        ${priv ? `<div class="v-banner">${icon("lock")}<span>Private mode pauses personal recall and saving.</span>${button("settings", "", "Settings", "v-link")}</div>` : ""}
        ${examples ? `<div class="v-banner">${icon("flask-conical")}<span><b>Example library</b> · Try resolving the budget or renaming Maya. Changes are temporary.</span>${button("exit", "", "Exit examples", "v-link")}</div>` : ""}
        <div class="v-search"><label>${icon("search")}<input id="v-search" type="search" placeholder="Search memories and notes" aria-label="Search memories and notes" value="${esc(search)}"></label>
        ${labels.length ? `<select aria-label="Filter by label" id="v-label"><option value="">All labels</option>${labels.map((t) => `<option ${t === label ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>` : ""}</div>
        <div class="v-filters" aria-label="Memory filters">${Object.entries(filters)
          .filter(([k]) => !examples || k !== "Notes")
          .map(
            ([k, title]) =>
              `<button data-vault="filter" data-arg="${k}" aria-pressed="${filter === k}">${title}</button>`,
          )
          .join("")}</div>
        <div id="v-list"></div>
        <div class="v-foot">${
          examples
            ? button("examples", "rotate-ccw", "Reset examples", "v-link")
            : button("examples", "flask-conical", "Try example library", "v-link")
        }
          ${button("settings", priv ? "lock" : "shield-check", priv ? "Private mode" : "Privacy settings", "v-link")}</div>
      </div>`;
    byId("v-search").oninput = (e) => {
      search = e.target.value;
      renderList();
    };
    if (byId("v-label"))
      byId("v-label").onchange = (e) => {
        label = e.target.value;
        renderList();
      };
    renderList();
  }
  function renderList() {
    const all = records(),
      notes = liveNotes();
    const terms = normalize(search).split(" ");
    const list = all.filter((r) => {
      if (filter === "Review" && !contested(r) && verified(r.current[0], notes)) return false;
      if (!["All", "Review", r.current[0].kind].includes(filter)) return false;
      if (label && !r.current.some((i) => i.labels.includes(label))) return false;
      return matches(terms, [
        ...r.current.flatMap((i) => [
          i.title,
          i.text,
          ...i.labels,
          ...i.sources.map((s) => evidence(s, notes).label),
        ]),
        ...related(r, all).map((link) => link.current[0].title),
      ]);
    });
    const found =
      ["All", "Notes"].includes(filter) && !label
        ? notes.filter((n) => matches(terms, [n.title, ...n.items.map(noteText)]))
        : [];
    const fresh = !all.length && !search && !label && filter === "All";
    byId("v-list").innerHTML = `
      ${
        fresh
          ? `<div class="v-welcome box">
        <span class="v-orbit">${icon("brain")}</span>
        <div><h2>What should Wingman remember?</h2>
        <p>Save a preference, connect a person to a project or trace a change back to its source.</p>
        <div class="v-inline">${button("add", "plus", "Add a preference", "btn", "Preference")}${button("examples", "flask-conical", "Explore examples", "btn")}</div></div>
      </div>`
          : ""
      }
      ${list.length ? `<div class="v-grid">${list.map((r) => memoryCard(r, all, notes)).join("")}</div>` : ""}
      ${found.length ? `<section class="v-notes"><div class="v-section"><h2>Saved notes · ${found.length}</h2><small>Read directly from Notes</small></div>${found.map((n) => noteRow(n, terms)).join("")}</section>` : ""}
      ${!fresh && !list.length && !found.length ? `<div class="v-empty">${icon("search")}<p>${filter === "Review" ? "Nothing needs review here." : "No matches here."}</p>${button("reset", "", "Clear filters", "v-link")}</div>` : ""}`;
  }

  function sheet(title, html, act) {
    wm().modal(title, `<div id="v-sheet" class="v-space">${html}</div>`);
    byId("v-sheet").onclick = (event) => {
      const b = event.target.closest("[data-vault]");
      if (!b) return;
      if (b.dataset.vault === "note") openNote(b.dataset.arg);
      else act(b.dataset.vault, b.dataset.arg);
    };
  }
  function openNote(id) {
    const note = noteById(wm().notes(), id);
    if (!note) return wm().toast("This note is no longer available.");
    wm().close();
    wm().openNote(note.id);
  }
  function canWrite() {
    if (examples || !wm().prefs().private) return true;
    wm().toast("Leave private mode in Settings to change saved memory.");
    return false;
  }
  function edit(id, kind = "Fact") {
    if (!canWrite()) return;
    const all = records(),
      notes = liveNotes();
    const record = all.find((r) => r.id === id);
    if (record && contested(record)) return details(id);
    const item = record?.current[0] || {
      kind,
      title: "",
      text: "",
      labels: [],
      links: [],
      sources: [{ name: "Added by me" }],
    };
    const source = item.sources[0];
    const others = all.filter((r) => r !== record);
    const connections = record ? related(record, all) : [];
    sheet(
      record ? "Edit memory" : "Add memory",
      `
      <form id="v-form" class="v-space">
        <div class="v-fields">
          <label>Type<select name="kind">${Object.keys(kinds)
            .map((k) => `<option ${k === item.kind ? "selected" : ""}>${k}</option>`)
            .join("")}</select></label>
          <label><span id="v-heading"></span><input name="title" required maxlength="100" value="${esc(item.title)}"></label>
        </div>
        <label>What to remember<textarea name="text" required maxlength="1500" rows="3">${esc(item.text)}</textarea></label>
        <label>Source<select name="note"><option value="">Personal entry</option>
          ${notes.map((n) => `<option value="${esc(n.id)}" ${String(n.id) === source.note ? "selected" : ""}>${esc(n.title)} · ${date(n.created)}</option>`).join("")}
        </select></label>
        <label id="v-source">Source name<input name="source" value="${esc(source.name || "Added by me")}" maxlength="140" placeholder="e.g. Monday planning call"></label>
        <small id="v-check"></small>
        <label>Labels<input name="labels" maxlength="180" value="${esc(item.labels.join(", "))}" placeholder="Work, design, personal"></label>
        ${
          others.length
            ? `<fieldset class="v-rel"><legend>Linked memories</legend>${others
                .map((r) => {
                  const i = r.current[0];
                  return `<label><input type="checkbox" name="links" value="${esc(r.id)}" ${connections.includes(r) ? "checked" : ""}>${icon(kinds[i.kind])} ${esc(i.title)}</label>`;
                })
                .join("")}</fieldset>`
            : ""
        }
        <small>${
          examples
            ? "Temporary example. Changes won’t enter your library."
            : record
              ? "This saves a new version. Previous sources stay in history."
              : "Adding the same type and title with a different value creates a conflict for review."
        }</small>
        <div class="v-actions">${record ? button("delete", "trash-2", "Delete", "btn danger") : ""}
          <button class="btn primary" type="submit">${record ? "Save changes" : "Save memory"}</button></div>
      </form>`,
      (a) => {
        if (a === "delete") remove(id);
      },
    );
    const form = byId("v-form"),
      f = form.elements;
    function hints() {
      byId("v-heading").textContent = f.kind.value === "Person" ? "Name" : "Title";
      f.title.placeholder = {
        Person: "Maya Rao",
        Preference: "Reminder timing",
        Project: "Studio launch",
        Fact: "Studio budget",
      }[f.kind.value];
      f.text.placeholder = {
        Person: "Role, team or relationship",
        Preference: "Remind me three hours before a deadline",
        Project: "Key dates and decisions",
        Fact: "What was agreed?",
      }[f.kind.value];
      byId("v-source").hidden = !!f.note.value;
      const selected = noteById(notes, f.note.value);
      byId("v-check").textContent = selected
        ? "Check your entry against this source before saving. " +
          selected.items.map(noteText).join(" ").slice(0, 220)
        : source.note && !noteById(notes, source.note)
          ? "Original source removed. Confirm a new source to resume recall."
          : "";
      byId("v-check").hidden = !byId("v-check").textContent;
    }
    hints();
    f.kind.onchange = f.note.onchange = hints;
    form.onsubmit = (event) => {
      event.preventDefault();
      const data = new FormData(form);
      const title = data.get("title").trim(),
        text = data.get("text").trim();
      if (!title || !text) return wm().toast("Add a title and a detail to remember.");
      const note = noteById(notes, data.get("note"));
      const latest = note && noteById(liveNotes(), note.id);
      if (note && (!latest || stamp(note) !== stamp(latest))) {
        return wm().toast("Source changed. Reopen the editor to check the note.");
      }
      const evidence = note
        ? { note: String(note.id), stamp: stamp(note) }
        : { name: data.get("source").trim() || "Added by me" };
      const value = {
        kind: data.get("kind"),
        title,
        text,
        sources: [evidence],
        labels: [
          ...new Set(
            data
              .get("labels")
              .split(",")
              .map((t) => t.trim().replace(/^#/, ""))
              .filter(Boolean),
          ),
        ],
        links: data.getAll("links"),
        at: Date.now(),
      };
      const match = all.find((r) => r !== record && identity(value) === identity(r.current[0]));
      if (match && record) return wm().toast("A memory with this type and title already exists.");
      if (record) {
        replace(record, value, "Replaced");
      } else if (match) {
        const same = match.current.find((v) => valueKey(value.text) === valueKey(v.text));
        if (same) {
          if (!same.sources.some((s) => JSON.stringify(s) === JSON.stringify(evidence)))
            same.sources.push(evidence);
          same.links = [...new Set([...same.links, ...value.links.filter((link) => link !== match.id)])];
          same.labels = [...new Set([...same.labels, ...value.labels])];
        } else {
          value.links = value.links.filter((link) => link !== match.id);
          match.current.push(value);
        }
        commit(all, same ? "Matching memory merged" : "Conflict flagged for review");
      } else {
        commit([{ id: uid(), current: [value], past: [] }, ...all], "Memory saved");
      }
    };
  }
  function replace(record, value, outcome) {
    const at = Date.now();
    const past = record.current.map((i) => ({ ...i, outcome: i === value ? "Confirmed" : outcome, end: at }));
    const updated = { id: record.id, current: [{ ...value, at }], past: [...past, ...record.past] };
    const others = records().filter((r) => r.id !== record.id);
    if (outcome === "Replaced") {
      for (const other of others) {
        if (!value.links.includes(other.id)) {
          for (const version of other.current) version.links = version.links.filter((id) => id !== record.id);
        }
      }
    }
    commit([updated, ...others], "Memory updated");
  }
  function remove(id) {
    if (!canWrite()) return;
    const record = records().find((r) => r.id === id);
    sheet(
      "Delete memory?",
      `<p>Delete “${esc(record.current[0].title)}” and all its versions? Linked notes will stay in Notes.</p>
      <div class="v-actions">${button("back", "", "Cancel")}${button("delete", "trash-2", "Delete memory", "btn danger")}</div>`,
      (a) => {
        if (a === "back") return details(id);
        const next = records().filter((r) => r.id !== id);
        for (const r of next)
          for (const v of [...r.current, ...r.past]) v.links = v.links.filter((link) => link !== id);
        commit(next, "Memory deleted");
      },
    );
  }
  function details(id) {
    const all = records(),
      notes = liveNotes();
    const record = all.find((r) => r.id === id);
    if (!record) return;
    const i = record.current[0],
      conflict = contested(record);
    const links = related(record, all);
    const linked = notes.filter(
      (n) =>
        record.current.some((v) => v.sources.some((s) => s.note === String(n.id))) ||
        normalize([n.title, ...n.items.map(noteText)].join(" ")).includes(normalize(i.title)),
    );
    function version(item, index, current) {
      const ok = verified(item, notes);
      return `<div class="v-version">
        <small>${current ? (conflict ? "Reported" : "Current") : esc(item.outcome)} · ${time(item.at)}${!current ? " – " + time(item.end) : ""}</small>
        ${item.title !== i.title ? `<strong>${esc(item.title)}</strong>` : ""}
        <p class="v-value">${esc(item.text)}</p>
        <div class="v-inline">${sourcesHTML(item, notes)}</div>
        ${!ok ? '<small class="v-alert">Source unavailable or edited. Review before using.</small>' : ""}
        ${current && conflict ? button("choose", "check", "Use this version", "btn", index) : ""}
      </div>`;
    }
    sheet(
      i.title,
      `
      ${conflict ? '<p class="v-alert">Recall paused. Choose the correct version. Duplicate sources don’t count as votes.</p>' : ""}
      ${record.current.map((v, index) => version(v, index, true)).join("")}
      ${links.length ? `<div><h3>Connections</h3><div class="v-inline">${links.map((r) => button("details", kinds[r.current[0].kind], r.current[0].title, "v-chip", r.id)).join("")}</div></div>` : ""}
      ${linked.length ? `<div><h3>Related notes</h3>${linked.map((n) => noteRow(n)).join("")}</div>` : ""}
      <div><h3>History</h3>${record.past.length ? record.past.map((v, index) => version(v, index, false)).join("") : "<small>No previous versions.</small>"}</div>
      <div class="v-actions">${button("delete", "trash-2", "Delete", "btn danger")}${!conflict ? button("edit", "pencil", "Edit memory", "btn primary") : ""}</div>`,
      (act, arg) => {
        if (act === "choose" && canWrite()) replace(record, record.current[Number(arg)], "Dismissed");
        if (act === "details") details(arg);
        if (act === "edit") edit(id);
        if (act === "delete") remove(id);
      },
    );
  }
  function memoryAction(action, arg) {
    switch (action) {
      case "add":
        return edit(null, arg || "Fact");
      case "edit":
        return edit(arg);
      case "details":
        return details(arg);
      case "note":
        return openNote(arg);
      case "filter":
        filter = arg;
        if (filter === "Notes") label = "";
        break;
      case "label":
        label = arg;
        break;
      case "examples":
        examples = sampleRecords();
        resetFilters();
        break;
      case "exit":
        examples = null;
        resetFilters();
        break;
      case "reset":
        resetFilters();
        break;
      case "settings":
        return wm().action("privacy");
      default:
        return;
    }
    memoryPage();
  }

  const demo = [
    {
      id: "budget",
      title: "Studio budget",
      text: "The studio budget is ₹90,000 with 5% off.",
      source: "Sample studio planning meeting",
      cue: "₹90,000 with 5% off",
    },
    {
      id: "prototype",
      title: "Prototype deadline",
      text: "The prototype is due Friday at 4 PM.",
      source: "Sample project kickoff",
      cue: "Friday at 4 PM",
    },
  ];
  const rival = {
    ...demo[0],
    id: "estimate",
    text: "The studio budget is ₹60,000.",
    source: "Sample early estimate",
    cue: "₹60,000",
  };
  const publicRow = {
    id: "sqlite",
    title: "SQLite",
    text: "SQLite is an embedded SQL database engine.",
    source: "Offline example · SQLite documentation",
    cue: "Embedded SQL database engine",
  };
  const budgetQuestion = "What was the studio budget?";
  const cases = {
    correction: ["Correction", budgetQuestion, "It was ₹60,000 with 5% off."],
    hesitation: ["Hesitation", "When is the prototype due?", "Um, I’m not sure…"],
    answered: ["Already answered", budgetQuestion, "We agreed on ₹90,000."],
    switch: ["Topic change", "What was the studio budget — actually, when is the prototype due?", ""],
    conflict: ["Conflict", budgetQuestion, ""],
    quiet: ["Small talk", "How was your weekend?", ""],
    general: ["General Q&A", "What is SQLite?", ""],
    personal: ["My notes", "", ""],
  };
  let scenario, streamTimer, offerTimer, offer, tentative, discarded;
  const personal = () => scenario === "personal";
  const finalClause = (text) => text.split(/\b(?:actually|i mean|scratch that|instead)\b[\s,:-]*/i).pop();
  function pool() {
    const prefs = wm().prefs();
    if (personal()) return prefs.private ? [] : personalRows(saved(), wm().notes());
    if (scenario === "general") return prefs.liveQA ? [publicRow] : [];
    return scenario === "conflict" ? [...demo, rival] : demo;
  }
  function prefetch(text, rows) {
    const best = ranked(finalClause(text), rows)[0]?.row;
    if (tentative && best?.id !== tentative.id) discarded = tentative.title;
    tentative = best;
  }
  const amount = (text) => {
    const n = numbers(text)
      .replace(/,/g, "")
      .replace(/\d+(?:\.\d+)?\s*(?:%|percent)/gi, "")
      .match(/\b(\d+(?:\.\d+)?)\s*(k)?\b/i);
    return n ? Number(n[1]) * (n[2] ? 1000 : 1) : null;
  };
  function shortCue(row) {
    if (row.cue) return row.cue;
    const text = (row.excerpt || row.text).trim();
    // Preserve a short value when the note opens with its topic.
    const phrase = text.match(/^.{1,80}?\s+(?:is due|is|was|will be|costs)\s+([^.!?]+)[.!?]?$/i)?.[1];
    if (phrase && phrase.split(/\s+/).length <= 5) return phrase;
    const parts = text.split(/\s+/);
    return parts.length > 5 ? parts.slice(0, 5).join(" ") + "…" : text;
  }

  // Recorder previews are rolling replacements. Never mix them with the example library.
  let staged, turn, delay, expiry;
  function clearLive() {
    clearTimeout(delay);
    clearTimeout(expiry);
    staged = turn = null;
    byId("live-cue")?.remove();
  }
  function liveAllowed() {
    const prefs = wm().prefs();
    return !prefs.private && !(prefs.focusUntil > Date.now());
  }
  function liveMatches(query, partial = false) {
    const records = saved(),
      notes = wm()
        .notes()
        .filter((n) => n.engine !== "Sample");
    const revision = partial || staged ? JSON.stringify([records, notes]) : null;
    const terms = words(query);
    // A full match must include every stable term. Reuse the shortlist only for
    // extensions of the same request against the same revision of both stores.
    const reuse = staged?.revision === revision && staged.terms.every((word) => terms.includes(word));
    const rows = reuse ? staged.rows : personalRows(records, notes);
    const matches = ranked(query, rows, true).map(({ row }) => row);
    if (partial) staged = { revision, terms, rows: matches };
    return matches;
  }

  const unsure =
    /\b(?:um+|uh+|hmm+|not sure|maybe|can[’']?t (?:recall|remember)|i think|forgot|don[’']?t know)\b/i;
  function liveAnswer(question, reply) {
    if (!liveAllowed()) return;
    const rows = liveMatches(question);
    if (
      !rows.length ||
      rows.some(
        (r) =>
          r.blocked || hindiUnsure.test(r.text) ||
          /\b(?:maybe|unconfirmed|tentative|either|undecided|uncertain|possibly|not|cancelled|needs review)\b/i.test(
            r.text,
          ),
      )
    )
      return;
    // A title bonus or repeated copies must never outvote a conflicting source.
    if (new Set(rows.map((r) => valueKey(r.text))).size !== 1) return;
    const row = rows[0];
    const text = (row.excerpt || row.text).trim();
    const money = words(question).find((w) => ["budget", "price", "cost", "fee", "amount"].includes(w));
    let cue = shortCue(row);
    if (money) {
      if (hindiUnsure.test(reply) || /लाख|करोड़/.test(text + " " + reply)) return;
      reply = numbers(reply);
      const values = numbers(text)
        .replace(/\d+(?:\.\d+)?\s*(?:%|percent)/gi, "")
        .match(/[₹$£€]?\d[\d,]*(?:\.\d+)?k?\b/gi);
      if (values?.length !== 1 || /\b(?:million|billion|lakh|crore|thousand)\b/i.test(text + " " + reply))
        return;
      const period = text.match(
        /(?:\/|\bper\s+)(month|year|week|hour|day|mo|yr)\b|\b(?:monthly|annually|weekly|daily|hourly)\b/i,
      )?.[0];
      if (/\b(?:per|each)\b|\//i.test(text) && !period) return;
      if (reply && /[₹$£€]/.test(reply) && reply.match(/[₹$£€]/)[0] !== values[0][0]) return;
      if (/\b(?:quote|quoted|estimate|offer)\b/i.test(text) && money === "budget") return;
      cue = money + " " + values[0].replace(/,$/, "") + (period ? " " + period : "");
    }
    if (cue.endsWith("…")) return;
    if (reply) {
      const expected = amount(cue),
        actual = amount(reply);
      if (
        money &&
        (reply.replace(/\d+(?:\.\d+)?\s*(?:%|percent)/gi, "").match(/\d[\d,.]*/g) || []).length > 1
      )
        return;
      if (normalize(reply).includes(valueKey(cue)) || (expected !== null && actual === expected)) return;
      if (money && actual !== null && expected !== null && actual !== expected) cue = "Correction · " + cue;
      else if (!unsure.test(reply)) return;
    }
    if (cue.split(/\s+/).length === 1) cue = words(question).at(-1) + " · " + cue;
    return { row, cue };
  }

  function offerLive(active) {
    if (turn !== active) return;
    if (Date.now() >= active.until) return clearLive();
    const answer = liveAnswer(active.question, active.reply);
    staged = null;
    const anchor = byId("live-words");
    if (!answer || !anchor) return clearLive();
    const box = document.createElement("div");
    box.id = "live-cue";
    box.setAttribute("aria-live", "polite");
    const tap = document.createElement("button");
    tap.type = "button";
    tap.className = "btn";
    tap.textContent = "Show cue";
    tap.onclick = () => {
      if (turn !== active) return;
      if (
        Date.now() >= active.until ||
        JSON.stringify(liveAnswer(active.question, active.reply)) !== JSON.stringify(answer)
      )
        return clearLive();
      const citation = document.createElement("small");
      const { title, source } = answer.row;
      citation.textContent =
        source.startsWith(title + " · ") || source === title ? source : title + " · " + source;
      turn = { input: active.input, until: active.until };
      box.replaceChildren(answer.cue, citation);
    };
    anchor.after(box);
    box.append(tap);
  }

  function updateLive(text, final = false) {
    const input = normalize(text).slice(-500);
    if (!liveAllowed() || (!input && final)) return clearLive();
    const previous = turn && Date.now() < turn.until ? turn : null;
    if (final && previous?.input === input) return;
    const parts = input.split(/\?\s*/);
    const question = finalClause(parts.length > 1 ? parts.at(-2) : input)
      .split(/[.!]\s+/)
      .pop()
      .trim();
    const request = hindiRequest.test(question) || /^(?:what|when|how|which|who|where|remind|tell)\b/i.test(question);
    const query = request ? question : previous?.question;
    const reply = request ? (parts.length > 1 ? parts.at(-1) : "") : input;
    const cache = staged;
    clearLive();
    if (!query || !words(query).length || (!request && parts.length > 1)) return;
    staged = cache;
    const until = request ? Date.now() + 15000 : previous.until;
    expiry = setTimeout(clearLive, until - Date.now());
    if (!final) {
      // The onset of a reply withdraws the offer immediately, even before
      // transcription. Keep only the question until its original deadline.
      if (!request) turn = { question: query, until };
      if (input) liveMatches(query, true);
      return;
    }
    const active = { input, question: query, reply, until };
    turn = active;
    if (reply) offerLive(active);
    else delay = setTimeout(() => offerLive(active), 1500);
  }
  window.WingLive = { update: updateLive, clear: clearLive };
  window.addEventListener("storage", clearLive);

  function decide(question, reply) {
    const query = finalClause(question).trim();
    if (personal() && wm().prefs().private) return { reason: "Private mode pauses personal recall." };
    if (scenario === "general" && !wm().prefs().liveQA)
      return { reason: "General Q&A is off. Enable it to try the offline example." };
    if (!hindiRequest.test(query) && !/\?$|^(what|when|how|which|who|where|remind|do|can|could|tell)\b/i.test(query))
      return { reason: "No clear request for help." };
    const hits = ranked(query, pool(), true);
    if (!hits.length) return { reason: "No source matches the full question." };
    const row = hits[0].row;
    const top = hits.filter((h) => h.score === hits[0].score).map((h) => h.row);
    if (top.some((r) => r.blocked)) return { reason: "A memory needs review. Check its sources in Memory." };
    if (new Set(top.map((r) => valueKey(r.text))).size > 1)
      return { reason: "Conflicting matches. Repeated copies can’t break a tie." };
    if (hindiUnsure.test(row.text) || /\b(maybe|unconfirmed|tentative|either|undecided)\b/i.test(row.text))
      return { reason: "The source is uncertain." };
    const answer = normalize(reply);
    const hesitation = /\b(um+|uh+|not sure|maybe|can’t recall|i think|forgot|don't know|don’t know)\b/.test(
      answer,
    );
    const cue = shortCue(row);
    let decision = "No reply yet";
    if (hesitation) decision = "Hesitation";
    else if (answer) {
      const expected = amount(cue),
        actual = amount(answer);
      const same = valueKey(answer) === valueKey(row.text) || normalize(answer).includes(normalize(cue));
      if (same || (row.id === "budget" && actual === expected))
        return { reason: "Already answered correctly. No cue needed.", row };
      if (row.id === "budget" && actual !== null) decision = "Correction";
      else return { reason: "A reply was given. No reliable correction to offer.", row };
    }
    return { row, decision, cue };
  }
  function trace(status, result, active = false) {
    const steps = [
      [
        "Prefetch",
        tentative ? tentative.title : active ? "Checking as words arrive…" : "Waiting for a topic",
        !!tentative || active,
      ],
      [
        "Full sentence",
        discarded
          ? "Discarded “" + discarded + "”"
          : result
            ? result.row
              ? "Source checked"
              : "No safe match"
            : "Waiting for the full question",
        !!result || !!discarded,
      ],
      ["Decision", result ? result.decision || "Stay silent" : status, !!result],
    ];
    byId("v-trace").innerHTML = steps
      .map(
        ([title, detail, done], index) =>
          `<li class="${done ? "v-on" : ""}"><span>${done ? icon("check") : index + 1}</span><div><b>${title}</b><small>${esc(detail)}</small></div></li>`,
      )
      .join("");
  }
  function statusCard(title, text, glyph = "ear", actions = "") {
    byId("v-status").innerHTML = `<div class="v-inline">${icon(glyph)}<h3>${esc(title)}</h3></div>
      <p>${esc(text)}</p>${actions ? `<div class="v-inline">${actions}</div>` : ""}`;
  }
  function resetTurn() {
    clearInterval(streamTimer);
    clearInterval(offerTimer);
    streamTimer = offerTimer = offer = tentative = discarded = null;
    if (byId("v-run")) {
      byId("v-run").innerHTML = icon("play") + "Run turn";
      byId("v-status").classList.remove("v-ready");
    }
  }
  function run() {
    if (streamTimer) {
      resetTurn();
      trace("Stopped");
      return statusCard("Turn stopped", "Edit the question or run it again.", "square");
    }
    const question = byId("v-question").value.trim(),
      reply = byId("v-reply").value.trim();
    if (!question) return byId("v-question").focus();
    resetTurn();
    byId("v-run").innerHTML = icon("square") + "Stop";
    if (window.matchMedia?.("(max-width: 750px)").matches) {
      byId("v-status").parentElement.scrollIntoView({ block: "nearest" });
    }
    const tokens = question.split(/\s+/),
      rows = pool();
    const stride = Math.max(1, Math.ceil(tokens.length / 15));
    let end = 0;
    function tick() {
      end += stride;
      const fragment = tokens.slice(0, end).join(" ");
      prefetch(fragment, rows);
      trace("Listening to the turn", null, true);
      statusCard("Simulating speech", fragment, "audio-lines");
      if (end >= tokens.length) {
        clearInterval(streamTimer);
        streamTimer = null;
        byId("v-run").innerHTML = icon("rotate-ccw") + "Run again";
        const result = decide(question, reply);
        if (tentative && result.row?.id !== tentative.id) discarded = tentative.title;
        trace("", result);
        if (result.reason) {
          statusCard("Staying silent", result.reason, "volume-x");
          return;
        }
        offer = { question, reply, result, until: Date.now() + 15000 };
        byId("v-status").classList.add("v-ready");
        statusCard(
          "Cue ready",
          "Tap to reveal the answer and source.",
          "bell",
          button("show", "eye", "Show cue", "btn primary") +
            button("hear", "volume-2", "Hear cue") +
            '<small id="v-count">15s</small>',
        );
        offerTimer = setInterval(() => {
          const remaining = Math.ceil((offer.until - Date.now()) / 1000);
          if (remaining <= 0) return expire();
          byId("v-count").textContent = remaining + "s";
        }, 250);
      }
    }
    streamTimer = setInterval(tick, 235);
    tick();
  }
  function expire(reason = "Run the turn again to check the sources.") {
    resetTurn();
    statusCard("Cue expired", reason, "timer-off");
  }
  function reveal(speak) {
    if (!offer || Date.now() >= offer.until) return expire();
    const { question, reply, result } = offer;
    const current = decide(question, reply);
    if (
      question !== byId("v-question").value.trim() ||
      reply !== byId("v-reply").value.trim() ||
      JSON.stringify(result) !== JSON.stringify(current)
    )
      return expire("The source or permissions changed.");
    resetTurn();
    const { row, cue } = current;
    const link =
      row.note != null
        ? button("note", "file-text", "Open note", "v-link", row.note)
        : personal()
          ? '<a class="v-link" href="#memory">View memory</a>'
          : "";
    statusCard(cue, row.source, "check-check", link);
    if (!row.cue && cue !== row.text) {
      const detail = document.createElement("p");
      detail.textContent = row.text;
      byId("v-status").append(detail);
    }
    if (speak) wm().speak(cue);
  }
  function saveDemo() {
    if (!canWrite()) return;
    const notes = wm().notes();
    let count = 0;
    try {
      for (const item of demo) {
        if (notes.some((n) => n.items.some((i) => valueKey(i.text) === valueKey(item.text)))) continue;
        const id = wm().saveNote(
          "Demo · " + item.title,
          [{ kind: "Highlights", text: item.text, detail: item.source }],
          "Co-pilot demo",
        );
        if (id === false) throw Error();
        count++;
      }
    } catch {
      return wm().toast(
        count ? "One demo note saved. Couldn’t save the other." : "Couldn’t save demo notes.",
      );
    }
    wm().toast(count ? "Demo notes saved" : "Demo notes already in Notes");
  }
  function copilotPage(name) {
    resetTurn();
    scenario = name;
    const [, question, reply] = cases[name];
    const prefs = wm().prefs();
    const choices = personal() ? pool().filter((r) => !r.blocked) : [];
    byId("copilot").innerHTML = `
      <div class="page-title"><div class="row"><h1>Co-pilot</h1><span class="tag">${icon("flask-conical")}Simulation</span></div>
        ${button("speech", "sliders-horizontal", "Speech settings", "v-link")}</div>
      <div class="v-space">
        <div class="v-filters" aria-label="Try a scenario">${Object.entries(cases)
          .map(
            ([key, [title]]) =>
              `<button data-vault="case" data-arg="${key}" aria-pressed="${name === key}">${title}</button>`,
          )
          .join("")}</div>
        <div class="v-console">
          <div class="box v-space">
            <div class="v-section"><h2>Conversation</h2>${glyphButton("clear", "rotate-ccw", "Clear conversation")}</div>
            ${
              personal()
                ? choices.length
                  ? `<select id="v-topic" aria-label="Choose a saved topic"><option value="">Choose a saved topic</option>${[...new Set(choices.map((r) => r.title))].map((title) => `<option>${esc(title)}</option>`).join("")}</select>`
                  : `<div class="v-banner">${prefs.private ? "Private mode pauses personal recall." : "Add a memory or save a note first."}<a class="v-link" href="#memory">Memory</a></div>`
                : ""
            }
            ${name === "general" ? `<div class="v-banner"><span>Offline SQLite example · General Q&A ${prefs.liveQA ? "on" : "off"}</span>${button("qa", "", prefs.liveQA ? "Turn off" : "Enable", "v-link")}</div>` : ""}
            <label>Other speaker<textarea rows="2" maxlength="450" id="v-question" placeholder="Type a question about a saved topic">${esc(question)}</textarea></label>
            <label>Your reply <small>· optional</small><textarea rows="2" maxlength="350" id="v-reply" placeholder="Leave blank to simulate a pause">${esc(reply)}</textarea></label>
            <button class="btn primary" type="button" id="v-run" data-vault="run">${icon("play")}Run turn</button>
          </div>
          <div class="box v-feedback">
            <div id="v-status" role="status"></div>
            <ol id="v-trace" aria-label="Decision steps"></ol>
          </div>
        </div>
        <div class="v-foot"><span class="v-line">${icon("shield-check")}${personal() ? "Personal memory and notes" : "Example data"} · No microphone or server calls</span>
          ${!personal() && name !== "general" ? button("save-demo", "notebook-pen", "Save demo notes", "v-link") : ""}</div>
      </div>`;
    trace("Waiting for a reply");
    statusCard("Ready to test", "Run a turn to see when Wingman would offer a cue. Audio plays only on tap.");
    const changed = () => {
      const old = tentative;
      const lastDiscard = discarded;
      resetTurn();
      tentative = old;
      discarded = lastDiscard;
      const q = byId("v-question").value;
      prefetch(q, pool());
      trace("Run to check the reply", null, !!q);
      statusCard("Preview", "Run the turn to validate the full question.", "scan-line");
    };
    byId("v-question").oninput = byId("v-reply").oninput = changed;
    if (byId("v-topic"))
      byId("v-topic").onchange = (e) => {
        byId("v-question").value = e.target.value ? "What about " + e.target.value + "?" : "";
        changed();
      };
  }
  function copilotAction(action, arg) {
    switch (action) {
      case "case":
        return copilotPage(arg);
      case "run":
        return run();
      case "show":
        return reveal(false);
      case "hear":
        return reveal(true);
      case "note":
        return openNote(arg);
      case "save-demo":
        return saveDemo();
      case "speech":
        return wm().action("speech");
      case "qa":
        wm().update({ liveQA: !wm().prefs().liveQA });
        return copilotPage("general");
      case "clear":
        copilotPage(scenario);
        byId("v-question").value = byId("v-reply").value = "";
        byId("v-question").focus();
    }
  }
  function stop() {
    resetTurn();
    if (page) {
      byId(page).onclick = null;
      byId(page).replaceChildren();
    }
    if (byId("v-sheet")) wm().close();
    page = examples = null;
    resetFilters();
  }
  function show(name) {
    stop();
    page = name;
    if (page === "memory") memoryPage();
    else copilotPage("correction");
    byId(page).onclick = (event) => {
      const b = event.target.closest("[data-vault]");
      if (b) (page === "memory" ? memoryAction : copilotAction)(b.dataset.vault, b.dataset.arg);
    };
  }
  // The shell calls clear on private-mode transitions. Saved records survive that switch.
  function clear() {
    clearLive();
    stop();
  }
  function agentSources() {
    if (wm().prefs().private) return [];
    const notes = Recorder.loadNotes().filter((n) => n.engine !== "Sample");
    return personalRows(saved(), notes)
      .filter((r) => !r.blocked && r.revision)
      .map((r) => ({
        id: r.id,
        title: [...new Set([r.note && r.tags[0], r.title].filter(Boolean))].join(" · "),
        text: r.text,
        created: r.revision,
        kind: r.kind || "Memory",
      }));
  }
  window.Vault = { agentSources, show, recall, stop, clear, example: () => memoryAction("examples") };
})();
