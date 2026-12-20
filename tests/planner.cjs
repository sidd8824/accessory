const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const script = fs.readFileSync(require.resolve("../web/planner.js"), "utf8");
const minute = 60000;
function setup() {
  let now = new Date(2026, 0, 1, 9).getTime();
  const prefs = { discover: true, lead: 15 };
  const data = {
    reminders: ["Report", "Report review"].map((title, i) => ({
      id: "id" + i,
      title,
      due: now + 360 * minute,
      lead: 15,
    })),
  };
  const notes = [
    {
      id: "a",
      title: "Team",
      created: now,
      items: [{ kind: "Schedule", text: "Review slides", detail: "tomorrow at 4 pm" }],
    },
  ];
  const nodes = {},
    messages = [];
  let tick, click, form;
  const document = {
    getElementById: (id) => (nodes[id] ??= {}),
    addEventListener: (event, fn) => (click = fn),
    querySelector: () => null,
  };
  const WM = {
    prefs: () => prefs,
    update: (change) => Object.assign(prefs, change),
    get: (key, fallback) => structuredClone(data[key] ?? fallback),
    set: (key, value) => {
      data[key] = structuredClone(value);
      return true;
    },
    form: (title, fields, submit, save) => (form = { fields, save }),
    notes: () => notes,
    toast: (msg) => messages.push(msg),
    icon: () => "",
    esc: String,
    close: () => {},
  };
  const window = {};
  vm.runInNewContext(script, {
    window,
    WM,
    document,
    crypto,
    location: { hash: "#reminders" },
    setInterval: (fn) => (tick = fn),
    Date: class extends Date {
      static now() {
        return now;
      }
    },
  });
  return {
    prefs,
    data,
    notes,
    messages,
    tick,
    handle: window.WingRules.handle,
    advance: (n) => (now += n * minute),
    render: () => {
      window.Planner.show();
      return nodes.reminders.innerHTML;
    },
    click: (plan, id = "0") => {
      click({ target: { closest: () => ({ dataset: { plan, id } }) } });
      return form;
    },
  };
}

test("exact task lead, ambiguity, past times and assistant fallback", () => {
  const { handle, data, prefs } = setup();
  assert.equal(handle("Remind me 3 hours before this deadline"), null);
  assert.equal(handle("Do not remind me about this deadline until only 3 hours remain"), null);
  assert.equal(handle("Play my focus mix on Spotify"), null);
  assert.equal(handle("Remind me to submit the report in 6 hours"), null);
  assert.equal(handle("Remind me only two hours before the Report deadline").state, "done");
  assert.equal(data.reminders.find((r) => r.title === "Report").lead, 120);
  assert.equal(data.reminders.find((r) => r.title === "Report review").lead, 15);
  assert.equal(prefs.lead, 15);
  assert.equal(handle("Remind me 8 hours before Report").state, "clarify");
  data.reminders.push({ ...data.reminders.at(-1), id: "other" });
  assert.equal(handle("Remind me 1 hour before Report").state, "clarify");
});
test("global focus expires and task pauses are independent", () => {
  const { handle, data, advance, messages, tick } = setup();
  for (const r of data.reminders) r.lead = 355;
  assert.equal(handle("Pause reminders for Report for 30 minutes").state, "done");
  assert.match(handle("Do not remind me about anything for two hours").text, /120 minutes/);
  assert.equal(handle("Focus until 8 am").state, "clarify");
  advance(10);
  tick();
  assert.equal(messages.length, 0);
  handle("unmute reminders");
  tick();
  assert.deepEqual(messages, ["Reminder · Report review"]);
  handle("focus until 09:40");
  advance(21);
  tick();
  assert.equal(messages.length, 1);
  advance(9);
  tick();
  tick();
  assert.deepEqual(messages, ["Reminder · Report review", "Reminder · Report"]);
});
test("temporary default only affects new forms within its duration", () => {
  const { handle, click, advance, data, prefs } = setup();
  assert.equal(handle("Remind me one hour before all deadlines for the next two days").state, "done");
  assert.match(click("create").fields, /value="60" selected/);
  assert.equal(prefs.lead, 15);
  assert.equal(data.reminders[0].lead, 15);
  advance(2880);
  assert.match(click("create").fields, /value="15" selected/);
});
test("repeated explicit choices require review and honor dismissal", () => {
  const { handle, click, render, prefs } = setup();
  for (const title of ["Report", "Report review"]) handle("Remind me 45 minutes before " + title);
  assert.match(render(), /45 minutes before/);
  assert.equal(prefs.lead, 15);
  click("dismiss-lead", "45");
  assert.doesNotMatch(render(), /45 minutes before/);
  click("adopt", "45");
  assert.equal(prefs.lead, 15);
  for (const title of ["Report", "Report review"]) handle("Remind me 30 minutes before " + title);
  click("adopt", "30");
  assert.equal(prefs.lead, 30);
});
test("note offers revalidate at approval, deduplicate and keep provenance", () => {
  const { click, render, data, notes } = setup();
  assert.match(render(), /Review slides/);
  const form = click("review-note");
  assert.match(form.fields, /2026-01-02T16:00/);
  const values = { title: "Review slides", due: "2026-01-02T16:00", lead: "15", priority: "Normal" };
  notes[0].items[0].detail = "tomorrow at 6 pm";
  form.save(values);
  assert.equal(data.reminders.length, 2);
  render();
  click("review-note").save({ ...values, due: "2026-01-02T18:00" });
  assert.equal(data.reminders.at(-1).noteId, "a");
  assert.doesNotMatch(render(), /Review slides/);
});
test("private mode, focus and discovery settings suppress offers and stale approvals", () => {
  const { click, render, prefs, handle, data, notes } = setup();
  render();
  const form = click("review-note");
  prefs.private = true;
  const before = JSON.stringify({ data, prefs });
  for (const q of [
    "focus for 2 hours",
    "remind me one hour before Report",
    "remind me 3 hours before all deadlines",
  ])
    assert.equal(handle(q).state, "clarify");
  form.save({ title: "Slides", due: "2026-01-02T16:00", lead: "15" });
  assert.equal(JSON.stringify({ data, prefs }), before);
  assert.doesNotMatch(render(), /Review slides/);
  prefs.private = false;
  prefs.discover = false;
  assert.doesNotMatch(render(), /Review slides/);
  prefs.discover = true;
  handle("focus for an hour");
  assert.doesNotMatch(render(), /Review slides/);
  handle("end focus");
  render();
  click("dismiss-note");
  assert.doesNotMatch(render(), /Review slides/);
  notes[0].items[0].text = "New item";
  assert.match(render(), /New item/);
});

test("named negative rule changes only its target and invalid focus never broadens scope", () => {
  const { handle, data, prefs } = setup();
  assert.equal(handle("Don't remind me about Report until only 2 hours remain").state, "done");
  assert.equal(data.reminders.find((r) => r.title === "Report").lead, 120);
  assert.equal(handle("Mute reminders for this report for 30 minutes").state, "clarify");
  assert.equal(handle("Focus for 0 hours").state, "clarify");
  assert.equal(prefs.focusUntil, undefined);
});

test("undated items need a date, expired and sample schedules stay hidden", () => {
  const { notes, advance, render, click } = setup();
  advance(2 * 1440);
  assert.doesNotMatch(render(), /Review slides/);
  notes[0].items[0].detail = "";
  notes[0].engine = "Sample";
  assert.doesNotMatch(render(), /Review slides/);
  notes[0].engine = "Manual";
  assert.match(render(), /Review slides/);
  assert.match(click("review-note").fields, /name="due"[^>]+value=""/);
});
test("a reviewed task keeps its requested lead and stale forms cannot arm it", () => {
  const { notes, render, click, data } = setup();
  const item = notes[0].items[0];
  Object.assign(item, {kind:"Action items", detail:"Speaker 1 · Friday at 4:00 PM", leadMinutes:180});
  notes[0].draft = true;
  assert.doesNotMatch(render(), /Review slides/);
  notes[0].draft = false;
  assert.match(render(), /Review slides/);
  const form = click("review-note");
  assert.match(form.fields, /2026-01-02T16:00/);
  assert.match(form.fields, /value="180" selected/);
  item.detail += " or Monday at 2 pm";
  form.save({title:item.text, due:"2026-01-02T16:00", lead:"180", priority:"Normal"});
  assert.equal(data.reminders.length, 2);
  render();
  assert.match(click("review-note").fields, /datetime-local" required value=""/);
});
