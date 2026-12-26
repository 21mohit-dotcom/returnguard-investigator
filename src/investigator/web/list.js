// The start page: what needs a person, first. Everything else is below it.

import { age, draw, el, money } from "./dom.js";
import { headline, kindOf, nameOf, verdictOf } from "./plain.js";
import { ALLOWS, STATES } from "./words.js";

const among = (...states) => (c) => states.includes(c.state) && !c.check_waiting;
export const needsYou = (c) => among("awaiting_approval", "needs_human")(c) || c.check_waiting;
const FINISHED = 5;
const HIDDEN = "how-it-works-hidden";
let allFinished = false;

export function show(main, work) {
  main.className = "page list";
  const mine = work.cases.filter(needsYou);
  const cases = JSON.stringify(work.cases);
  draw(main, "head", [mine.length, work.worker, work.cases.length > 0], () => head(mine.length, work));
  draw(main, "how", null, howItWorks);
  draw(main, "mine", cases, () => section(null, mine, work.now));
  const running = work.cases.filter(among("new", "investigating"));
  draw(main, "running", cases, () => section("The Worker is investigating", running, work.now));
  draw(main, "asked", cases, () => section("Waiting for the customer's answer", work.cases.filter(among("awaiting_info")), work.now));
  draw(main, "finished", [cases, allFinished], () => finished(work));
}

function head(count, { worker, cases }) {
  const title = count ? `${count} ${count === 1 ? "case needs" : "cases need"} your decision` : "Nothing needs your decision";
  return [
    el("h1", {}, title),
    el("p", { class: "lead" }, worker.enabled ? ALLOWS[worker.level].replace(/^It/, "The Worker") : "The Worker is switched off. New cases wait for a person."),
    !cases.length &&
      el(
        "div",
        { class: "start" },
        el("p", {}, "No transaction has been reported yet. This command sends some made-up ones:"),
        el("code", {}, "uv run python scripts/live.py"),
      ),
  ];
}

const STEPS = [
  ["Reported", "A payment or a return with a risk score comes in."],
  ["Investigated", "The Worker reads the records and looks for links to known fraud."],
  ["Suggested", "It suggests an answer. If it is not sure, it wants to ask the customer."],
  ["Decided by you", "You agree or decide otherwise. The Worker cannot block anyone or move money."],
];

function howItWorks() {
  const box = el(
    "details",
    { class: "how", open: localStorage.getItem(HIDDEN) === null },
    el("summary", {}, "How it works"),
    el("ol", {}, STEPS.map(([name, text], n) => el("li", {}, el("b", {}, `${n + 1}. ${name}`), el("span", {}, text)))),
  );
  box.addEventListener("toggle", () => {
    if (box.open) localStorage.removeItem(HIDDEN);
    else localStorage.setItem(HIDDEN, "yes");
  });
  return box;
}

function section(title, cases, now) {
  if (!cases.length) return null;
  return el(
    "section",
    { class: title ? "quieter" : "urgent" },
    title && el("h2", {}, title, " ", el("span", { class: "count" }, String(cases.length))),
    el("ul", { class: "cases" }, cases.map((c) => row(c, now))),
  );
}

function finished(work) {
  const cases = work.cases.filter((c) => among("auto_cleared", "closed_legit", "closed_fraud")(c));
  const more = () => {
    allFinished = true;
    show(document.getElementById("main"), work);
  };
  return [
    section("Closed", allFinished ? cases : cases.slice(0, FINISHED), work.now),
    !allFinished && cases.length > FINISHED &&
      el("button", { type: "button", class: "plain", onclick: more }, `Show ${cases.length - FINISHED} more`),
  ];
}

function row(c, now) {
  const verdict = verdictOf(c);
  return el(
    "li",
    {},
    el(
      "a",
      { href: `#/case/${c.id}`, title: c.transaction_id },
      el(
        "span",
        { class: "who" },
        el("b", {}, nameOf(c.customer_id)),
        el("span", {}, `${money(c.exposure_inr)} ${kindOf(c)}`),
      ),
      el("span", { class: "why" }, why(c)),
      el(
        "span",
        { class: "says" },
        c.closed_at ? "Closed as" : verdict && "The Worker says",
        verdict && el("strong", { "data-verdict": verdict.kind }, verdict.text),
      ),
      age(c.closed_at ?? c.opened_at, now),
    ),
  );
}

function why(c) {
  if (c.check_waiting) return "The Worker closed this by itself. Please check whether it was right.";
  if (c.evidence.length) return headline(c);
  return c.closed_at ? (c.state === "auto_cleared" ? STATES.auto_cleared : "Decided by a person") : STATES[c.state];
}
