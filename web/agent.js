// Personal requests use explicit source scope. No chat transcript is sent as context.
window.WingAgent = (() => {
  "use strict";
  let generation = 0,
    scope = "",
    imports = [],
    context = [],
    pendingDraft = null,
    busy = false;
  const $ = (id) => document.getElementById(id);
  function reset() {
    generation++;
    scope = "";
    imports = [];
    pendingDraft = null;
    context = [];
    busy = false;
  }
  const all = () =>
    scope === "files"
      ? imports
      : Vault.agentSources().filter((s) => scope === "all" || s.id.startsWith("note:" + scope + "/"));
  const label = () =>
    scope === "files"
      ? "Session files"
      : scope === "all"
        ? "Notes + Memory"
        : scope
          ? "Selected note"
          : "Choose sources";
  async function readFile(file, version) {
    if (file.size > 155000) throw new Error("Choose a file under 155 KB.");
    let row;
    if (/\.eml$/i.test(file.name)) {
      const encoded = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(new Error("Couldn't read this email."));
        reader.readAsDataURL(file);
      });
      if (version !== generation) return;
      row = await Recorder.agent({ skill: "import-email", message: encoded });
    } else {
      const text = (await file.text()).trim();
      if (!text || text.length > 20000) throw new Error("Use a text file with 1–20,000 characters.");
      row = { title: file.name, text, created: file.lastModified, kind: "Document" };
    }
    return { ...row, id: "file:" + crypto.randomUUID() };
  }
  function choose(refresh, selected = "") {
    if (WM.prefs().private) return WM.toast("Private mode keeps saved sources disconnected.");
    if (!Recorder.agentReady) {
      if (location.origin === "https://accessory-five.vercel.app") return Recorder.pairMac();
      return WM.toast("Start the updated Mac server and reload.");
    }
    const notes = Recorder.loadNotes().filter((n) => n.engine !== "Sample");
    const flags = selected || scope || "all";
    WM.modal(
      "Choose sources",
      `<form id="agent-scope" class="stack">
      <p class="subtle">Your question and selected material go to your ${Recorder.destination} for each request. New chat clears access. Requests and drafts remain in Activity. Answers and imported files stay in this session.</p>
      <label>Search in<select name="scope">
      <option value="all">All eligible notes and Memory</option>
      <option value="files">Session files only</option>
      ${notes.map((n) => `<option value="${WM.esc(n.id)}">${WM.esc(n.title)} · ${new Date(n.created).toLocaleDateString()}</option>`).join("")}
      </select></label>
      <label id="agent-files">Plain text, Markdown or exported email
      <input name="files" type="file" accept=".txt,.md,.eml" multiple>
      <small>Up to 8 files. Email files go to your Mac for plain text extraction. Attachments are ignored. Selecting new files replaces prior imports.</small></label>
      <p id="agent-info" role="status" class="subtle"></p>
      <button class="btn primary">Use these sources</button>
      ${scope ? '<button class="btn" id="agent-end" type="button">Disconnect sources</button>' : ""}
    </form>`,
    );
    const form = $("agent-scope"),
      select = form.elements.scope,
      info = $("agent-info");
    select.value = flags;
    if (!select.value) select.value = "all";
    select.onchange = () => {
      $("agent-files").hidden = select.value !== "files";
      info.textContent =
        select.value === "files"
          ? imports.map((i) => i.title).join(" · ")
          : "Sample notes, unresolved facts, questions and unreviewed items are excluded.";
    };
    select.onchange();
    if (scope)
      $("agent-end").onclick = () => {
        reset();
        WM.close();
        refresh();
      };
    form.onsubmit = async (e) => {
      e.preventDefault();
      const version = generation,
        next = select.value,
        files = [...form.elements.files.files];
      form.querySelector("button").disabled = true;
      try {
        let rows = [];
        if (next === "files") {
          if (files.length > 8) throw new Error("Choose up to eight files.");
          rows = files.length ? await Promise.all(files.map((f) => readFile(f, version))) : imports;
          if (!rows.length) throw new Error("Choose a file first.");
        }
        if (!form.isConnected || version !== generation) return;
        reset();
        imports = rows;
        scope = next;
        WM.close();
        refresh();
      } catch (e) {
        info.textContent = e.message;
      } finally {
        form.querySelector("button").disabled = false;
      }
    };
  }
  // An answer or follow-up cannot outlive a changed/deleted source.
  async function digest(rows) {
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(rows)));
    return Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, "0")).join("");
  }
  async function valid(ref) {
    if (!ref || WM.prefs().private) return false;
    const rows = [...Vault.agentSources(), ...imports];
    const found = ref.ids.map((id) => rows.find((r) => r.id === id));
    return found.every(Boolean) && (await digest(found)) === ref.digest;
  }
  async function run(query, onResult, web = false) {
    if (busy) return WM.toast("Finish the current lookup or cancel it first.");
    const pending = pendingDraft;
    pendingDraft = null;
    const version = ++generation;
    busy = true;
    const current = () => version === generation && !WM.prefs().private;
    function publish(result) {
      if (!current()) return;
      busy = false;
      onResult(result);
    }
    try {
      if (web) {
        const response = await Recorder.agent({ skill: "wikipedia", query });
        if (current())
          publish({
            ...response,
            skill: "Wikipedia",
            checks: ["Only the approved article title was sent to Wikipedia."],
          });
        return;
      }
      const rows = all(),
        snapshot = JSON.stringify(rows);
      if (!rows.length)
        throw new Error("No eligible sources. Check for items awaiting review or choose another source.");
      const stale =
        context.length && context.some((r) => !rows.some((s) => JSON.stringify(s) === JSON.stringify(r)));
      if (stale) {
        context = [];
        throw new Error("A previous source changed. Ask again with the topic or choose a new source.");
      }
      // A short recipient reply belongs only to the immediately preceding
      // draft request, and only while the source collection is unchanged.
      if (pending && /^(?:[\w.+%-]+@[\w.-]+|[\p{L}'’-]+(?: [\p{L}'’-]+){0,3})$/u.test(query)
          && !/^(?:cancel|stop|no|yes|send|what|when|where|why|how|draft|write|compose|summari[sz]e)\b/i.test(query)) {
        if (snapshot !== pending.snapshot) throw new Error("Sources changed. Ask for the draft again.");
        query = pending.query.replace(/\be-?mail\b/i, (word) => word + " to " + query);
      }
      const initial =
        !context.length && scope !== "all" &&
        (/\b(this|that|these|those|it|them)\b/i.test(query) || /\b(?:draft|write|compose)\b.*\be-?mail\b/i.test(query));
      const response = await Recorder.agent({
        query,
        sources: rows,
        context: (initial ? rows : context).map((r) => r.id),
      });
      if (!current()) return;
      if (JSON.stringify(all()) !== snapshot)
        throw new Error("Sources changed during the lookup. Ask again.");
      const chosen = response.sources.map((id) => rows.find((r) => r.id === id));
      if (chosen.some((r) => !r)) throw new Error("Couldn’t verify the answer’s sources.");
      const ref = { ids: response.sources, digest: await digest(chosen) };
      if (!current()) return;
      if (JSON.stringify(all()) !== snapshot) throw new Error("Sources changed during review. Ask again.");
      if (response.needsRecipient) {
        if (/\be-?mail\b/i.test(query) && !/\bto\b/i.test(query))
          pendingDraft = { query, snapshot };
      } else context = chosen;
      publish({
        ...response,
        ref,
        labels: chosen.map((s) => s.title + " · " + new Date(s.created).toLocaleDateString()),
      });
    } catch (error) {
      if (current()) publish({ state: "blocked", skill: web ? "Wikipedia" : "recall", text: error.message });
    } finally {
      if (version === generation) busy = false;
    }
  }
  return {
    choose,
    reset,
    label,
    run,
    valid,
    get active() {
      return !!scope;
    },
    get busy() {
      return busy;
    },
    cancel() {
      generation++;
      busy = false;
    },
  };
})();
