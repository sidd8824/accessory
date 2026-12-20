"use strict";
const $ = (id) => document.getElementById(id);

let recorder,
  stream,
  ticker,
  stopTimer,
  context,
  analyser,
  worker,
  pending,
  busy = false;
let filter = "All";
const savedKey = "wingman.saved-recording-notes";
let saved = [];
function loadNotes() {
  const stored = JSON.parse(localStorage.getItem(savedKey) || "[]");
  return stored.map((entry, i) =>
    Array.isArray(entry.items)
      ? entry
      : {
          id: `earlier-${i}`,
          title: entry.title,
          items: [{ ...entry, kind: "Notes" }],
        },
  );
}
try {
  saved = loadNotes();
  $("questions").checked = localStorage.getItem("wingman.questions") === "true";
} catch {
  $("saved-status").textContent = "Couldn’t read browser storage.";
}
function make(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function time(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return [Math.floor(seconds / 60), seconds % 60].map((v) => String(v).padStart(2, "0")).join(":");
}

const macKey = "wingman.mac.session";
let mac = "";
let agentReady = false;
function setBackend(state) {
  agentReady = state.agent === true;
  SpeechPilot.configure(state);
  window.Assistant?.stop();
  window.WingAgent?.reset();
  if (location.hash === "#assistant") Assistant.show("assistant");
}
function parseMac(code) {
  if (!/^[a-z0-9-]{1,63}\.[A-Za-z0-9_-]{43}$/.test(code)) throw new Error("Paste the full pairing code.");
  const [host, token] = code.split(".");
  if (/^local-\d{4,5}$/.test(host)) return { url: "http://127.0.0.1:" + host.slice(6), token };
  return { url: "https://" + host + ".trycloudflare.com", token };
}
async function macFetch(code, path, options) {
  const { url, token } = parseMac(code);
  try {
    return await fetch(url + path, {
      ...options,
      redirect: "error",
      credentials: "omit",
      cache: "no-store",
      signal: AbortSignal.timeout(options ? 180000 : 15000),
      headers: { ...options?.headers, Authorization: "Bearer " + token },
    });
  } catch {
    throw new Error(
      code.startsWith("local-")
        ? "Mac unreachable. Check local network permission and the latest direct.txt code."
        : "Mac unreachable. Check the tunnel and pair again in Settings.",
    );
  }
}
async function probeMac(code) {
  const response = await macFetch(code, "/api/recording/status");
  if (response.status === 401) throw new Error("Code expired. Use the current pair.txt.");
  const state = await response.json().catch(() => ({}));
  if (!response.ok || !state.whisper || !Object.keys(state.models || {}).length)
    throw new Error("Whisper unavailable. Check the Mac server.");
  return { ...state, remote: code.startsWith("local-") ? "direct" : "cloud" };
}
function pairMac() {
  if (busy) return WM.toast("Finish or discard the recording first.");
  WM.form(
    "Mac backend",
    `<p class="subtle">Use direct.txt on this Mac or pair.txt via Cloudflare on other devices. Audio and transcripts go to the selected Mac. Notes stay in this browser. Pair only with your own code. This tab remembers it until disconnected or closed.</p>
    <label>Mac pairing code<input type="password" autocomplete="off" name="code" placeholder="${mac ? "Leave blank to retest" : "Paste pairing code"}"></label>
    <p id="mac-info" role="status">${mac ? "Paired · " + $("engine").textContent : "Using browser processing"}</p>
    ${mac ? '<button type="button" class="btn" id="unpair">Disconnect Mac</button>' : ""}`,
    mac ? "Test or replace connection" : "Connect Mac",
    async ({ code }) => {
      const info = $("mac-info"),
        button = $("wm-form").querySelector("[type=submit]");
      button.disabled = true;
      info.textContent = "Checking Mac…";
      try {
        const next = code.trim() || mac;
        const state = await probeMac(next);
        if (!info.isConnected || busy) return;
        sessionStorage.setItem(macKey, next);
        mac = next;
        setBackend(state);
        WM.close();
        WM.toast($("engine").textContent + " connected");
      } catch (e) {
        info.textContent = e.message;
      } finally {
        button.disabled = false;
      }
    },
  );
  if (mac)
    $("unpair").onclick = () => {
      sessionStorage.removeItem(macKey);
      mac = "";
      setBackend({});
      WM.close();
      WM.toast("Mac disconnected");
    };
}
async function request(path, options) {
  const response = mac ? await macFetch(mac, path, options) : await fetch(path, options);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || "The local recording server is unavailable.");
  return result;
}

async function decode(blob) {
  // Preserve Wingman's own mono PCM exports exactly when replaying a diagnostic WAV.
  const data = await blob.arrayBuffer();
  const header = new DataView(data);
  if (data.byteLength > 44 && data.byteLength <= 9600044 && data.byteLength % 2 === 0 &&
      header.getUint32(0) === 0x52494646 && header.getUint32(8) === 0x57415645 &&
      header.getUint32(12) === 0x666d7420 && header.getUint32(16, true) === 16 &&
      header.getUint16(20, true) === 1 && header.getUint16(22, true) === 1 &&
      header.getUint32(24, true) === 16000 && header.getUint16(34, true) === 16 &&
      header.getUint32(36) === 0x64617461 && header.getUint32(40, true) === data.byteLength - 44) {
    const samples = new Float32Array((data.byteLength - 44) / 2);
    for (let i = 0; i < samples.length; i++) samples[i] = header.getInt16(44 + i * 2, true) / 32768;
    return samples;
  }
  const context = new AudioContext();
  let audio;
  try {
    audio = await context.decodeAudioData(data);
  } finally {
    await context.close();
  }
  if (!audio.duration || audio.duration > 300) throw new Error("Choose a clip up to five minutes long.");
  const sampleRate = 16000;
  const offline = new OfflineAudioContext(1, Math.ceil(audio.duration * sampleRate), sampleRate);
  const source = offline.createBufferSource();
  source.buffer = audio;
  source.connect(offline.destination);
  source.start();
  const pcm = (await offline.startRendering()).getChannelData(0);
  return pcm;
}

function wav(pcm) {
  const sampleRate = 16000;
  const buffer = new ArrayBuffer(44 + pcm.length * 2);
  const view = new DataView(buffer);
  for (const [offset, value] of [
    [0, "RIFF"],
    [8, "WAVEfmt "],
    [36, "data"],
  ]) {
    for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
  }
  view.setUint32(4, buffer.byteLength - 8, true);
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  view.setUint32(40, pcm.length * 2, true);
  pcm.forEach((value, i) =>
    view.setInt16(44 + i * 2, Math.max(-32768, Math.min(32767, Math.round(value * 32768))), true),
  );
  return new Blob([buffer], { type: "audio/wav" });
}

function persist(next) {
  try {
    localStorage.setItem(savedKey, JSON.stringify(next));
    saved = next;
  } catch {
    throw new Error("Browser storage could not update your notes.");
  }
}

async function audioArchive(id, blob) {
  const db = await new Promise((resolve, reject) => {
    const request = indexedDB.open("wingman-recordings", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("audio");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction("audio", blob === null ? "readwrite" : "readonly");
      const store = tx.objectStore("audio");
      const request = blob === null ? store.delete(id) : store.get(id);
      tx.oncomplete = () => resolve(request.result);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

function appendRecording(group, entry) {
  if (!entry.transcript?.length) return;
  const details = make("details", "", "archived-recording");
  const audio = make("audio");
  audio.controls = true;
  audio.preload = "none";
  audio.hidden = true;
  details.append(make("summary", "Recording and full transcript"), audio);
  let url;
  let loading = false;
  details.addEventListener("toggle", async () => {
    if (!details.open || url || loading) return;
    loading = true;
    try {
      const blob = await audioArchive(entry.id);
      if (!blob) return;
      if (!details.isConnected) return;
      url = URL.createObjectURL(blob);
      audio.src = url;
      audio.hidden = false;
    } catch {
      details.append(make("p", "Saved audio is unavailable."));
    }
  });
  group.addEventListener("archive-dispose", () => {
    if (url) URL.revokeObjectURL(url);
  });
  for (const line of entry.transcript) {
    const row = make("div", "", "line");
    row.append(make("small", time(line.start_ms), "stamp"), make("p", line.text));
    details.append(row);
  }
  group.append(details);
}

// Fold only equivalent statements with the same evidence. Do not combine
// similar names, competing amounts, separate dates or independent assignments.
function organizeRecording(items) {
  const remove = new Set();
  const tasks = items.filter(i => i.kind === "Action items");
  const notes = items.filter(i => i.kind === "Notes");
  const normal = text => (text || "").trim().replace(/[.]$/, "").toLowerCase().replace(/\bthe /g, "");
  const same = (a, b) => a.source && a.source === b.source && !a.reviewPair && !b.reviewPair;
  function fold(duplicate, target) {
    if (duplicate.uncertain) {
      target.uncertain = true;
      target.reason ||= duplicate.reason;
    }
    remove.add(duplicate);
  }
  for (const task of tasks) {
    const [owner, due] = (task.detail || "").split(" · ");
    const name = owner.replace(/ \(speaker\)$/, "");
    const claim = normal(name + " will " + task.text + (due ? " by " + due : ""));
    for (const n of notes) {
      if (!n.financial && !n.status && !n.detail && same(n, task) && normal(n.text) === claim) fold(n, task);
    }
    if (!due) continue;
    for (const event of items) {
      if (event.kind !== "Schedule" || event.status || !same(event, task)) continue;
      if (normal(event.text) === normal(due) && normal(event.detail) === normal(due) &&
          tasks.filter(t => same(event, t) && t.detail?.endsWith(" · " + due)).length === 1)
        fold(event, task);
    }
  }
  for (const n of notes.filter(i => i.financial)) {
    const decision = n.text.match(/^we (?:decided|agreed) to (increase|raise|reduce|lower|set) (?:the |our )?budget to (?:₹([\d,]+)|([\d,]+) rupees?)[.]?$/i);
    if (!decision) continue;
    const decisionSource = n.source;
    const amount = (decision[2] || decision[3]).replaceAll(",", "");
    // Older drafts can retain a numeric fragment plus an unsafe full-line
    // correction. Require a matching prefix, multiplier, value and timestamp.
    const tens = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
    const prefix = normal(n.text).split(" budget to ")[0] + " budget to ";
    const parts = notes.filter(i => i.financial && i.uncertain && normal(i.text).startsWith(prefix)
      && tens.includes(normal(i.text).slice(prefix.length)));
    const continuations = items.filter(i => i.kind === "Suggested transcript fixes" &&
      i.source && n.source?.split(", ").includes(i.source) &&
      /^“thousand rupees?[. ]/i.test(i.text) &&
      i.text.match(/→ “([\d,]+) rupees?”$/i)?.[1].replaceAll(",", "") === amount);
    if (parts.length === 1 && parts[0].source && continuations.length === 1 &&
        tens.indexOf(normal(parts[0].text).slice(prefix.length)) * 10000 === Number(amount)) {
      const tail = continuations[0];
      fold(parts[0], n);
      n.source = [...new Set([...n.source.split(", "), parts[0].source])].sort().join(", ");
      n.reason = "Check the amount. The number and ‘thousand rupees’ were split across lines.";
      // Only drop a multi-clause replacement when the related tasks are retained.
      const original = normal(tail.text.split("” →")[0]);
      const covered = tasks.filter(t => original.includes(normal(t.text)));
      const owner = tail.text.match(/\b([A-Z][a-z]+) will (\w+)/);
      const linked = owner && tasks.filter(t => normal(t.text).startsWith(owner[2].toLowerCase() + " "));
      if (covered.length && linked?.length === 1) {
        linked[0].uncertain = true;
        linked[0].reason = "Check the name heard as " + owner[1] + " before assigning this task.";
        remove.add(tail);
      }
    }
    for (const task of tasks) {
      if (!decisionSource || decisionSource !== task.source || task.reviewPair || task.status || !/^(?:Mixed \/ unclear|Unclear)?$/.test(task.detail || "")) continue;
      const action = task.text.match(/^(increase|raise|reduce|lower|set) ([\w -]*?)budget to (?:₹([\d,]+)|([\d,]+) rupees?)[.]?$/i);
      if (!action || action[1].toLowerCase() !== decision[1].toLowerCase() ||
          (action[3] || action[4]).replaceAll(",", "") !== amount) continue;
      const project = normal(action[2]);
      if (project && !notes.some(i => normal(i.text).includes("discussed " + project))) continue;
      fold(task, n);
    }
  }
  // A proposed one-number substitute for a long sentence can erase unrelated work.
  for (const item of items.filter(i => i.kind === "Suggested transcript fixes")) {
    const span = item.text.match(/^“(.+)” → “(.+)”$/u);
    if (span && span[1].split(/\s+/).length > Math.max(5, 2 * span[2].split(/\s+/).length)) {
      item.text = "Check the wording at " + item.source + " before relying on this suggestion.";
      item.detail = "";
      item.reason = "The proposed replacement would remove part of a sentence.";
      item.uncertain = true;
    }
  }
  const people = new Set();
  for (const n of notes) {
    const match = n.text.match(/\b([A-Z][a-z'-]+) and (?:I|the speaker|speaker) discussed\b/);
    if (match) {
      people.add(match[1]);
      if (n.uncertain) {
        n.title = "Discussion";
        n.reason = ["Check the participant’s name heard as " + match[1] + ".", n.reason].filter(Boolean).join(" ");
      }
    }
  }
  for (const task of tasks) {
    const owner = task.detail?.split(" · ")[0];
    if (task.uncertain && !task.reason?.startsWith("Check owner spelling") && owner && /^[A-Z][a-z'-]+$/.test(owner) && people.size && !people.has(owner))
      task.reason = [task.reason, "Check whether " + owner + " and " + [...people].join(", ") + " are different people."].filter(Boolean).join(" ");
  }
  // Some models copy the full commitment into both sections. Require
  // the same owner, deadline and source before removing the shorter note.
  for (const task of tasks) {
    const [owner, due, extra] = (task.detail || "").split(" · ");
    if (!owner || extra || !task.uncertain || task.reviewPair || task.status) continue;
    const prefix = owner + " will ";
    if (!task.text.startsWith(prefix)) continue;
    const work = task.text.slice(prefix.length).replace(/[.]$/, "");
    if (!/^(finish|handle|prepare|complete|review|submit|deliver|design|build) /i.test(work)) continue;
    if (due && !work.endsWith(" by " + due)) continue;
    for (const n of notes) {
      if (!n.financial && !n.status && !n.detail && same(n, task) && normal(n.text) === normal(work))
        fold(n, task);
    }
    const bare = due ? work.slice(0, -(" by " + due).length) : work;
    task.text = bare[0].toUpperCase() + bare.slice(1);
  }
  // Discussion is weaker evidence than approval. A bare restatement must
  // not turn a proposed change into an approved amount.
  for (const n of notes.filter(i => i.financial && i.uncertain && !i.status)) {
    const hit = n.text.match(/^we discussed (?:to )?(increase|reduce|raise|lower) (?:the )?budget to (₹[\d,]+)[.]?$/i);
    if (!hit) continue;
    const bare = normal(hit[1] + " budget to " + hit[2]);
    const others = notes.filter(i => i !== n && i.financial && i.uncertain && !i.status &&
      !i.detail && same(i, n) && normal(i.text) === bare);
    if (others.length !== 1) continue;
    fold(others[0], n);
    n.title = "Budget discussion";
    n.text = "Discussed a budget " + ({increase:"increase", reduce:"reduction", raise:"increase", lower:"reduction"})[hit[1].toLowerCase()] + " to " + hit[2] + ".";
    n.reason = "Confirm the amount and whether it was approved or only discussed.";
  }
  // Consolidate repeated name alternatives into a review hint. Do not
  // rewrite the original speaker, learn an alias or assign anyone a task.
  const alternatives = [];
  for (const fix of items.filter(i => i.kind === "Suggested transcript fixes" && i.uncertain)) {
    const pair = fix.text.match(/^“(.+)” → “(.+)”$/u);
    if (!pair || !fix.source) continue;
    const names = s => [...s.matchAll(/\b([A-Z][a-z'-]{2,30}) (?=and I discussed\b|will (?:handle|finish|prepare|review|complete)\b)/g)];
    const before = names(pair[1]), after = names(pair[2]);
    if (before.length !== 1 || after.length !== 1 || before[0][1] === after[0][1]) continue;
    const heard = before[0][1], suggested = after[0][1];
    const simplify = s => normal(s).replace(/i['’]ll/g, "i will").replace(/back end/g, "backend").replace(/ the$/, "");
    const original = simplify(pair[1].replace(before[0][0], suggested + " "));
    const revised = simplify(pair[2]);
    if (original !== revised && !(revised.startsWith(original + " ") &&
        tasks.some(t => same(t, fix) && t.detail === suggested && revised.endsWith(simplify(t.text))))) continue;
    alternatives.push({fix, heard, suggested});
  }
  for (const {fix, heard, suggested} of alternatives) {
    const choices = alternatives.filter(a => a.heard === heard);
    if (choices.some(a => a.suggested !== suggested) || new Set(choices.map(a => a.fix.source)).size < 2) continue;
    const owner = tasks.find(t => t.detail?.split(" · ")[0] === suggested && t.uncertain &&
      choices.some(a => same(t, a.fix)));
    const meeting = notes.find(n => n.uncertain && n.text.startsWith(heard + " and ") &&
      choices.some(a => same(n, a.fix)) && /\bdiscussed\b/i.test(n.text));
    if (!owner || !meeting || !same(fix, meeting) && !same(fix, owner)) continue;
    meeting.nameChoice = { heard, suggested };
    meeting.reason = "Two transcript suggestions read “" + suggested + "” instead of “" + heard +
      "”. Check whether this participant and the task owner are the same person.";
    owner.reason = "Check the owner. The transcript also contained “" + heard + "”.";
    remove.add(fix);
  }
  return items.filter(i => !remove.has(i));
}

function noteTitle(items) {
  const first = items[0];
  if (!first) return "";
  const schedule = items.filter(i => i.kind === "Schedule");
  const actions = items.filter(i => i.kind === "Action items");
  const qs = items.filter(i => i.kind === "Questions");
  const discussion = items.filter(i => i.kind === "Notes").map(i =>
    i.text.match(/\bdiscussed (?:the |our )?([\w -]{2,55} (?:prototype|project|launch|design|roadmap))(?= (?:yesterday|today)\b|[.,!?]|$)/i)?.[1]).filter(Boolean);
  if (discussion.length === 1) {
    const subject = discussion[0].replace(/\b[a-z]/g, c => c.toUpperCase());
    return subject + (actions.length ? " Planning" : " Discussion");
  }
  const budget = items.find(i => ["Approved budget", "Final budget", "Budget"].includes(i.title));
  if (budget) return (budget.title === "Approved budget" ? "Approved budget · " : "Budget · ") + budget.text.split(" ")[0];
  const reassign = items.find(i => i.title === "Reassignment");
  if (reassign) {
    const base = reassign.text.split("(")[0].trim();
    return (schedule.length ? base + " & schedule update" : base).slice(0, 100);
  }
  const team = items.find(i => i.title === "Project team");
  if (team) {
    const proj = team.text.match(/working on ([\w -]{2,40})/i);
    if (proj) return (proj[1].trim()[0].toUpperCase() + proj[1].trim().slice(1) + " · team tasks").slice(0, 100);
  }
  let topic = "";
  if (schedule.length > 1) {
    topic = schedule.slice(0, 2).map(i => i.text.replace(/^(our|the) /i, "")).join(" & ");
  } else if (schedule.length) {
    const event = schedule[0];
    topic = event.text.includes(" · ") ? event.text.split(" · ").slice(1).join(" · ") :
      event.text.replace(/ with .*\(check surname\)$/, "");
    const when = (event.detail || "").replace(/ \(tentative.*\)$/i, " (tentative)");
    if (when && topic.toLowerCase() === when.toLowerCase() && actions.length === 1 &&
        actions[0].detail?.endsWith(" · " + when)) topic = actions[0].text;
    if (when && topic.toLowerCase() !== when.toLowerCase()) topic += " · " + when;
  } else if (actions.length) {
    topic = actions.slice(0, 2).map(i => i.text.replace(/^(?:only )?(?:work on|complete|handle|prepare|continue working on) (?:the )?/i, "")).join(" & ");
    if (actions.length > 2) topic += " +" + (actions.length - 2);
  } else if (qs.length >= 2) {
    topic = qs.slice(0, 2).map(q => q.text.replace(/^(?:have we |when are we |should we |can we |do we )/i, "").replace(/\?$/, "")).join(" · ");
  }
  if (topic) return (topic[0].toUpperCase() + topic.slice(1)).slice(0, 100);
  const generic = ["Deferred", "Reserve", "Project", "Previous plan", "Transcript excerpt", "Action", "Amounts and units", "Check time", "Meeting Notes"];
  if (first.title && !generic.includes(first.title)) return first.title;
  const words = first.text.trim().split(/\s+/);
  return words.slice(0, 7).join(" ") + (words.length > 7 ? "…" : "");
}

function detectUpdates(items, prior) {
  const updates = [];
  const norm = s => (s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  const recent = (prior || []).filter(n => n.engine !== "Sample").slice(0, 12);
  for (const item of items) {
    if (item.title === "Reassignment" && item.reassigned_from && item.reassigned_to) {
      const fromKey = norm(item.reassigned_from).slice(0, 4);
      const taskTokens = norm(item.text.split("(")[0]).split(" ").filter(w => w.length > 3 && !["takes", "over", "back"].includes(w));
      for (const prev of recent) {
        const hit = (prev.items || []).find(p =>
          p.kind === "Action items" &&
          (norm(p.detail).includes(fromKey) || taskTokens.some(t => norm(p.text).includes(t)))
        );
        if (hit) {
          updates.push({
            noteId: prev.id,
            noteTitle: prev.title,
            summary: `Reassigned from ${item.reassigned_from} → ${item.reassigned_to} (earlier in “${prev.title}”)`,
          });
          break;
        }
      }
    }
    if (item.kind === "Schedule" && /^postponed until/i.test(item.detail || "")) {
      const subjTokens = norm(item.text).split(" ").filter(w => w.length > 3);
      for (const prev of recent) {
        const hit = (prev.items || []).find(p =>
          (p.kind === "Schedule" || p.kind === "Action items") && p.detail &&
          subjTokens.some(t => norm(p.text).includes(t))
        );
        if (hit) {
          updates.push({
            noteId: prev.id,
            noteTitle: prev.title,
            summary: `${item.text}: updated from ${hit.detail} → ${item.detail} (earlier in “${prev.title}”)`,
          });
          break;
        }
      }
    }
  }
  return updates;
}

const { icon, esc } = WM;
let startClock, pausedAt;
function stopAfter(ms) {
  clearTimeout(stopTimer);
  stopTimer = setTimeout(() => {
    if (recorder?.state === "recording") recorder.stop();
  }, ms);
}
function recorderUI(live) {
  $("timer").hidden = !live;
  $("record-button").hidden = !live;
  $("pause").hidden = !live;
  $("record-glyph").outerHTML = icon(live ? "square" : "mic").replace("<svg", '<svg id="record-glyph"');
  $("pause").innerHTML = icon("pause") + "Pause";
  if (live) {
    document.querySelector(".record-actions").hidden = false;
    document.querySelector(".shortcut").hidden = true;
  }
}
$("pause").onclick = () => {
  if (recorder?.state === "recording") {
    recorder.pause();
    SpeechPilot.pause(true);
    clearTimeout(stopTimer);
    pausedAt = performance.now();
    $("state").textContent = "Paused";
    $("pause").innerHTML = icon("play") + "Resume";
    $("status").textContent = "Recording paused";
    drawWave();
  } else if (recorder?.state === "paused") {
    recorder.resume();
    SpeechPilot.pause(false);
    startClock += performance.now() - pausedAt;
    pausedAt = 0;
    stopAfter(295000 - performance.now() + startClock);
    $("state").textContent = "Recording";
    $("pause").innerHTML = icon("pause") + "Pause";
    $("status").textContent = "Stops automatically at 4:55";
  }
};
function route() {
  if (busy) {
    history.replaceState(null, "", "#record");
    WM.toast("Finish or discard this recording first.");
    return;
  }
  const pages = ["record", "assistant", "copilot", "notes", "memory", "activity", "reminders"];
  const page = pages.includes(location.hash.slice(1)) ? location.hash.slice(1) : "record";
  WM.close();
  window.speechSynthesis?.cancel();
  if (!["assistant", "activity"].includes(page)) window.Assistant?.stop();
  if (!["memory", "copilot"].includes(page)) window.Vault?.stop();
  pages.forEach((p) => ($(p).hidden = p !== page));
  $("modes").hidden = !pages.slice(0, 3).includes(page);
  document.querySelectorAll("#modes a,#nav a").forEach((a) => {
    const active = a.hash === "#" + page || (a.closest("#nav") && !$("modes").hidden && a.hash === "#record");
    if (active) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  document.title = "Wingman · " + (page === "copilot" ? "Co-pilot" : page[0].toUpperCase() + page.slice(1));
  if (page === "record") drawWave();
  if (page === "notes") renderSaved();
  if (page === "memory" || page === "copilot") Vault.show(page);
  if (page === "assistant" || page === "activity") Assistant.show(page);
  if (page === "reminders") Planner.show();
  window.scrollTo(0, 0);
}
function run(fn) {
  try {
    fn();
  } catch (error) {
    WM.toast(error.message);
  }
}
// Only review metadata survives. Keep identity estimates out of task owners and search.
function voiceAudit(segments) {
  const labels = new Map([
    ["possible", "Possibly you"], ["no_match", "No confident match"],
    ["unclear", "Skipped · unclear speaker"], ["duration", "Skipped · under 3 seconds of clear speech"],
    ["coverage", "Skipped · insufficient speaker coverage"], ["multiple", "Skipped · overlapping speakers"],
    ["no_speech_turn", "Skipped · no speaker detected"],
    ["limit", "Skipped · comparison limit"], ["unavailable", "Comparison unavailable"],
  ]);
  return segments.flatMap(line => {
    if (!labels.has(line.voice_check)) return [];
    const speaker = /^Speaker [0-9]+$/.test(line.speaker) ? line.speaker : "Unclear";
    const group = Number.isInteger(line.voice_group) ? " · Group " + line.voice_group : "";
    return [time(line.start_ms) + " · " + speaker + group + " · " + labels.get(line.voice_check)];
  });
}

function saveNote(title, items, engine = "Manual", created = Date.now(), review = "", voiceChecks = []) {
  const id = crypto.randomUUID();
  const isGenerated = engine !== "Manual" && engine !== "Sample";
  const hasFinancial = items.some(i => i.financial);
  const hasFlagged = items.some(i => i.uncertain);
  const draft = isGenerated && (hasFinancial || hasFlagged);
  const existing = WM.prefs().private ? [] : loadNotes();
  const updates = isGenerated ? detectUpdates(items, existing) : [];
  const entry = {
    id, created, engine, title, items,
    ...(draft ? { draft: true } : {}),
    ...(updates.length ? { updates } : {}),
    ...(review ? { review } : {}),
    ...(voiceChecks.length ? { voiceChecks } : {}),
  };
  if (WM.prefs().private) {
    WM.modal(
      "Private note",
      '<p class="subtle">Temporary preview · Closing discards this note.</p><h3>' +
        esc(title) +
        "</h3>" +
        (review ? "<p>" + esc(review) + "</p>" : "") +
        items
          .map(
            (i) =>
              `<div><small>${esc(i.kind)}</small><p>${esc(i.text)}</p><small>${esc(i.detail)}</small></div>`,
          )
          .join(""),
    );
    return;
  }
  persist([entry, ...existing]);
  $("saved-status").textContent = draft
    ? (hasFinancial
        ? "Saved as draft · Review financial details and confirm by voice or typing."
        : "Saved as draft · Review flagged items and confirm by voice or typing.")
    : "Saved automatically · Check names, amounts and dates.";
  $("search").value = "";
  setFilter("All");
  renderSaved(id);
  return id;
}
function openNote(id) {
  WM.close();
  $("search").value = "";
  setFilter("All");
  location.hash = "notes";
  renderSaved(id);
  requestAnimationFrame(() => {
    const group = [...$("saved").children].find((d) => d.dataset.id === id);
    if (group) group.scrollIntoView({ block: "nearest" });
  });
}
function sample() {
  const items = [
    {
      kind: "Notes",
      text: "Deepraj will lead hardware testing. We’ll review the first wearable at Friday’s lab session.",
      source: "00:12",
    },
    {
      kind: "Decisions",
      text: "Keep the prototype budget at ₹45,000. Use open-ear audio for the first test.",
      source: "01:04",
    },
    {
      kind: "Action items",
      text: "Send the updated hardware brief to Deepraj.",
      detail: "Siddharth · Thursday, 2 PM",
      source: "02:10",
    },
    {
      kind: "Schedule",
      text: "Prototype review in the electronics lab",
      detail: "Friday, 4 PM",
      source: "03:21",
    },
    {
      kind: "Questions",
      text: "How long can the battery last with continuous transcription?",
      detail: "Open",
      source: "04:05",
    },
    {
      kind: "Questions",
      text: "Who will lead the hardware tests?",
      detail: "Answered · Deepraj",
      source: "04:22",
    },
    { kind: "Commands", text: "Draft a follow-up email for Deepraj.", detail: "Proposed · No email sent" },
    {
      kind: "Suggested transcript fixes",
      text: "“open air audio” → “open-ear audio”",
      detail: "Review the device terminology.",
    },
  ];
  WM.modal(
    "Sample conversation",
    '<p>Wingman prototype review</p><p class="subtle">Create an example with decisions, tasks, questions and a follow-up. You can edit or remove it like any note.</p><button id="create-sample" class="btn primary">Open sample note</button>',
  );
  $("create-sample").onclick = () =>
    run(() => {
      WM.close();
      const id = saveNote("Wingman prototype review", items, "Sample");
      if (id) openNote(id);
    });
}
function followUp(entry) {
  const excerpts = entry.items
    .filter((i) => !i.uncertain && !["Commands", "Suggested transcript fixes", "Questions"].includes(i.kind))
    .map((i) => [i.text, i.detail].filter(Boolean).join(" · "))
    .join("\n");
  WM.form(
    "Draft a follow-up",
    `<p>${esc(entry.title)}</p><label>Recipient<input name="recipient" required maxlength="120" placeholder="Name or email"></label>
 <label>Points to include<textarea name="body" rows="7" required>${esc(excerpts)}</textarea></label>
 <small>Simulated email. ${WM.prefs().private ? "The draft stays in this private session." : "A separate copy stays in Activity even if you delete the note."}</small>`,
    "Create draft",
    (d) => {
      if (!d.recipient.trim() || !d.body.trim()) return WM.toast("Enter a recipient and points to include.");
      WM.close();
      if (!loadNotes().some((n) => n.id === entry.id && JSON.stringify(n) === JSON.stringify(entry))) {
        saved = loadNotes();
        renderSaved();
        return WM.toast("The source note changed. Review it again.");
      }
      Assistant.draftNote(entry, d.recipient.trim(), d.body.trim());
    },
  );
}
function changeNote(entry, items, title = entry.title, afterSave, extra = {}) {
  if (WM.prefs().private) return WM.toast("Exit private mode to change saved notes.");
  run(() => {
    const latest = loadNotes();
    if (!latest.some((n) => n.id === entry.id && JSON.stringify(n) === JSON.stringify(entry))) {
      saved = latest;
      renderSaved();
      throw new Error("This note changed in another tab. Check it again.");
    }
    const stillUncertain = items.some((i) => i.uncertain);
    const nextDraft = "draft" in extra ? extra.draft : (entry.draft && stillUncertain);
    persist(
      latest.flatMap((n) =>
        n.id !== entry.id
          ? [n]
          : items.length
            ? [{ ...entry, ...extra, items, title, draft: !!nextDraft, revision: crypto.randomUUID() }]
            : [],
      ),
    );
    afterSave?.();
    if (!items.length && entry.transcript)
      audioArchive(entry.id, null).catch(() => WM.toast("Clear site data to remove the archived audio."));
    $("saved-status").textContent = !items.length ? "Note deleted." : nextDraft ? "Draft updated." : "Note confirmed and saved.";
    renderSaved(items.length ? entry.id : null);
  });
}

function confirmAllItems(entry) {
  const confirmed = entry.items.map((i) => {
    const next = { ...i, uncertain: false, status: i.status && ["Pending", "Tentative", "Deferred", "Unresolved"].includes(i.status) ? i.status : "Confirmed" };
    delete next.reason;
    delete next.reviewPair;
    return next;
  });
  changeNote(entry, confirmed, entry.title, () => WM.toast("Note confirmed and saved."), { draft: false });
}

function editAllInline(entry) {
  if (WM.prefs().private) return WM.toast("Exit private mode to change saved notes.");
  const rows = entry.items.map((it, idx) =>
    `<div class="review-row">
      <small>${esc(it.kind)}${it.title ? " · " + esc(it.title) : ""}${it.financial ? " · Financial" : ""}</small>
      <input name="text_${idx}" value="${esc(it.text)}" required maxlength="2000" aria-label="Item ${idx + 1} text">
      <input name="detail_${idx}" value="${esc(it.detail || "")}" maxlength="400" placeholder="Owner, deadline, or answer" aria-label="Item ${idx + 1} detail">
    </div>`
  ).join("");
  WM.form(
    "Review & edit note",
    `<p class="subtle">Edit any line directly below, then confirm to finalize this note.</p>
     <label>Title<input name="title" required maxlength="130" value="${esc(entry.title)}"></label>
     <div class="stack">${rows}</div>`,
    "Confirm & save note",
    (d) => {
      const nextTitle = (d.title || "").trim() || entry.title;
      const nextItems = entry.items.map((it, idx) => {
        const text = (d[`text_${idx}`] || "").trim() || it.text;
        const detail = (d[`detail_${idx}`] || "").trim();
        const next = {
          ...it, text, detail, uncertain: false,
          status: it.status && ["Pending", "Tentative", "Deferred", "Unresolved"].includes(it.status) ? it.status : "Confirmed",
        };
        delete next.reason;
        delete next.reviewPair;
        return next;
      });
      WM.close();
      changeNote(entry, nextItems, nextTitle, () => {
        entry.items.forEach((orig, idx) => {
          if (entry.engine !== "Sample" && entry.engine !== "Manual") SpeechPilot.learnOwner(orig, nextItems[idx]);
        });
        WM.toast("Note confirmed and saved.");
      }, { draft: false });
    },
  );
}

async function applyReviewCommand(entry, command) {
  const cmd = command.trim();
  if (!cmd) return;
  try {
    const res = await request("/api/note-edit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: entry.title, items: entry.items, command: cmd }),
    });
    if (res.action === "confirm") {
      confirmAllItems(entry);
      return;
    }
    if (res.action === "discard") {
      changeNote(entry, []);
      WM.toast(res.summary || "Draft discarded.");
      return;
    }
    if (res.action === "edit") {
      changeNote(entry, res.items, res.title || entry.title, () => {
        if (Array.isArray(res.learned_pair) && res.learned_pair.length === 2) {
          SpeechPilot.learnPair?.(res.learned_pair[0], res.learned_pair[1]);
        }
        WM.toast(res.summary || "Updated draft.");
      }, { draft: res.items.some(i => i.uncertain || i.financial) });
      return;
    }
    WM.toast(res.summary || "Try saying 'confirm' or 'change X to Y'.");
  } catch (err) {
    // Offline fallback for confirm / discard if local server is unreachable
    if (/^(?:yes,?\s*)?(?:confirm|looks good|save|all correct|haan theek hai)/i.test(cmd)) {
      confirmAllItems(entry);
      return;
    }
    WM.toast(err.message || "Could not apply review command.");
  }
}

let reviewRec;
async function toggleVoiceReview(entry, button, statusEl) {
  if (reviewRec?.state === "recording") {
    button.disabled = true;
    reviewRec.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    return WM.toast("Voice commands require microphone access. Type your edit instead.");
  }
  try {
    const s = await navigator.mediaDevices.getUserMedia({ audio: true });
    const chunks = [];
    const rec = new MediaRecorder(s);
    reviewRec = rec;
    rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    rec.onstop = async () => {
      s.getTracks().forEach((t) => t.stop());
      reviewRec = null;
      button.innerHTML = icon("mic") + "Speak";
      button.disabled = false;
      statusEl.textContent = "Transcribing voice command…";
      try {
        const blob = new Blob(chunks, { type: rec.mimeType });
        const transcript = await Recorder.dictation(blob, () => true);
        if (!transcript) {
          statusEl.textContent = "Didn't catch that. Try again or type your change.";
          return;
        }
        statusEl.textContent = `Heard: “${transcript}”`;
        await applyReviewCommand(entry, transcript);
      } catch (e) {
        statusEl.textContent = e.message || "Voice command failed.";
      }
    };
    rec.start();
    button.innerHTML = icon("square") + "Stop";
    statusEl.textContent = "Listening… say 'confirm' or 'change X to Y'.";
    setTimeout(() => { if (rec.state === "recording") rec.stop(); }, 15000);
  } catch {
    WM.toast("Allow microphone access to speak edits.");
  }
}
const types = [
  "Notes",
  "Highlights",
  "Decisions",
  "Action items",
  "Schedule",
  "Questions",
  "Commands",
  "Suggested transcript fixes",
];
function reviewPair(entry, pair) {
  if (WM.prefs().private) return WM.toast("Exit private mode to change saved notes.");
  const event = pair.find(i => i.kind === "Schedule");
  const other = pair.find(i => i !== event);
  const task = other.kind === "Action items";
  const label = (name, text, value) =>
    `<label>${text}<input required name="${name}" maxlength="1000" value="${esc(value)}"></label>`;
  WM.form(task ? "Review task and schedule" : "Review question and schedule",
    `<p class="subtle">${esc([...new Set(pair.map(i => i.reason).filter(Boolean))].join(" "))}</p>` +
    label("text", task ? "Task" : "Question", other.text) +
    label("subject", task ? "Owner" : "Event", task ? other.detail.split(" · ")[0] : event.text) +
    label("when", "Date and time", event.detail), "Confirm both", d => {
      const text = d.text.trim(), subject = d.subject.trim(), when = d.when.trim();
      if (!text || !subject || !when) return WM.toast("Complete all three fields.");
      const clear = {uncertain:false, reason:undefined, reviewPair:undefined};
      const next = {...other, ...clear, text, detail:task ? subject + " · " + when : other.detail};
      const schedule = {...event, ...clear, text:task ? subject + " · " + text : subject, detail:when};
      WM.close();
      changeNote(entry, entry.items.map(i => i === other ? next : i === event ? schedule : i),
        entry.title, () => { if (task) SpeechPilot.learnOwner(other, next); });
    });
}

function reviewGroups(items) {
  const groups = new Map();
  for (const item of items.filter(i => i.uncertain)) {
    const key = item.reviewPair || item;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  return groups;
}

function editNote(entry, item) {
  if (entry && WM.prefs().private) return WM.toast("Exit private mode to change saved notes.");
  const kind = item?.kind || "Notes";
  WM.form(
    entry ? (item ? "Edit item" : "Add item") : "New note",
    (!entry
      ? '<label>Title<input name="title" maxlength="130" required placeholder="Conversation topic"></label>'
      : "") +
      `<label>Section<select name="kind">${[...new Set([...types, kind])].map((k) => `<option ${k === kind ? "selected" : ""}>${esc(k)}</option>`).join("")}</select></label>
 <label>Content<textarea name="text" required maxlength="8000" placeholder="What would you like to remember?">${esc(item?.text)}</textarea></label>
 <label>Details<input name="detail" value="${esc(item?.detail)}" placeholder="Owner, deadline or answer"></label>`,
    item?.uncertain
      ? "Confirm reviewed item"
      : entry
        ? "Save changes"
        : WM.prefs().private
          ? "Preview"
          : "Create note",
    (d) =>
      run(() => {
        if (!d.text.trim() || (!entry && !d.title.trim())) return WM.toast("Enter a title and note.");
        WM.close();
        const next = {
          ...item,
          uncertain: false,
          reason: undefined,
          kind: d.kind,
          text: d.text.trim(),
          detail: d.detail.trim(),
        };
        if (entry)
          changeNote(entry, item ? entry.items.map((i) => (i === item ? next : i)) : [...entry.items, next],
            entry.title, () => {
              if (entry.engine !== "Sample" && entry.engine !== "Manual") SpeechPilot.learnOwner(item, next);
            });
        else saveNote(d.title.trim(), [next]);
      }),
  );
}
$("new-note").onclick = () => editNote();
function uiButton(parent, glyph, label, fn, compact = false) {
  const b = make("button", "", compact ? "icon-btn" : "btn");
  b.title = label;
  b.setAttribute("aria-label", label);
  b.innerHTML = icon(glyph) + (compact ? "" : esc(label));
  b.onclick = fn;
  parent.append(b);
  return b;
}
function itemSection(item) {
  if (item.kind === "Suggested transcript fixes") return "Suggested transcript fixes";
  if (item.kind === "Notes" && item.financial) return "Financials";
  if (item.kind === "Decisions" || (item.kind === "Notes" && (
    ["Reassignment", "Do not send", "Deferred", "On hold", "Previous plan"].includes(item.title) ||
    item.status === "Deferred"
  ))) return "Decisions & updates";
  if (item.kind === "Action items") return "Tasks & owners";
  if (item.kind === "Questions") return "Questions & answers";
  return item.kind;
}
const SECTION_ORDER = [
  "Financials",
  "Decisions & updates",
  "Notes",
  "Highlights",
  "Tasks & owners",
  "Schedule",
  "Questions & answers",
  "Commands",
  "Suggested transcript fixes",
];

function statusBadge(text, tone) {
  return make("span", text, "badge badge-" + tone);
}

function renderSaved(expand) {
  const open = new Set([...$("saved").querySelectorAll(".panel[open]")].map((n) => n.dataset.id));
  const query = $("search").value.trim().toLowerCase();
  for (const g of $("saved").children) g.dispatchEvent(new Event("archive-dispose"));
  $("saved").replaceChildren();
  for (const entry of saved) {
    const kinds = [...new Set(entry.items.map((i) => i.kind))];
    if (filter !== "All" && !kinds.includes(filter)) continue;
    const date = entry.created
      ? new Date(entry.created).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
      : "Earlier recording";
    if (
      ![entry.title, date, entry.engine, ...entry.items.flatMap((i) => [i.title, i.text, i.detail, i.kind, i.status])]
        .join(" ")
        .toLowerCase()
        .includes(query)
    )
      continue;
    const group = make("details", "", "panel" + (entry.draft ? " is-draft" : ""));
    group.dataset.id = entry.id;
    group.open = open.has(entry.id) || expand === entry.id;
    const banner = make("summary", "", "note-banner");
    const hasFin = entry.items.some((i) => i.financial);
    banner.innerHTML = `<span class="setting-icon">${icon(entry.engine === "Manual" ? "file-text" : entry.engine === "Sample" ? "flask-conical" : hasFin ? "indian-rupee" : "audio-lines")}</span><div class="grow"><small>${esc([date, entry.engine].filter(Boolean).join(" · "))}</small><h3>${esc(entry.title)}</h3><small>${kinds.map((k) => esc(k) + " (" + entry.items.filter((i) => i.kind === k).length + ")").join(" · ")}</small></div>${icon("chevron-down")}`;
    const uncertain = entry.items.filter((i) => i.uncertain).length;
    const groups = reviewGroups(entry.items);
    const metaRow = make("div", "", "badge-row");
    if (entry.draft) metaRow.append(statusBadge(hasFin ? "Draft · Financial review" : "Draft · Needs review", "warn"));
    if (uncertain) metaRow.append(statusBadge(groups.size + (groups.size === 1 ? " review" : " reviews"), "warn"));
    if (entry.updates?.length) metaRow.append(statusBadge("Updates earlier note", "info"));
    if (metaRow.children.length) banner.querySelector(".grow").append(metaRow);
    group.append(banner);
    const tools = make("div", "", "note-tools row");
    uiButton(tools, "volume-2", "Read aloud", () => {
      if (window.speechSynthesis?.speaking) window.speechSynthesis.cancel();
      else WM.speak(entry.items.map((i) => [i.text, i.detail].filter(Boolean).join(". ")).join(". "));
    });
    if (entry.engine !== "Sample" && !WM.prefs().private && agentReady)
      uiButton(tools, "sparkles", "Ask about this note", () => Assistant.forNote(entry.id));
    uiButton(tools, "mail", "Draft email", () => followUp(entry));
    uiButton(tools, "plus", "Add item", () => editNote(entry));
    uiButton(tools, "pencil", "Rename", () =>
      WM.form(
        "Rename note",
        `<label>Title<input required name="title" value="${esc(entry.title)}" maxlength="130"></label>`,
        "Rename",
        (d) => {
          if (d.title.trim()) {
            WM.close();
            changeNote(entry, entry.items, d.title.trim());
          }
        },
      ),
    );
    group.append(tools);
    if ((entry.draft || uncertain) && entry.engine !== "Sample" && entry.engine !== "Manual" && !WM.prefs().private) {
      const box = make("div", "", "review-box");
      box.append(
        make("h3", hasFin ? "Review financial details before finalizing" : "Review note before finalizing"),
        make("p", "Speak or type a change (e.g. “change marketing to 12500”, “change 19 minutes to 90 minutes”, or “confirm”), or edit items directly.", "subtle"),
      );
      const form = make("form", "", "review-cmd row");
      const input = make("input", "", "grow");
      input.name = "command";
      input.placeholder = "Type or speak: confirm, change X to Y, remove item 2…";
      input.setAttribute("aria-label", "Review command");
      const applyBtn = make("button", "", "btn");
      applyBtn.type = "submit";
      applyBtn.textContent = "Apply";
      const voiceBtn = make("button", "", "btn");
      voiceBtn.type = "button";
      voiceBtn.innerHTML = icon("mic") + "Speak";
      voiceBtn.setAttribute("aria-label", "Speak review command");
      const cmdStatus = make("small", "", "subtle");
      voiceBtn.onclick = () => toggleVoiceReview(entry, voiceBtn, cmdStatus);
      form.onsubmit = (e) => {
        e.preventDefault();
        applyReviewCommand(entry, input.value);
        input.value = "";
      };
      form.append(input, applyBtn, voiceBtn);
      const actionsRow = make("div", "", "row review-actions");
      const confirmBtn = uiButton(actionsRow, "check-circle-2", "Confirm & save", () => confirmAllItems(entry));
      confirmBtn.className = "btn primary";
      uiButton(actionsRow, "list-checks", "Edit all inline", () => editAllInline(entry));
      box.append(form, cmdStatus, actionsRow);
      group.append(box);
    }
    if (entry.updates?.length) {
      const ubox = make("div", "", "updates-box");
      ubox.append(make("small", "Updated from earlier recording"));
      for (const u of entry.updates) {
        const line = make("div", "", "row");
        line.append(make("span", u.summary, "grow"));
        if (saved.some((n) => n.id === u.noteId)) {
          uiButton(line, "arrow-up-right", "Open earlier", () => openNote(u.noteId));
        }
        ubox.append(line);
      }
      group.append(ubox);
    }
    if (entry.voiceChecks?.length) {
      const log = make("details", "", "fixes-group");
      const matches = new Set(entry.voiceChecks.filter(line => line.endsWith("Possibly you"))
        .map((line, i) => line.match(/Group \d+/)?.[0] || i)).size;
      log.append(make("summary", "Voice review · " + matches + (matches === 1 ? " possible match" : " possible matches")));
      log.append(make("p", "Lines in a group share one comparison. Estimates cannot assign work or verify identity.", "subtle"));
      for (const line of entry.voiceChecks) log.append(make("p", line, "subtle"));
      group.append(log);
    }
    if (entry.review) {
      // Recompute after confirmation or deletion, including older saved notes.
      const original = entry.review.replace(/^\d+ items? needs? review across all checks\. /, "");
      const current = uncertain ? uncertain + (uncertain === 1 ? " item needs" : " items need") +
        " review across all checks. " : "";
      group.append(make("p", current + original, "subtle"));
    }
    const grouped = new Map();
    for (const item of entry.items) {
      const sec = itemSection(item);
      if (!grouped.has(sec)) grouped.set(sec, []);
      grouped.get(sec).push(item);
    }
    const orderedSections = [...grouped.keys()].sort((a, b) => {
      const ia = SECTION_ORDER.indexOf(a), ib = SECTION_ORDER.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
    for (const sec of orderedSections) {
      const container = sec === "Suggested transcript fixes" ? make("details", "", "fixes-group") : group;
      if (sec === "Suggested transcript fixes") {
        container.append(make("summary", `${sec} (${grouped.get(sec).length})`));
        group.append(container);
      } else {
        group.append(make("h2", sec));
      }
      for (const item of grouped.get(sec)) {
        const kind = item.kind;
        const card = make("article", "", "note-item" + (item.financial ? " is-financial" : ""));
        const body = make("div", "", "grow");
        const headerRow = make("div", "", "badge-row");
        if (item.title && item.title !== entry.title) headerRow.append(make("h3", item.title));
        if (item.financial) headerRow.append(statusBadge("Financial", "fin"));
        if (item.status) {
          const tone = item.status === "Confirmed" ? "ok"
            : ["Tentative", "Review"].includes(item.status) ? "warn"
            : ["Pending", "Unresolved"].includes(item.status) ? "info" : "muted";
          headerRow.append(statusBadge(item.status, tone));
        }
        if (headerRow.children.length) body.append(headerRow);
        body.append(make("p", item.text));
        if (item.detail) body.append(make("small", item.detail, kind === "Questions" ? "qa-answer" : ""));
        if (item.leadMinutes) {
          const timing = Planner.noteTiming(item, entry.created);
          body.append(make("small", timing.alert
            ? "Requested reminder · " + new Date(timing.alert).toLocaleString(undefined,
                {weekday:"long", hour:"numeric", minute:"2-digit"}) + " · confirm separately in Reminders"
            : "Check reminder deadline"));
        }
        if (item.source) body.append(make("small", item.source));
        if (item.uncertain) {
          body.append(make("small", "Review needed · " + (item.reason || "Check the original wording.")));
          const choice = item.nameChoice;
          if (choice && item.text.startsWith(choice.heard + " and ") &&
              /^[A-Z][a-z'-]{2,30}$/.test(choice.suggested)) {
            uiButton(body, "pencil", "Use " + choice.suggested + " here", () => {
              const next = { ...item, text: choice.suggested + item.text.slice(choice.heard.length),
                reason: "Name updated for this mention. Review the discussion before confirming." };
              delete next.nameChoice;
              changeNote(entry, entry.items.map(i => i === item ? next : i));
            });
          }
          const pair = groups.get(item.reviewPair);
          if (pair?.length === 2 && pair.some(i => i.kind === "Schedule"))
            uiButton(body, "scan-eye", "Review both", () => reviewPair(entry, pair));
          else uiButton(body, "scan-eye", "Review item", () => editNote(entry, item));
        } else if (!entry.draft && ["Action items", "Schedule"].includes(kind))
          uiButton(body, "bell-plus", "Remind me", () => Planner.create(item.text, undefined, entry.id, null, null, Planner.noteTiming(item, entry.created)));
        if (kind === "Questions") uiButton(body, "sparkles", "Ask Wingman", () => Assistant.ask(item.text));
        if (!item.uncertain && kind === "Commands")
          uiButton(body, "arrow-up-right", "Review command", () => Assistant.prepare(item.text));
        card.append(body);
        uiButton(card, "pencil", "Edit item", () => editNote(entry, item), true);
        uiButton(
          card,
          "trash-2",
          "Delete item",
          () =>
            WM.confirm(
              "Delete item?",
              entry.items.length === 1
                ? "This removes the last item and the note."
                : "Remove this item from the note?",
              "Delete",
              () =>
                changeNote(
                  entry,
                  entry.items.filter((i) => i !== item),
                ),
            ),
          true,
        );
        container.append(card);
      }
    }
    appendRecording(group, entry);
    uiButton(group, "trash-2", "Delete note", () =>
      WM.confirm(
        "Delete note?",
        "Delete this note and any archived recording? Independent reminders and existing commands will remain.",
        "Delete note",
        () => changeNote(entry, []),
      ),
    ).className = "btn danger remove";
    group.ontoggle = () => {
      if (!group.open) {
        group.querySelector("audio")?.pause();
        window.speechSynthesis?.cancel();
      }
    };
    $("saved").append(group);
  }
  $("empty-notes").hidden = !!$("saved").children.length;
  $("empty-notes").innerHTML = saved.length
    ? '<h2>No matching notes</h2><button class="btn" id="reset-query">Clear filters</button>'
    : icon("notebook-text") +
      '<h2>Your first note starts here</h2><p>Record a conversation or import an audio file. Notes, commitments and questions will appear here.</p><a class="btn primary" href="#record">Start a recording</a>';
  if ($("reset-query"))
    $("reset-query").onclick = () => {
      $("search").value = "";
      setFilter("All");
      renderSaved();
    };
}
function setFilter(value) {
  filter = value;
  for (const b of $("filters").children) b.setAttribute("aria-pressed", b.textContent === value);
}
for (const name of ["All", "Action items", "Schedule", "Questions", "Decisions", "Commands"]) {
  const button = make("button", name);
  button.onclick = () => {
    setFilter(name);
    renderSaved();
  };
  $("filters").append(button);
}
setFilter("All");
$("search").oninput = () => renderSaved();
window.addEventListener("storage", (e) => {
  if (e.key === savedKey || !e.key) {
    saved = loadNotes();
    renderSaved();
  }
});
renderSaved();
function browserTranscribe(pcm, language) {
  return new Promise((resolve, reject) => {
    worker ||= new Worker("/whisper-worker.js", { type: "module" });
    worker.onmessage = ({ data }) => {
      if (data.status) $("status").textContent = data.status;
      else if (data.error) reject(new Error(data.error));
      else resolve(data.text);
    };
    worker.onerror = () => {
      worker.terminate();
      worker = null;
      reject(new Error("Couldn’t load browser Whisper. Check your connection and retry."));
    };
    worker.postMessage({ pcm, language });
  });
}

// Lightweight, extractive fallback. Keep short highlights and never archive a transcript.
function highlights(text, questions) {
  const phrases = text.split(
    /(?<=[.!?।])\s+|[,;]\s+|\s+(?=(?:[Ww]e|[Ii]|[Tt]hey|[A-Z][a-z]+) (?:agreed|decided|will|need to|should)\b)/,
  );
  const items = [];
  for (const phrase of new Set(phrases)) {
    const value = phrase.trim();
    if (value.length < 5 || /^\[.*\]$/.test(value)) continue;
    const question = /[?]$/.test(value);
    if (question && !questions) continue;
    const action = /\b(will|must|need to|todo|please|should|send|prepare|follow up)\b/i.test(value);
    const schedule =
      /\b(today|tomorrow|tonight|\w+day|deadline|next week|\d+(:\d+)?\s*[ap]\.?m)\b|कल|बजे/i.test(value);
    const decision = /\b(agreed|decided|approved|finalised|finalized)\b/i.test(value);
    const command = /^(?:hey[, ]+)?wingman[, ]+/i.test(value);
    const kind = question
      ? "Questions"
      : command
        ? "Commands"
        : decision
          ? "Decisions"
          : action
            ? "Action items"
            : schedule
              ? "Schedule"
              : "Highlights";
    // Keep a bounded excerpt and tell the reviewer when speech was clipped.
    const words = value.split(/\s+/);
    const snippet = words.slice(0, 48).join(" ") + (words.length > 48 ? "…" : "");
    items.push({
      kind,
      text: snippet,
      score: Number(/\d|budget|agreed|decided|important/i.test(value)) * 2 + Number(kind !== "Highlights"),
    });
  }
  return items
    .sort((a, b) => b.score - a.score)
    .slice(0, 12)
    .map(({ kind, text }) => ({ kind, text }));
}

function structured(result, segments) {
  const items = [];
  const citations = new Map();
  const finRe = /₹|\b(?:budget|allocation|subscription|reserve|rupees|cost)\b/i;
  for (const [key, kind] of [
    ["notes", "Notes"],
    ["actions", "Action items"],
    ["schedule", "Schedule"],
    ["questions", "Questions"],
    ["corrections", "Suggested transcript fixes"],
  ]) {
    for (const item of result[key] || []) {
      const ids = item.line_ids || [item.line_id];
      const text = key === "corrections" ? `“${item.original}” → “${item.suggestion}”` : item.text;
      const isFin = Boolean(item.financial || (kind === "Notes" && finRe.test((item.title || "") + " " + text)));
      items.push({
        kind,
        title: item.title,
        ...(item.status ? { status: item.status } : {}),
        ...(Number.isInteger(item.lead_minutes) ? {leadMinutes:item.lead_minutes} : {}),
        ...(isFin ? { financial: true } : {}),
        ...(item.reassigned_from ? { reassigned_from: item.reassigned_from, reassigned_to: item.reassigned_to } : {}),
        ...(item.uncertain ? { uncertain: true, reason: item.reason } : {}),
        text,
        detail:
          key === "corrections"
            ? item.reason
            : key === "questions" && item.answer
              ? [item.status, item.answer].filter(Boolean).join(" · ")
              : [item.owner, item.deadline, item.when].filter(Boolean).join(" · "),
        source: ids.map((id) => time(segments.find((line) => line.id === id).start_ms)).join(", "),
      });
      citations.set(items.at(-1), ids);
    }
  }
  // Remove exact duplicate Notes that already appear verbatim in Action items or Schedule.
  const actionTexts = new Set(
    items.filter(i => i.kind === "Action items" || i.kind === "Schedule")
      .map(i => (i.text || "").toLowerCase().replace(/\s+/g, " ").trim()),
  );
  const deduped = items.filter(i => !(i.kind === "Notes" && actionTexts.has((i.text || "").toLowerCase().replace(/\s+/g, " ").trim())));
  items.length = 0;
  items.push(...deduped);
  // Link only unambiguous pairs from identical, unrounded source IDs.
  for (const event of items.filter(i => i.kind === "Schedule" && i.uncertain && i.detail)) {
    const ids = citations.get(event);
    const matches = items.filter(i => {
      if (!i.uncertain || i.reviewPair || !ids.length || !ids.every(Number.isInteger)) return false;
      const other = citations.get(i);
      if (i.kind === "Action items")
        return JSON.stringify(ids) === JSON.stringify(other) && i.detail === i.detail.split(" · ")[0] + " · " + event.detail
          && event.text === i.detail.split(" · ")[0] + " · " + i.text;
      return i.kind === "Questions" && !i.detail && other.length === 1 && ids.length === 2 &&
        ids[0] === other[0] && i.text.toLowerCase().endsWith(" " + event.text.toLowerCase() + "?");
    });
    if (matches.length === 1) event.reviewPair = matches[0].reviewPair = crypto.randomUUID();
  }
  // A command heard in conversation is only an excerpt for review.
  for (const segment of segments) {
    const command = segment.text.match(/(?:^|[.!?]\s+)(?:hey[ ,]+)?wingman[, ]+([^.!?]{3,240})/i);
    if (command)
      items.push({
        kind: "Commands",
        text: command[1].trim(),
        detail: "Captured only · No action taken",
        source: time(segment.start_ms),
      });
  }
  return organizeRecording(items);
}

function lock(active) {
  busy = active;
  $("private-toggle").disabled = active;
  $("record-caption").hidden = active;
  $("record-button").hidden = active;
  $("import").hidden = active;
  document.querySelector(".shortcut").hidden = active;
  document.querySelector(".record-actions").hidden = active;
  $("record-button").disabled = active;
  $("import").disabled = active;
  document.querySelectorAll(".utility button,.rec-tools button").forEach((b) => (b.disabled = active));
  $("modes").inert = active;
  $("nav").inert = active;
  $("state").textContent = active ? "Processing" : "Ready to record";
  $("record-label").textContent = active ? "Creating notes…" : "Start recording";
}
function reset() {
  pending = null;
  $("use-highlights").hidden = true;
  lock(false);
  $("timer").textContent = "00:00";
  $("retry").hidden = $("discard").hidden = true;
  $("status").textContent = "";
}
async function discardRun() {
  const previous = pending;
  await DevRuns.discard(previous);
  reset();
}
$("discard").onclick = discardRun;
$("use-highlights").onclick = () => {
  pending.opts.notes = false;
  processAudio();
};
async function processAudio() {
  $("use-highlights").hidden = true;
  lock(true);
  $("retry").hidden = $("discard").hidden = true;
  $("status").textContent = "Preparing audio…";
  try {
    const { blob, questions, created, opts } = pending;
    let items, engine, review = "";
    if (!pending.report) {
      await DevRuns.begin(pending);
      const pcm = await decode(blob);
      $("timer").textContent = time(pcm.length / 16);
      if (!pcm.some((v) => Math.abs(v) > 0.002)) throw new Error("No sound detected. Check your microphone.");
      const started = performance.now();
      let report;
      if (opts.model) {
        $("status").textContent = opts.speakers
          ? "Transcribing and estimating speakers…"
          : mac
            ? "Transcribing on Mac…"
            : "Transcribing locally…";
        report = await SpeechPilot.run(pcm, opts);
      } else {
        $("status").textContent = "Preparing Whisper · First use downloads the model…";
        const text = await browserTranscribe(pcm, opts.language);
        report = {
          model: "Browser Whisper Base",
          segments: text ? [{ id: 1, text, start_ms: 0, warnings: [] }] : [],
        };
      }
      if (pending.dev) {
        pending.dev.timings.push({ stage: "transcription", ms: Math.round(performance.now() - started) });
        await DevRuns.save(pending, "transcribed", { raw: structuredClone(report) });
        await DevRuns.compare(pending, pcm);
      }
      if (!report.segments.length) throw new Error("No speech detected.");
      if (opts.review || opts.speakers || report.segments.some((s) => s.warnings.length || SpeechPilot.suggestions(s.text).length)) {
        const revised = await SpeechPilot.review(report, blob);
        if (!revised) return discardRun();
        report.segments = revised;
      }
      pending.report = report;
    }
    const { segments, model } = pending.report;
    await DevRuns.save(pending, "generating", { reviewed: segments });
    const noteStarted = performance.now();
    if (opts.model && opts.notes) {
      $("status").textContent = "Organising notes with Qwen…";
      try {
        const result = await request("/api/notes", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ segments, questions }),
        });
        if (pending.dev) pending.dev.proposal = result;
        items = structured(result, segments);
        engine = model + " · " + (result.engine ||
          (items.length && items.every(item => item.title === "Transcript excerpt") ? "Excerpts for review" : "Qwen"));
        if (result.critique) {
          const { state, flagged, omission, checks } = result.critique;
          review = state === "complete"
            ? "Second model flagged " + flagged + (flagged === 1 ? " item." : " items.") +
              (omission ? " Some details may be missing." : "")
            : state === "too long" ? "This recording exceeded the second model’s review limit."
            : "Second model unavailable. Check the details manually.";
          if (checks?.length) review += " " + checks.join(" ");
        }
      } catch (error) {
        $("use-highlights").hidden = false;
        throw error;
      }
    } else {
      items = highlights(segments.map((s) => s.text).join(" "), questions);
      engine = model + " · Extracted highlights";
    }
    if (!items.length) throw new Error("No usable notes found. Discard to start over.");
    const id = saveNote(noteTitle(items), items, engine, created, review, voiceAudit(segments));
    if (pending.dev) {
      pending.dev.timings.push({ stage: "notes", ms: Math.round(performance.now() - noteStarted) });
      await DevRuns.save(pending, "complete", { note: { id, title: noteTitle(items), items, engine } });
    }
    reset();
    if (!WM.prefs().private) openNote(saved[0].id);
  } catch (error) {
    if (pending?.dev) {
      pending.dev.errors.push({ at: Date.now(), stage: pending.dev.state, message: error.message });
      await DevRuns.save(pending, "failed");
    }
    $("state").textContent = "Not saved";
    $("record-label").textContent = "Processing stopped";
    $("status").textContent = error.message;
    $("retry").hidden = $("discard").hidden = false;
  }
}
$("retry").onclick = processAudio;
$("import").onclick = () => $("file").click();
$("file").onchange = (e) => {
  const blob = e.target.files[0];
  e.target.value = "";
  if (!blob || busy) return;
  if (blob.size > 75 * 1024 * 1024) {
    $("status").textContent = "Choose an audio file under 75 MB.";
    return;
  }
  pending = { blob, opts: SpeechPilot.options(), created: Date.now(), questions: $("questions").checked };
  processAudio();
};

function release() {
  SpeechPilot.stop();
  clearInterval(ticker);
  clearTimeout(stopTimer);
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  context?.close().catch(() => {});
  context = analyser = null;
  recorder = null;
  $("record").classList.remove("live");
  lock(true);
  $("record-button").setAttribute("aria-label", "Start recording");
  recorderUI(false);
  drawWave();
}

$("record-button").onclick = async () => {
  if (recorder && recorder.state !== "inactive") {
    $("record-button").disabled = true;
    recorder.stop();
    return;
  }
  if (busy) return;
  lock(true);
  $("state").textContent = "Allow microphone access";
  $("record-label").textContent = "Waiting for permission";
  $("status").textContent = "Record only with everyone’s permission.";
  try {
    const device = $("mic").value;
    stream = await navigator.mediaDevices.getUserMedia({
      audio: device ? { deviceId: { exact: device } } : true,
    });
    const capture = new MediaRecorder(stream);
    const opts = SpeechPilot.options();
    recorder = capture;
    const chunks = [];
    const created = Date.now(),
      questions = $("questions").checked;
    capture.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data);
    };
    capture.onerror = () => {
      capture.onstop = null;
      release();
      reset();
      $("status").textContent = "Recording failed. Check your microphone.";
    };
    capture.onstop = () => {
      release();
      pending = {
        opts,
        blob: new Blob(chunks, { type: capture.mimeType }),
        created,
        questions,
      };
      processAudio();
    };
    capture.start();
    SpeechPilot.start(stream, opts);
    $("record").classList.add("live");
    $("state").textContent = "Recording";
    $("record-label").textContent = "Stop recording";
    document.querySelector(".shortcut").hidden = false;
    recorderUI(true);
    $("record-button").setAttribute("aria-label", "Stop recording");
    $("record-button").disabled = false;
    $("status").textContent = "Stops automatically at 4:55";
    startClock = performance.now();
    pausedAt = 0;
    context = new AudioContext();
    analyser = context.createAnalyser();
    context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    ticker = setInterval(() => {
      if (pausedAt) return;
      const elapsed = performance.now() - startClock;
      $("timer").textContent = time(elapsed);
      analyser.getFloatTimeDomainData(samples);
      const rms = Math.sqrt(samples.reduce((a, b) => a + b * b, 0) / samples.length);
      drawWave(
        Math.min(1, rms * 9),
        matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : elapsed / 450,
      );
    }, 60);
    stopAfter(295000);
  } catch (error) {
    if (recorder) recorder.onstop = null;
    release();
    reset();
    $("status").textContent =
      error.name === "NotAllowedError"
        ? "Allow microphone access and try again."
        : "Microphone unavailable. Try importing audio.";
  }
};
window.addEventListener("keydown", (e) => {
  if (
    e.code !== "Space" ||
    e.repeat ||
    $("record").hidden ||
    document.querySelector("dialog[open]") ||
    e.target.closest("button:not(#record-button),a,input,select,textarea")
  )
    return;
  e.preventDefault();
  $("record-button").click();
});
window.addEventListener("beforeunload", (e) => {
  if (busy) {
    e.preventDefault();
    e.returnValue = "";
  }
});

$("questions").onchange = () => WM.update({ questions: $("questions").checked });
$("mic").onchange = () => {
  $("mic-label").textContent = $("mic").value
    ? $("mic").selectedOptions[0].textContent
    : "Default microphone";
};
async function settings() {
  $("preferences").showModal();
  const previous = $("mic").value;
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    $("mic").replaceChildren(new Option("System default", ""));
    devices
      .filter((d) => d.kind === "audioinput" && d.deviceId && d.deviceId !== "default")
      .forEach((d, i) => {
        $("mic").add(new Option(d.label || "Microphone " + (i + 1), d.deviceId));
      });
    $("mic").value = previous;
    if ($("mic").selectedIndex < 0) $("mic").value = "";
    $("mic").onchange();
  } catch {
    $("mic").disabled = true;
  }
}

async function init() {
  let state = {};
  if (["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
    try {
      state = await request("/api/recording/status");
    } catch {}
  }
  if (location.origin === "https://accessory-five.vercel.app") {
    try {
      const code = sessionStorage.getItem(macKey);
      if (code) {
        state = await probeMac(code);
        mac = code;
      }
    } catch {
      WM.toast("Mac offline. Using browser Whisper. Reconnect in Settings.");
    }
  }
  setBackend(state);
  $("import").disabled = false;
  if (navigator.mediaDevices?.getUserMedia && window.MediaRecorder) $("record-button").disabled = false;
  else $("status").textContent = "Microphone unavailable. Import audio or use HTTPS.";
}
$("import").disabled = true;
window.Recorder = {
  pairMac,
  loadNotes,
  get agentReady() {
    return agentReady;
  },
  get destination() {
    return mac && !mac.startsWith("local-") ? "Mac via Cloudflare" : "local Mac";
  },
  async dictation(blob, active) {
    const connection = mac;
    const pcm = await decode(blob);
    if (!active() || connection !== mac || !agentReady) return "";
    const report = await SpeechPilot.run(pcm, { ...SpeechPilot.options(), speakers: false });
    return report.segments
      .map((s) => s.text)
      .join(" ")
      .trim();
  },
  async agent(data) {
    if (!agentReady) throw new Error("Connect your updated Mac backend first.");
    const body = JSON.stringify(data);
    if (new Blob([body]).size > 250000) throw new Error("Select fewer sources. The request exceeds 250 KB.");
    return request("/api/agent", { method: "POST", headers: { "Content-Type": "application/json" }, body });
  },
  saveNote,
  openNote,
  settings,
  notes: () => saved,
  sample,
  redraw: route,
  get busy() {
    return busy;
  },
};
window.addEventListener("hashchange", route);
route();
init();
