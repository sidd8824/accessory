// This switch lives only in the current localhost tab. Never forward through macFetch.
window.DevRuns = (() => {
  const by = (id) => document.getElementById(id);
  const local = ["localhost", "127.0.0.1"].includes(location.hostname);
  const enabled = () => local && by("dev-enabled").checked && !WM.prefs().private;
  const sessionKey = "wingman.dev.capture";
  function refresh() {
    if (!local) return;
    by("dev-controls").hidden = false;
    const toggle = by("dev-enabled");
    toggle.disabled = WM.prefs().private;
    if (toggle.disabled) toggle.checked = false;
    try {
      if (enabled()) sessionStorage.setItem(sessionKey, "yes");
      else sessionStorage.removeItem(sessionKey);
    } catch {}
    by("privacy-line").textContent = enabled()
      ? "Testing on · Audio + transcripts saved on this Mac"
      : WM.prefs().private
        ? "Private session · Notes disappear when closed"
        : "Notes only · Record with permission";
    by("dev-temporary").hidden = enabled();
    by("dev-review").textContent = enabled()
      ? "Testing is on. Raw speech and edits are saved separately on this Mac. Discard removes the test copy."
      : "The transcript is temporary. Closing discards this recording.";
  }
  async function send(action, id = "", body = null, extra = {}) {
    const response = await fetch("/api/developer-run", {
      method: "POST",
      body,
      mode: "same-origin",
      redirect: "error",
      signal: AbortSignal.timeout(20000),
      headers: { "X-Wingman-Test": "1", "X-Test-Action": action, "X-Test-Run": id, ...extra },
    });
    if (!response.ok) throw new Error("Test storage unavailable.");
    return response.json();
  }
  async function begin(p) {
    if (!enabled() || p.dev) return;
    const { id } = await send("start", "", p.blob);
    p.dev = {
      id,
      recorded: new Date(p.created).toISOString(),
      format: p.blob.type,
      settings: { ...p.opts, questions: p.questions },
      errors: [],
      timings: [],
    };
    await save(p, "captured");
    WM.toast("Test audio saved separately on this Mac.");
  }
  async function save(p, state, fields = {}) {
    if (!p?.dev) return;
    Object.assign(p.dev, fields, { state });
    try {
      await send("report", p.dev.id, JSON.stringify(p.dev));
    } catch {
      WM.toast("Test report could not be saved. Check the local server.");
    }
  }
  async function compare(p, pcm) {
    if (!p.dev || p.dev.comparison) return;
    try {
      const result = await send("compare", p.dev.id, wav(pcm), {
        "X-Model": p.opts.model,
        "X-Verified": p.dev.raw?.verification ? "turbo" : "",
        "X-Language": p.opts.language,
      });
      p.dev.comparison = result.skipped || "See comparison files in this run";
    } catch {
      p.dev.comparison = "Could not start comparison";
      WM.toast(p.dev.comparison);
    }
  }
  async function discard(p) {
    if (!p?.dev) return;
    try {
      await send("discard", p.dev.id);
    } catch {
      WM.toast("Test copy may remain. Delete test data in Recording settings.");
    }
  }
  by("dev-enabled").checked = false;
  try {
    if (local) by("dev-enabled").checked = sessionStorage.getItem(sessionKey) === "yes";
  } catch {}
  by("dev-enabled").onchange = refresh;
  by("dev-delete").onclick = async () => {
    if (
      !confirm(
        "Delete all developer recordings, transcripts and comparisons on this Mac? Your regular notes will remain.",
      )
    )
      return;
    try {
      await send("clear");
      by("dev-enabled").checked = false;
      refresh();
      WM.toast("Developer test data deleted.");
    } catch {
      WM.toast("Could not delete test data. Check the local server.");
    }
  };
  refresh();
  return { begin, save, compare, discard, refresh };
})();
