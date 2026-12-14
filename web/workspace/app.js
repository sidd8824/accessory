"use strict";

const $ = (id) => document.getElementById(id);
const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const notesKey = "wingman.notes";
const examples = {
  budget: ["What was the studio budget?", "I think it was 60,000 with 5% off."],
  deadline: ["When is the prototype deadline?", ""],
  web: ["What is SQLite?", ""],
};
const initialActivity = [{ title: "Waiting for a turn", detail: "Activity will appear here." }];
const icons = { memory: "▤", gate: "◈", ready: "◉", tool: "✧", query: "≋", error: "!" };
let mode = "live";
let context = null;
let pending = null;
let offerTimer;
let sequence = 0;
let request;
let recording;
let ready = false;
let notes = [];
let storedNotes = null;

$("mic").hidden = !local;
$("add-note").hidden = !local;
$("processing-note").textContent = local
  ? "This turn and your notes go to the Wingman server on this computer. Browser speech recognition may use an online service."
  : "This sends your typed turn to Wingman’s server. Use fictional or public information.";
if (local) $("memory-privacy").textContent = "Notes saved here stay in this browser and are evaluated on this computer.";

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function status(label, state = "") {
  $("status").dataset.state = state;
  $("status").querySelector("span").textContent = label;
}

function timeline(events) {
  $("timeline").replaceChildren(...events.map((event) => {
    const item = node("li");
    const icon = node("span", "event-icon", icons[event.kind] || "◌");
    icon.setAttribute("aria-hidden", "true");
    const copy = node("div");
    copy.append(node("strong", "", event.title));
    const timing = Number.isFinite(event.ms) ? ` · ${event.ms} ms` : "";
    if (event.detail) copy.append(node("small", "", event.detail + timing));
    item.append(icon, copy);
    return item;
  }));
}

function addMessage(speaker, text, sources = []) {
  $("empty").hidden = true;
  const message = node("article", "bubble");
  message.append(node("strong", "speaker", speaker), node("p", "", text));
  for (const source of sources) {
    if (/^https:\/\//i.test(source)) {
      const link = node("a", "", source);
      link.href = source;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      message.append(link);
    } else {
      message.append(node("small", "speaker", source));
    }
  }
  $("messages").append(message);
  $("messages").scrollTop = $("messages").scrollHeight;
  return message;
}

function clearOffer() {
  clearTimeout(offerTimer);
  pending = null;
  $("offer").hidden = true;
}

function cancelRequest() {
  sequence += 1;
  request?.abort();
  $("run").disabled = !ready;
  clearOffer();
}

function stopMic() {
  if (!recording) return;
  const active = recording;
  recording = null;
  active.abort();
  $("mic").querySelector("span").textContent = "Use mic";
  if ($("feedback").textContent === "Listening…") $("feedback").textContent = "";
}

function showPage(page) {
  if (page !== "conversation") stopMic();
  for (const button of document.querySelectorAll("[data-page]")) {
    const active = button.dataset.page === page;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
    $(button.dataset.page).hidden = !active;
  }
  $("breadcrumb").lastChild.textContent = page === "memory" ? " Memory" : " Conversation";
}

function setMode(next) {
  if (next !== mode) {
    stopMic();
    cancelRequest();
    status("Standby");
  }
  mode = next;
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  }
  $("reply-wrap").hidden = mode !== "live";
  $("source-wrap").hidden = mode !== "assistant";
  $("question-label").textContent = mode === "live" ? "Other speaker" : "Your request";
  $("question").placeholder = mode === "live"
    ? "e.g. What was the studio budget?"
    : "e.g. Draft a follow-up email to Rahul";
  $("run").textContent = mode === "live" ? "Run turn" : "Ask Wingman";
}

for (const button of document.querySelectorAll("[data-page]")) {
  button.addEventListener("click", () => showPage(button.dataset.page));
}
for (const button of document.querySelectorAll("[data-mode]")) {
  button.addEventListener("click", () => setMode(button.dataset.mode));
}
for (const button of document.querySelectorAll("[data-example]")) {
  button.addEventListener("click", () => {
    cancelRequest();
    stopMic();
    status("Standby");
    showPage("conversation");
    setMode("live");
    const example = button.dataset.example;
    [$("question").value, $("reply").value] = examples[example];
    if (example === "web" && $("web-setting").value === "off") $("web-setting").value = "demo";
    $("question").focus();
  });
}

$("reset").addEventListener("click", () => {
  cancelRequest();
  window.speechSynthesis?.cancel();
  stopMic();
  setContext(null);
  for (const message of $("messages").querySelectorAll(".bubble")) message.remove();
  $("empty").hidden = false;
  $("composer").reset();
  $("feedback").textContent = "";
  showPage("conversation");
  setMode("live");
  timeline(initialActivity);
  status("Standby");
});

$("composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!ready) return;
  stopMic();
  refreshNotes();
  const question = $("question").value.trim();
  const reply = mode === "live" ? $("reply").value.trim() : "";
  if (!question) {
    $("feedback").textContent = "Enter a question or request first.";
    return;
  }
  cancelRequest();
  const turn = sequence;
  const runMode = mode;
  if (runMode === "live") setContext(null);
  request = new AbortController();
  $("feedback").textContent = "";
  $("run").disabled = true;
  addMessage(mode === "live" ? "Other speaker" : "You", question);
  if (reply) addMessage("Your reply", reply);
  $("question").value = "";
  $("reply").value = "";
  const start = { kind: "query", title: "Checking the turn",
    detail: runMode === "live" ? "Looking for a relevant answer." : "Working on your request." };
  timeline([start]);
  status("Working", "active");

  try {
    const response = await fetch("/api/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: runMode, question, reply, context, web: $("web-setting").value,
        ...(local ? { notes } : {}),
      }),
      signal: request.signal,
    });
    if (turn !== sequence) return;
    const data = await response.json();
    if (turn !== sequence) return;
    if (!response.ok) throw new Error(data.error || "The evaluation did not finish.");
    timeline([start, ...data.events]);
    if (data.offer) {
      pending = { ...data.offer, context: data.context };
      $("offer").hidden = false;
      status("Answer ready", "ready");
      offerTimer = setTimeout(() => { clearOffer(); status("Offer expired"); }, 15000);
    } else if (data.draft) {
      const { recipient, subject, body } = data.draft;
      addMessage("Email draft", `To: ${recipient}\nSubject: ${subject}\n\n${body}`);
      status("Draft ready");
    } else if (data.answer) {
      addMessage("Wingman", data.answer.text, data.answer.sources);
      status("Answered");
    } else if (data.message) {
      addMessage("Wingman", data.message);
      status("Standby");
    } else {
      status("Stayed quiet");
    }
  } catch (error) {
    if (turn !== sequence || error.name === "AbortError") return;
    $("question").value = question;
    $("reply").value = reply;
    $("feedback").textContent = error.message || "Evaluation failed. Try again.";
    timeline([start, { kind: "error", title: "Evaluation failed", detail: "You can retry this turn." }]);
    status("Try again");
  } finally {
    if (turn === sequence) $("run").disabled = false;
  }
});

$("hear").addEventListener("click", () => {
  refreshNotes();
  if (!pending) return;
  const { text, nudge, sources, context: accepted } = pending;
  clearOffer();
  setContext(accepted);
  const message = addMessage("Wingman", nudge && nudge !== text ? `${nudge}\n\n${text}` : text, sources);
  if (nudge && $("audio").checked && "speechSynthesis" in window) {
    speechSynthesis.cancel();
    speechSynthesis.speak(new SpeechSynthesisUtterance(nudge));
  } else if (!nudge && $("audio").checked && "speechSynthesis" in window) {
    const read = node("button", "button subtle", "Read aloud");
    read.type = "button";
    read.addEventListener("click", () => {
      speechSynthesis.cancel();
      speechSynthesis.speak(new SpeechSynthesisUtterance(text));
    });
    message.append(read);
  }
  status("Answer opened");
  $("question").focus();
});

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
$("mic").addEventListener("click", () => {
  if (!local) return;
  if (!Recognition) {
    $("feedback").textContent = "Speech input isn’t available in this browser. You can still type your turn.";
    return;
  }
  if (recording) {
    recording.stop();
    return;
  }
  const recognizer = new Recognition();
  recognizer.lang = document.documentElement.lang;
  recognizer.interimResults = true;
  recognizer.onstart = () => {
    if (recording !== recognizer) return;
    $("mic").querySelector("span").textContent = "Stop mic";
    $("feedback").textContent = "Listening…";
  };
  recognizer.onresult = (event) => {
    if (recording !== recognizer) return;
    $("question").value = Array.from(event.results, (result) => result[0].transcript).join(" ").slice(0, 1000);
  };
  recognizer.onerror = () => {
    if (recording !== recognizer) return;
    $("feedback").textContent = "Couldn’t capture speech. Check microphone permissions or type your turn.";
  };
  recognizer.onend = () => {
    if (recording !== recognizer) return;
    recording = null;
    $("mic").querySelector("span").textContent = "Use mic";
    if ($("feedback").textContent === "Listening…") $("feedback").textContent = "";
  };
  try {
    recognizer.start();
    recording = recognizer;
  } catch {
    $("feedback").textContent = "Couldn’t start speech input.";
  }
});

function saveNotes() {
  try {
    const serialized = JSON.stringify(notes);
    localStorage.setItem(notesKey, serialized);
    storedNotes = serialized;
    $("note-feedback").textContent = "";
  } catch {
    $("note-feedback").textContent = "Browser storage is unavailable. Notes will last for this session.";
  }
  setContext(null);
  cancelRequest();
  status("Standby");
  renderNotes();
}

function renderNotes() {
  $("note-count").textContent = `${notes.length} saved`;
  const picker = $("draft-source");
  picker.replaceChildren(new Option("Choose a note or open a recall answer", ""));
  notes.forEach((note, index) => {
    const label = note.source ? `${note.topic} — ${note.source}` : note.topic;
    picker.add(new Option(label, String(index + 1)));
  });
  picker.value = context ?? "";
  const cards = notes.map((note, index) => {
    const card = node("article", "note");
    const top = node("div", "note-top");
    const remove = node("button", "button subtle", "Delete");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete ${note.topic}`);
    remove.addEventListener("click", () => {
      if (refreshNotes()) return;
      notes.splice(index, 1);
      saveNotes();
    });
    top.append(node("strong", "", note.topic));
    if (local) top.append(remove);
    card.append(top, node("p", "", note.summary));
    if (note.source) card.append(node("small", "", note.source));
    if (note.recorded_on) card.append(node("small", "", note.recorded_on));
    return card;
  });
  $("notes").replaceChildren(...(cards.length ? cards : [node("p", "", "No saved notes yet.")]));
}

$("add-note").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!local || !ready) return;
  refreshNotes();
  const topic = $("topic").value.trim();
  const summary = $("fact").value.trim();
  if (!topic || !summary) {
    $("note-feedback").textContent = "Enter both a topic and a fact.";
    return;
  }
  if (notes.length >= 30) {
    $("note-feedback").textContent = "The pilot supports up to 30 saved notes.";
    return;
  }
  const now = new Date();
  const date = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  notes.push({ topic, summary, source: $("source").value.trim(), recorded_on: date });
  saveNotes();
  $("add-note").reset();
  $("topic").focus();
});

function setContext(note) {
  context = Number.isInteger(note) && note > 0 && note <= notes.length ? note : null;
  $("draft-source").value = context ?? "";
}

function refreshNotes() {
  if (!local || !ready) return false;
  try {
    const latest = localStorage.getItem(notesKey);
    if (latest === storedNotes) return false;
    const parsed = latest === null ? sampleNotes : JSON.parse(latest);
    if (!Array.isArray(parsed)) return false;
    storedNotes = latest;
    notes = parsed.slice(0, 30);
    setContext(null);
    cancelRequest();
    status("Notes updated");
    renderNotes();
    return true;
  } catch {
    return false;
  }
}

$("draft-source").addEventListener("change", () => {
  if (!refreshNotes()) setContext(Number($("draft-source").value));
});
window.addEventListener("storage", (event) => {
  if (event.key === notesKey || event.key === null) refreshNotes();
});

let sampleNotes = [];
fetch("/demo-notes.json")
  .then((response) => {
    if (!response.ok) throw new Error("Unable to load the sample notes.");
    return response.json();
  })
  .then((sample) => {
    sampleNotes = sample;
    notes = sample.slice();
    ready = true;
    refreshNotes();
    renderNotes();
    $("run").disabled = false;
  })
  .catch(() => { $("feedback").textContent = "Couldn’t load the sample notes. Reload to try again."; });
