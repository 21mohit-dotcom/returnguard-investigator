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
  draw(main, "learning", now.learning, () => learned(now.learning));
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

// What a lesson changes, and the verdict of the people it was learned from.
const CHANGES = {
  "fraud>ask_customer": ["Ask the customer instead of accusing them", "genuine"],
  "ask_customer>legit": ["Call it genuine instead of asking the customer", "genuine"],
  "legit>ask_customer": ["Ask the customer instead of calling it genuine", "fraud"],
};

function learned(learning) {
  const found = learning.suggestion;
  return el(
    "section",
    { class: "learned" },
    el("h2", {}, "What it learned from your decisions"),
    found
      ? [
          el("p", {}, `The Worker compared its own judgement with how people closed cases, and suggests a better version of itself: ${found.version}.`),
          el("ol", {}, found.lessons.map(lesson)),
          found.on_trial
            ? el("p", { class: "by" }, "It is on trial now.")
            : el("button", { type: "button", class: "primary", onclick: () => ask("Why do you want to try it?", (reason) => post("/versions/challenger", { version: found.version, reason })) }, `Put ${found.version} on trial`),
          el("p", { class: "by" }, "A trial has no effect on any case. The Worker cannot start one, and it can never learn to accuse somebody."),
        ]
      : el("p", {}, nothingYet(learning)),
  );
}

function lesson(l) {
  const [change, outcome] = CHANGES[`${l.instead_of}>${l.say}`];
  return el(
    "li",
    {},
    el("b", {}, change),
    el("p", {}, `When ${l.when.join(", and ")}.`),
    el(
      "p",
      { class: "by" },
      `People closed all ${l.older + l.newer} such cases as ${outcome}. For example `,
      l.examples.slice(0, 3).flatMap((id, i) => [i ? ", " : "", el("a", { href: `#/case/${id}` }, `case ${id}`)]),
      ".",
    ),
  );
}

function nothingYet({ closed, needed, last_look: last }) {
  if (closed < needed) return `It looks for something to learn once people have closed ${needed} cases. So far they have closed ${closed}.`;
  if (!last) return "It is about to look at the closed cases for the first time.";
  if (last.result === "not_confirmed") return `On ${day(last.at)} it had an idea, but newer cases contradicted it, so it dropped the idea.`;
  return `On ${day(last.at)} it looked at ${last.cases} closed cases and found nothing new.`;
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
      el("code", {}, `uv run python -m evaluation.compare ${now.champion} ${now.challenger}${now.challenger.startsWith("learned-") ? ` --learned ${now.challenger}.json` : ""}`),
      now.challenger.startsWith("learned-") &&
        el("p", {}, el("button", { type: "button", class: "quiet", onclick: () => download(now.challenger) }, `Download ${now.challenger}.json`)),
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

async function download(version) {
  const text = JSON.stringify(await get(`/versions/${version}/definition`), null, 2);
  const href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  el("a", { href, download: `${version}.json` }).click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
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
