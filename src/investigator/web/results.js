// Is the Worker doing its job? What humans decided in live cases, against targets set beforehand.

import { get } from "./api.js";
import { draw, el, money, percent } from "./dom.js";

const DAYS = 30;
let tested = null; // made with the code, so once is enough
const STATUS = { met: "Met", missed: "Missed", too_few: "Too early to say" };

export async function show(main, worker) {
  main.className = "page results";
  const data = await get(`/outcomes?days=${DAYS}`);
  draw(main, "head", data.cases, () => head(data));
  tested ??= await get("/dashboard/tested.json");
  draw(main, "tested", worker.champion, () => againstScore(worker.champion));
  draw(main, "targets", data.targets, () => targets(data));
  draw(main, "money", [data.money, data.median_seconds_to_first_answer], () => facts(data));
}

function head({ cases }) {
  const waiting = `${cases.still_open} still open`;
  return [
    el("h1", {}, "Results"),
    el("p", { class: "lead" }, "Is the Worker doing its job? It should catch fraud, leave genuine customers alone, and save reviewers time. What a person decided counts as the truth."),
    el(
      "p",
      {},
      `Last ${DAYS} days: ${cases.opened} cases. People closed ${cases.closed_by_humans}, the Worker closed ${cases.cleared_alone} by itself, ${waiting}.`,
    ),
  ];
}

const MEASURES = [
  ["right", "Right answers", "A case nobody can settle from the records is right if a person gets it", percent],
  ["honest_accused", "Genuine customers called fraud", "Lower is better", percent],
  ["fraud_value_missed", "Fraud money called genuine", "Lower is better", percent],
];

// The version at work, next to what the score alone would have done on the same made-up cases.
function againstScore(champion) {
  const set = tested.find((s) => champion in s.versions);
  if (!set) return null;
  const names = [champion, ...Object.keys(set.versions).filter((v) => v !== champion)];
  return el(
    "section",
    { class: "against" },
    el("h2", {}, "What does the Worker add to the score?"),
    el("p", {}, `A test on ${set.cases} made-up cases with known answers. "Score alone" calls everything from 71 up fraud and the rest genuine.`),
    el(
      "div",
      { class: "scroll" },
      el(
        "table",
        {},
        el(
          "thead",
          {},
          el(
            "tr",
            {},
            el("td", {}),
            el("th", { scope: "col" }, "Score alone"),
            names.map((v) => el("th", { scope: "col", "data-now": v === champion }, `Worker ${v}`, el("small", {}, v === champion ? "works now" : "also tested"))),
          ),
        ),
        el(
          "tbody",
          {},
          MEASURES.map(([key, name, note, form]) =>
            el(
              "tr",
              {},
              el("th", { scope: "row" }, name, el("small", {}, note)),
              el("td", {}, form(set.score_only[key])),
              names.map((v) => el("td", { "data-now": v === champion }, el("b", {}, form(set.versions[v][key])))),
            ),
          ),
        ),
      ),
    ),
    el(
      "p",
      { class: "by" },
      set.unseen
        ? "The versions were not adjusted to these cases. They are made up, so this says nothing about real fraud."
        : "This version was built with these cases in view, so its numbers are optimistic. They are made up, and say nothing about real fraud.",
    ),
  );
}

function targets(data) {
  return el(
    "section",
    {},
    el("h2", {}, "Live cases against the targets"),
    el(
      "div",
      { class: "scroll" },
      el(
        "table",
        {},
        el("thead", {}, el("tr", {}, ["Measure", "Now", "Target", "Cases", "Result"].map((t) => el("th", { scope: "col" }, t)))),
        el("tbody", {}, data.targets.map(row)),
      ),
    ),
    el("p", { class: "by" }, `A result needs at least ${data.enough_cases} cases. With fewer, it would be mostly chance.`),
  );
}

function row(t) {
  return el(
    "tr",
    {},
    el("th", { scope: "row" }, t.name, el("small", {}, t.per)),
    el("td", {}, t.value === null ? "No case yet" : el("b", {}, percent(t.value))),
    el("td", {}, `${t.at_least ? "at least" : "at most"} ${percent(t.limit)}`),
    el("td", {}, String(t.cases)),
    el("td", { "data-status": t.status }, STATUS[t.status]),
  );
}

function duration(seconds) {
  if (seconds < 1.5) return "a second";
  return seconds < 90 ? `${Math.round(seconds)} seconds` : `${Math.round(seconds / 60)} minutes`;
}

function facts({ money: m, median_seconds_to_first_answer: wait }) {
  return el(
    "section",
    {},
    el("h2", {}, "In rupees and seconds"),
    m.fraud_cases
      ? el("p", {}, `People confirmed fraud in ${m.fraud_cases} ${m.fraud_cases === 1 ? "case" : "cases"}, worth ${money(m.at_stake_inr)}. The Worker had suggested fraud for ${money(m.called_fraud_inr)} of it.`)
      : el("p", {}, "No person has confirmed fraud yet."),
    wait !== null && el("p", {}, `Half of the cases had a first answer within ${duration(wait)} of being reported.`),
    el("p", { class: "by" }, "This is not money saved. Nobody knows what would have happened without the Worker."),
  );
}
