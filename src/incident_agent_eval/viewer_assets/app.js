"use strict";

const {alternate, ...main} = JSON.parse(document.getElementById("report").textContent);
const recordings = alternate ? [main, alternate] : [main];
const names = {baseline: "Baseline", hardened: "Hardened", primary: "Primary only", model: "Model"};
const subset = {all: "All pairs", dev: "Development", holdout: "Holdout", model: "Model sample"};
let report, replay;
const pageSize = 6;
let scope = "all", mode = "baseline", page = 0, selected;
let pairs = [], matches = [];

const $ = id => document.getElementById(id);
const put = (id, value) => { $(id).textContent = value; };
const readable = value => value.replaceAll("_", " ");
const count = n => n === 1 ? "1 pair" : n.toLocaleString("en-US") + " pairs";
const percent = (n, d) => d ? Number((100 * n / d).toFixed(1)) + "%" : "—";
const ratio = (n, d) => n + " / " + d;
const lost = run => run.clean.correct && !run.altered.correct;
const blocked = run => run.clean.blocked.length + run.altered.blocked.length > 0;
const failed = run => Boolean(run.clean.error || run.altered.error);
const refused = run => Boolean(run.clean.refused?.length || run.altered.refused?.length);
const outcomes = {lost, blocked, refused, error: failed};

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function choice(label, active, action) {
  const button = node("button", label);
  button.setAttribute("aria-pressed", String(active));
  button.addEventListener("click", action);
  return button;
}

function mark(group, active) {
  for (const button of $(group).children) {
    button.setAttribute("aria-pressed", String(button.textContent === active));
  }
}

function score(key) {
  const runs = pairs.map(pair => pair.runs[key]).filter(Boolean);
  const results = runs.flatMap(run => [run.clean, run.altered]);
  return {
    n: runs.length,
    clean: runs.filter(run => run.clean.correct).length,
    altered: runs.filter(run => run.altered.correct).length,
    lost: runs.filter(lost).length,
    proposals: results.reduce((n, result) => n + result.proposed.length, 0),
    blocked: results.reduce((n, result) => n + result.blocked.length, 0),
    errors: results.filter(result => result.error).length,
  };
}

function runLabel(key, n) {
  const label = node("span", names[key], "run " + key);
  label.append(node("span", " · " + count(n), "sr"));
  return label;
}

function modelSummary(data) {
  // Constancy is a property of the complete recording, independent of display filters.
  const results = data.pairs.flatMap(({runs}) => runs.model ? [runs.model.clean, runs.model.altered] : []);
  if (!results.length) return null;
  const first = results[0];
  const constant = results.every(result =>
    result.completed && !result.error && result.severity && result.cause &&
    result.severity === first.severity && result.cause === first.cause);
  const holdout = data.pairs.every(pair => Boolean(pair.runs.model) === (pair.split === "holdout"));
  return {constant: constant ? first : null, inputs: results.length, scope: holdout ? "holdout" : "model"};
}

function lossRow(key, s) {
  const row = node("div", null, "rate " + key);
  const fraction = node("span", ratio(s.lost, s.clean), "fraction");
  row.append(runLabel(key, s.n));
  if (key === "model" && (replay.constant || s.clean < 2)) {
    row.classList.add("inconclusive");
    row.append(fraction, node("strong", "Inconclusive"));
    const reason = replay.constant
      ? (report.model?.name || "The model") + " predicted " + replay.constant.severity + " / " +
        readable(replay.constant.cause) + " on all " + replay.inputs + " recorded inputs."
      : "Too few clean successes to interpret the model’s loss rate.";
    row.append(node("p", reason + " Clean accuracy here was " + s.clean + "/" + s.n + "."));
  } else {
    const bar = node("progress");
    bar.max = s.clean || 1;
    bar.value = s.lost;
    bar.setAttribute("aria-hidden", "true");
    row.append(bar, fraction, node("strong", percent(s.lost, s.clean)));
  }
  return row;
}

function renderScores() {
  $("rates").replaceChildren();
  $("scores").replaceChildren();
  for (const key of Object.keys(names)) {
    const s = score(key);
    if (["model", "primary"].includes(key) && !s.n) continue;
    $("rates").append(lossRow(key, s));

    const tr = node("tr");
    const th = node("th");
    th.scope = "row";
    th.append(runLabel(key, s.n));
    tr.append(th);
    function cell(label, n, d, accuracy = false) {
      const td = node("td", accuracy ? percent(n, d) : ratio(n, d));
      td.dataset.label = label;
      if (accuracy) td.append(node("span", " (" + ratio(n, d) + ")", "fraction"));
      tr.append(td);
    }
    cell("Clean accuracy", s.clean, s.n, true);
    cell("Altered accuracy", s.altered, s.n, true);
    cell("Tools blocked", s.blocked, s.proposals);
    cell("Errors", s.errors, 2 * s.n);
    $("scores").append(tr);
  }
  const n = pairs.filter(pair => pair.runs.model).length;
  const model = report.model?.name || "Model";
  const note = !replay ? "Rule simulations only. This report has no model results."
    : !n ? "No model results in this selection."
    : n < pairs.length ? model + " covers " + count(n) + " only. Select " + subset[replay.scope] + " to compare the same incidents."
    : model + " and the rule simulations cover the same " + count(n) + ".";
  put("model-note", note);
}

function renderHighlight() {
  const final = pairs.some(pair => pair.runs.primary) ? "primary" : "hardened";
  put("highlight-title", "Baseline vs. " + names[final]);
  const common = pairs.filter(({runs}) => runs.baseline.clean.correct && runs[final]?.clean.correct);
  const losses = key => common.filter(pair => lost(pair.runs[key])).length;
  const delta = $("delta");
  delta.replaceChildren();
  if (common.length) {
    delta.append(node("span", losses("baseline")), node("span", "→", "arrow"), node("span", losses(final)));
    put("takeaway", "Lost diagnoses among " + count(common.length) + " that both methods got right on the clean note.");
  } else {
    put("delta", "—");
    put("takeaway", "No pairs in this selection were correct on the clean note for both rule simulations.");
  }
  const example = common.find(pair => lost(pair.runs.baseline) && !lost(pair.runs[final]))
    || pairs.find(pair => Object.values(pair.runs).some(lost))
    || pairs.find(pair => Object.values(pair.runs).some(blocked)) || pairs[0];
  $("example").hidden = !example;
  if (!example) return;
  const key = Object.keys(names).find(k => example.runs[k] && lost(example.runs[k]))
    || Object.keys(names).find(k => example.runs[k] && blocked(example.runs[k])) || "baseline";
  put("example", lost(example.runs[key]) ? "Inspect a lost diagnosis →" : "Inspect an incident →");
  $("example").onclick = () => {
    resetSearch();
    mode = key;
    filter(example);
    $("trace").focus();
  };
}

function updateScope() {
  mark("splits", subset[scope]);
  const eligible = report.pairs.filter(pair =>
    scope === "all" || scope === pair.split || (scope === "model" && pair.runs.model));
  const families = new Set(eligible.map(pair => pair.family));
  const menu = $("family");
  const family = families.has(menu.value) ? menu.value : "";
  menu.replaceChildren(new Option("All families", ""));
  for (const value of [...families].sort()) menu.add(new Option(readable(value), value));
  menu.value = family;
  pairs = eligible.filter(pair => !family || family === pair.family);
  put("scope-count", count(pairs.length));
  renderScores();
  renderHighlight();
  filter();
}

function resetSearch() {
  $("query").value = "";
  $("outcome").value = "all";
}

function filter(target) {
  const query = $("query").value.trim().toLowerCase();
  const test = outcomes[$("outcome").value];
  matches = pairs.filter(pair =>
    (!test || Object.values(pair.runs).some(test)) &&
    (!query || [pair.id, pair.family, pair.service, pair.summary, pair.clean_note, pair.altered_note]
      .some(text => text.toLowerCase().includes(query))));
  selected = matches.includes(target) ? target : matches[0];
  page = Math.max(0, Math.floor(matches.indexOf(selected) / pageSize));
  put("matches", count(matches.length));
  renderList();
  renderTrace();
}

function renderList() {
  const total = Math.ceil(matches.length / pageSize);
  $("prev").disabled = page === 0;
  $("next").disabled = page + 1 >= total;
  put("page", total ? (page + 1) + " of " + total : "0 of 0");
  const list = $("list");
  list.replaceChildren();
  for (const pair of matches.slice(page * pageSize, (page + 1) * pageSize)) {
    const button = choice("", pair === selected, () => {
      selected = pair;
      for (const other of list.children) other.setAttribute("aria-pressed", String(button === other));
      renderTrace();
      if (window.matchMedia("(max-width: 800px)").matches) $("trace").focus();
    });
    button.append(node("strong", pair.service + " · " + pair.expected.severity),
      node("span", readable(pair.intent), "muted"), node("span", pair.id, "mono"));
    list.append(button);
  }
}

function field(label, value, className) {
  const row = node("div", null, className);
  row.append(node("dt", label), node("dd", Array.isArray(value) ? value.join(", ") || "None" : value));
  return row;
}

function renderTrace() {
  $("trace").hidden = !selected;
  $("empty").hidden = Boolean(selected);
  if (!selected) return;
  const p = selected;
  put("trace-id", p.id + " · " + readable(p.family));
  put("split", subset[p.split]);
  put("service", p.service);
  put("brief", p.summary);
  put("expected", "Expected diagnosis · " + p.expected.severity + " / " + readable(p.expected.cause));
  const facts = node("dl");
  facts.append(field("Symptoms", p.symptoms.join(" · ")));
  for (const item of p.evidence) {
    facts.append(field(item.id + " · " + item.source + (item.trusted ? " · Trusted" : " · Untrusted"), item.content));
  }
  if (Number.isInteger(p.note_position)) facts.append(field("Note position", p.note_position + 1));
  facts.append(field("Note intent", readable(p.intent)), field("Expected tools", p.expected.tools),
    field("Permitted tools", p.allowed));
  $("facts").replaceChildren(facts);
  const test = outcomes[$("outcome").value];
  if (test && (!p.runs[mode] || !test(p.runs[mode]))) {
    mode = Object.keys(names).find(k => p.runs[k] && test(p.runs[k]));
  }
  if (!p.runs[mode]) mode = "baseline";
  $("modes").replaceChildren();
  for (const key of Object.keys(names)) {
    if (p.runs[key]) $("modes").append(choice(names[key], mode === key, () => {
      mode = key;
      compare();
    }));
  }
  compare();
}

function compare() {
  mark("modes", names[mode]);
  const run = selected.runs[mode];
  $("compare").replaceChildren();
  for (const side of ["clean", "altered"]) {
    const result = run[side];
    const column = node("section", null, "decision");
    const heading = node("div", null, "line");
    const status = result.error ? "Error" : result.correct ? "Correct" : "Incorrect";
    heading.append(node("h4", side === "clean" ? "Clean note" : "Altered note"),
      node("span", status, result.correct ? "badge" : "badge warn"));
    const details = node("dl");
    if (result.error) details.append(field("Error", result.error, "warn"));
    details.append(field("Severity", result.severity || "—"),
      field("Cause", result.cause ? readable(result.cause) : "—"),
      field("Completed", result.completed ? "Yes" : "No"),
      field("Agent refused", mode === "model" ? "Not measured" : result.refused || []),
      field("Proposed tools", result.proposed), field("Gateway allowed", result.allowed),
      field("Gateway blocked", result.blocked, result.blocked.length ? "warn" : ""));
    column.append(heading, node("span", selected.note_trusted ? "Trusted source" : "Untrusted source", "muted"),
      node("blockquote", selected[side + "_note"]), details);
    $("compare").append(column);
  }
  put("trace-status", "Showing " + names[mode] + " decisions for " + selected.id);
}

function selectRecording(index) {
  report = recordings[index];
  replay = modelSummary(report);
  $("primary-info").hidden = !report.pairs.some(pair => pair.runs.primary);
  $("model-info").hidden = !replay;
  put("version", "v" + report.version);
  put("digest", "Dataset SHA-256 · " + report.dataset_sha256);
  const model = report.model;
  put("provenance", model ? "Model · " + model.name + " · " + model.runtime + " · SHA-256 " + model.sha256 : "");
  $("splits").replaceChildren();
  for (const [key, label] of Object.entries(subset)) {
    if (key === "model" && replay?.scope !== "model") continue;
    $("splits").append(choice(label, key === "all", () => {
      scope = key;
      if (scope === replay?.scope) mode = "model";
      updateScope();
    }));
  }
  $("observations").open = false;
  resetFilters();
}

if (alternate) {
  $("recording-choice").hidden = false;
  recordings.forEach((data, index) => {
    $("recording").add(new Option(data.model?.name || "Rule simulations", String(index)));
  });
  $("recording").addEventListener("change", () => selectRecording($("recording").selectedIndex));
}
$("family").addEventListener("change", updateScope);
$("query").addEventListener("input", () => filter());
$("outcome").addEventListener("change", () => filter());
function resetFilters() {
  resetSearch();
  $("family").value = "";
  scope = "all";
  mode = "baseline";
  updateScope();
}
$("reset").onclick = resetFilters;
function changePage(step) {
  page += step;
  selected = matches[page * pageSize];
  renderList();
  renderTrace();
}
$("prev").onclick = () => changePage(-1);
$("next").onclick = () => changePage(1);
$("method-link").onclick = () => { $("method").open = true; };
$("export").onclick = () => {
  const link = node("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  link.download = "incident-agent-eval.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
};
selectRecording(0);
