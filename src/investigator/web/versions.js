// Which version of the Worker is in force, which one is watching, and whether it may take over.

import { get, post } from "./api.js";
import { act } from "./app.js";
import { day, draw, el, percent } from "./dom.js";

const MEASURES = [
  ["right", "Right call", percent],
  ["honest_accused", "Genuine customers accused", percent],
  ["honest_asked", "Genuine customers questioned", percent],
  ["fraud_value_missed", "Share of fraud money missed", percent],
  ["human_minutes_per_case", "Reviewer minutes per case (assumed)", (n) => n.toFixed(1)],
];
const KINDS = { start: "Start", challenger: "On trial", promotion: "Took over", rollback: "Went back" };

export async function show(main) {
  main.className = "page versions";
  const [now, history, comparisons] = await Promise.all([
    get("/versions"),
    get("/versions/history"),
    get("/versions/comparisons"),
  ]);
  const comparison = comparisons.find(
    ({ report }) => report.champion.version === now.champion && report.challenger.version === now.challenger,
  );
  let gates = null;
  let problem = null;
  if (comparison) {
    try {
      gates = await get(`/versions/comparisons/${comparison.id}/gates`);
    } catch (error) {
      problem = error.message;
    }
  }
  draw(main, "head", [now.champion, now.challenger], () => pair(now, history));
  draw(main, "live", now.live, () => live(now));
  draw(main, "gates", [now.champion, now.challenger, comparison?.id, gates, problem], () =>
    earnIt(now, comparison, gates, problem),
  );
  draw(main, "history", history, () => past(history));
}

function pair(now, history) {
  const about = (name) => now.versions.find((v) => v.name === name)?.description;
  const promoted = history.find((r) => r.kind !== "challenger")?.kind === "promotion";
  const others = now.versions.filter((v) => v.name !== now.champion && v.name !== now.challenger);
  const pick = el("select", { id: "pick" }, others.map((v) => el("option", { value: v.name }, `${v.name}: ${v.description}`)));
  const watch = () => ask("Why do you want to try it?", (reason) => post("/versions/challenger", { version: pick.value, reason }));
  return [
    el("h1", {}, "Versions of the Worker"),
    el("p", { class: "lead" }, "The Worker improves by being replaced. A new version first judges the same cases in secret, without any effect. It takes over only if it passes every test below and a person agrees."),
    el(
      "div",
      { class: "pair" },
      el(
        "section",
        { class: "champion" },
        el("h2", {}, "Working now"),
        el("p", { class: "name" }, now.champion),
        el("p", {}, about(now.champion)),
        promoted &&
          el("button", { type: "button", class: "quiet", onclick: () => ask("Why go back?", (reason) => post("/versions/rollback", { reason })) }, "Go back to the previous version"),
      ),
      el(
        "section",
        { class: "challenger" },
        el("h2", {}, "On trial, without effect"),
        now.challenger
          ? [el("p", { class: "name" }, now.challenger), el("p", {}, about(now.challenger))]
          : el("p", { class: "empty" }, "No version is on trial."),
        el(
          "div",
          { class: "pick" },
          el("label", { for: "pick" }, now.challenger ? "Try another one" : "Try a new version"),
          pick,
          el("button", { type: "button", class: "quiet", onclick: watch }, "Start"),
        ),
      ),
    ),
  ];
}

function live(now) {
  if (!now.live) return null;
  const l = now.live;
  if (!l.judged_by_both) return el("p", {}, `${now.challenger} has not judged a live case yet.`);
  const lines = [
    `Both judged ${l.judged_by_both} live cases and agreed on ${l.same_recommendation}.`,
    `People closed ${l.closed_by_humans} of them. They contradicted ${now.champion} ${times(l.champion_contradicted)} and ${now.challenger} ${times(l.challenger_contradicted)}.`,
    l.challenger_failed && `${now.challenger} failed ${times(l.challenger_failed)}.`,
    l.challenger_unavailable && `Its model did not answer ${times(l.challenger_unavailable)}.`,
  ];
  return el("section", {}, el("h2", {}, "On live cases"), lines.filter(Boolean).map((t) => el("p", {}, t)));
}

const times = (n) => (n === 1 ? "once" : `${n} times`);

function earnIt(now, comparison, gates, problem) {
  if (!now.challenger) return null;
  if (!comparison)
    return el(
      "section",
      {},
      el("h2", {}, "Not measured yet"),
      el("p", {}, `Nobody has submitted a comparison of ${now.champion} and ${now.challenger}, so it cannot be promoted. To make one:`),
      el("code", {}, `uv run python -m evaluation.compare ${now.champion} ${now.challenger}`),
    );
  const { report } = comparison;
  const failed = gates?.filter((g) => !g.passed).length;
  const promote = () => ask("Why should it take over?", (reason) => post("/versions/promote", { comparison_id: comparison.id, reason }));
  return [
    el(
      "section",
      {},
      el("h2", {}, `Measured on ${report.cases} made-up cases`),
      el(
        "table",
        {},
        el("thead", {}, el("tr", {}, el("td", {}), el("th", { scope: "col" }, now.champion), el("th", { scope: "col" }, now.challenger))),
        el(
          "tbody",
          {},
          MEASURES.map(([key, title, write]) =>
            el("tr", {}, el("th", { scope: "row" }, title), el("td", {}, write(report.champion[key])), el("td", {}, write(report.challenger[key]))),
          ),
        ),
      ),
      el("p", { class: "by" }, `Case set “${report.case_set}”, submitted by ${comparison.submitted_by} on ${day(comparison.submitted_at)}`),
    ),
    el(
      "section",
      {},
      el("h2", {}, "What it must pass before it takes over"),
      problem
        ? el("p", {}, problem)
        : [
            el(
              "ul",
              { class: "gates" },
              gates.map((g) =>
                el("li", { "data-passed": String(g.passed) }, el("span", { class: "result" }, g.passed ? "Pass" : "Fail"), el("b", {}, g.name), el("span", {}, g.detail)),
              ),
            ),
            el("button", { type: "button", class: "primary", disabled: failed > 0, onclick: promote }, `Let ${now.challenger} take over`),
            failed > 0 && el("p", { class: "by" }, `${failed} of ${gates.length} tests fail. Nobody can override them.`),
          ],
    ),
  ];
}

function past(history) {
  return el(
    "section",
    {},
    el("h2", {}, "History"),
    el(
      "ol",
      { class: "feed" },
      history.map((r) =>
        el(
          "li",
          { "data-actor": "human" },
          el("time", { datetime: r.changed_at }, day(r.changed_at)),
          el("span", { class: "who" }, KINDS[r.kind] ?? r.kind),
          el("div", {}, el("b", {}, `${r.champion} working${r.challenger ? `, ${r.challenger} on trial` : ""}`), el("p", {}, r.reason)),
          el("span", { class: "id" }, r.changed_by),
        ),
      ),
    ),
  );
}

// A small dialog for the reason that every change needs.
function ask(question, action) {
  const reason = el("textarea", { id: "reason", rows: "3", required: true, maxlength: "500" });
  const close = () => dialog.remove();
  const send = async (event) => {
    event.preventDefault();
    if (!reason.value.trim()) return;
    close();
    await act(() => action(reason.value.trim()));
  };
  const dialog = el(
    "dialog",
    { onclose: close },
    el(
      "form",
      { onsubmit: send },
      el("label", { for: "reason" }, question),
      reason,
      el(
        "div",
        { class: "buttons" },
        el("button", { type: "submit", class: "primary" }, "Save"),
        el("button", { type: "button", class: "quiet", onclick: close }, "Cancel"),
      ),
    ),
  );
  document.body.append(dialog);
  dialog.showModal();
}
