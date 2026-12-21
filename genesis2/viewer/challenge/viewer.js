"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse(atob($("payload").content.textContent));
const tools = data.tools;
const nameOf = text => text[0].toUpperCase() + text.slice(1).replaceAll("_", " ");
const label = i => "Tool " + (i + 1);
const vector = numbers => "[" + numbers.join(", ") + "]";
const grade = result => !result.ok ? ["fault", "!", "Fault"] :
    result.correct ? ["pass", "✓", "Correct"] : ["wrong", "×", "Wrong"];
const fmt = n => n.toLocaleString("en-US");
function add(parent, tag, value, cls) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = value;
    if (cls) node.className = cls;
    parent.append(node);
    return node;
}
function pair(parent, key, value) {
    add(parent, "dt", key);
    add(parent, "dd", value);
}
const units = (n, noun) => fmt(n) + " " + noun + (n === 1 ? "" : "s");
function heading(parent, i) {
    const t = tools[i];
    const row = add(parent, "div", undefined, "key");
    add(row, "h3", label(i));
    add(row, "span", (t.at === null ? "Final" : "After " + t.at) + " · cell " + t.entry, "small");
}
let mode = "chained";
let selected = 0;
const buttons = [];
const requests = [];
$("source").textContent = "World " + data.world + "  /  " + data.client + "  /  " + data.model;
$("title").textContent = nameOf(data.suite);
$("footer").textContent = data.executions + " disposable executions across both modes. No model calls. " +
    "An exact answer must match the entire expected output. A fault discards the step’s edits. " +
    "Writes count distinct cells touched per execution, including rolled-back writes.";
const details = $("hashes");
pair(details, "Journal digest", data.digest);
pair(details, "Ancestry", data.ancestry);
pair(details, "Suite digest", data.suite_digest);
pair(details, "Client image", data.image);
pair(details, "Model digest", data.model_digest);
tools.forEach((t, i) => {
    const origin = t.origin;
    pair(details, label(i) + " · snapshot", t.snapshot);
    pair(details, "Entry digest", origin.sha256 ?? "No readable entry");
    if (origin.sha256) {
        pair(details, "Source at checkpoint", origin.bytes + " bytes · writer of first byte " +
             origin.first_writer + " · distinct writers " + origin.author_count);
    }
});
$("about").onclick = () => $("proof").showModal();
function summaries() {
    $("totals").replaceChildren();
    $("pairs").replaceChildren();
    tools.forEach((t, i) => {
        const a = add($("totals"), "article", undefined, "panel");
        heading(a, i);
        const s = t[mode];
        const score = add(a, "p", undefined, "score");
        add(score, "strong", s.correct + "/" + s.steps);
        score.append(" correct");
        add(a, "p", s.wrong + " wrong · " + units(s.faulted, "fault") + " · " +
            s.complete + "/" + data.scenarios + " scenarios complete");
        add(a, "p", fmt(s.fuel) + " fuel · " + units(s.writes, "write"), "small");
        const p = t.paired;
        add(a, "p", p.chained_only + " only when chained · " + p.reset_only + " only after reset", "small delta");
        if (t.vs_first) {
            const v = t.vs_first;
            const line = add($("pairs"), "p");
            add(line, "b", "Chained comparison");
            line.append("   ·   " + v.first_only + " only by Tool 1   ·   " +
                v.this_only + " only by " + label(i) + "   ·   " +
                v.both + " by both   ·   " + v.neither + " by neither");
        }
    });
}
function choose(n, focus = false) {
    selected = n;
    const {name, step, records, row} = requests[n];
    buttons.forEach((button, i) => {
        button.setAttribute("aria-pressed", String(i === n));
        button.tabIndex = i === n ? 0 : -1;
    });
    if (focus) buttons[n].focus();
    // Keep the highlight visible inside long grids without moving the page
    // away from the detail pane when the operator uses its arrows.
    const bounds = buttons[n].getBoundingClientRect();
    const strip = buttons[n].parentElement;
    const frame = strip.getBoundingClientRect();
    const grid = $("grid").getBoundingClientRect();
    if (bounds.left < frame.left + 2) strip.scrollLeft += bounds.left - frame.left - 2;
    if (bounds.right > frame.right - 2) strip.scrollLeft += bounds.right - frame.right + 2;
    if (bounds.top < grid.top + 2) $("grid").scrollTop += bounds.top - grid.top - 2;
    if (bounds.bottom > grid.bottom - 2) $("grid").scrollTop += bounds.bottom - grid.bottom + 2;
    $("prev").disabled = n === 0;
    $("next").disabled = n === buttons.length - 1;
    $("request").textContent = name + " · Step " + (step + 1);
    $("count").textContent = (n + 1) + " / " + buttons.length;
    $("vectors").replaceChildren();
    [["Input", row.input], ["Expected", row.expected]].forEach(([key, values]) => {
        pair(add($("vectors"), "dl"), key, vector(values));
    });
    $("results").replaceChildren();
    records.forEach((record, i) => {
        const result = record[mode];
        const [cls, symbol, status] = grade(result);
        const a = add($("results"), "article");
        const header = add(a, "div", undefined, "apart");
        heading(header, i);
        add(header, "span", symbol + " " + status, cls);
        const answer = add(a, "dl");
        pair(answer, result.ok ? "Actual" : "Execution fault", result.ok ? vector(result.actual) : result.error);
        if (result.sha256 !== tools[i].origin.sha256) add(a, "b", "Source changed", "notice");
        add(a, "p", fmt(result.fuel) + " fuel · " + units(result.writes, "write") + " · " + units(result.changed, "cell") + " changed", "small");
        add(a, "p", units(result.vm_attempted, "call") + " attempted · " + result.vm_returned + " returned · " +
            result.vm_faulted + " faulted · " + result.vm_unresolved + " unresolved", "small");
        const info = add(a, "details");
        add(info, "summary", "Loaded entry digest");
        add(info, "code", result.sha256 ?? "No readable entry");
    });
}
function matrix() {
    data.tools[0].scenarios.forEach((scenario, group) => {
        const name = nameOf(scenario.name);
        const block = add($("grid"), "div", undefined, "block");
        const labels = add(block, "div", undefined, "labels");
        add(labels, "h3", name).title = name;
        tools.forEach((_, i) => add(labels, "span", label(i)));
        const list = add(block, "div", undefined, "steps");
        scenario.steps.forEach((row, step) => {
            const records = tools.map(t => t.scenarios[group].steps[step]);
            const n = requests.length;
            requests.push({name, step, records, row});
            const button = add(list, "button");
            button.onclick = () => choose(n);
            button.onkeydown = event => {
                const next = {Home:0, End:buttons.length-1, ArrowLeft:n-1, ArrowRight:n+1}[event.key];
                if (typeof next !== "number") return;
                event.preventDefault();
                choose(Math.min(Math.max(next, 0), buttons.length-1), true);
            };
            buttons.push(button);
        });
    });
}
function activate(key) {
    mode = key;
    for (const id of ["chained", "reset"]) $(id).setAttribute("aria-pressed", String(id === key));
    $("mode").textContent = mode === "chained"
        ? "Each scenario starts fresh. Completed steps keep their edits, even after a wrong answer."
        : "Each request starts from the selected checkpoint. Earlier test steps have no effect.";
    summaries();
    buttons.forEach((button, n) => {
        const {name, step, records} = requests[n];
        button.replaceChildren();
        add(button, "span", String(step+1), "number");
        const title = [name, "Step " + (step+1)];
        records.forEach((record, i) => {
            const [cls, symbol, status] = grade(record[key]);
            add(button, "span", symbol, cls);
            title.push(label(i) + " " + status);
        });
        button.setAttribute("aria-label", title.join(", "));
        button.title = title.join(" · ");
    });
    choose(selected);
}
$("chained").onclick = () => activate("chained");
$("reset").onclick = () => activate("reset");
$("prev").onclick = () => choose(selected - 1);
$("next").onclick = () => choose(selected + 1);
matrix();
activate(mode);
