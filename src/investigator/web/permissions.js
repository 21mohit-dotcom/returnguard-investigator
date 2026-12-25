// What the Worker may do, who decided that, and the switch that stops it.

import { get, post } from "./api.js";
import { act } from "./app.js";
import { day, draw, el, money } from "./dom.js";
import { LEVELS } from "./words.js";

const ALLOWS = [
  "Investigates and takes notes. Humans get every case.",
  "May also propose how to close a case.",
  "May also propose a question to the customer.",
  "May also clear small cases that look legitimate.",
];
const EFFECTS = { allow: "Yes", needs_approval: "Asks first", deny: "No" };

export async function show(main) {
  main.className = "page permissions";
  const [rules, history] = await Promise.all([get("/permissions"), get("/limits")]);
  const now = history[0];
  draw(main, "head", now, () => [
    el("h1", {}, "Permissions"),
    el("p", { class: "lead" }, "These are checked before every action. A better version of the Worker does not get more of them."),
    controls(now),
  ]);
  draw(main, "earned", [rules.level_3, now], () => earned(rules.level_3, now));
  draw(main, "table", [rules.tools, now.autonomy_level], () => matrix(rules.tools, now.autonomy_level));
  draw(main, "never", rules.reserved_for_humans, (names) =>
    el(
      "section",
      { class: "never" },
      el("h2", {}, "Never, at any level"),
      el("p", {}, "No tool for these exists. The Worker's database login has no right to record them either."),
      el("ul", {}, names.map((n) => el("li", {}, n.replaceAll("_", " ")))),
    ),
  );
  draw(main, "history", history, () => past(history));
}

function controls(now) {
  const enabled = el("input", { type: "checkbox", id: "enabled", checked: now.enabled });
  const reason = el("input", { type: "text", id: "why", required: true, maxlength: "500" });
  const limit = el("input", { type: "number", id: "limit", min: "0", step: "1", value: String(Number(now.auto_clear_max_inr)) });
  const save = async (event) => {
    event.preventDefault();
    const level = Number(event.target.elements.level.value);
    await act(() =>
      post("/limits", {
        enabled: enabled.checked,
        autonomy_level: level,
        auto_clear_max_inr: limit.value || "0",
        reason: reason.value.trim(),
      }),
    );
  };
  return el(
    "form",
    { class: "controls", onsubmit: save },
    el("label", { class: "switch" }, enabled, el("span", {}, "The Worker may work"), el("small", {}, "Switched off, it stops at once and its cases go to humans.")),
    el(
      "fieldset",
      {},
      el("legend", {}, "Level"),
      LEVELS.map((name, level) =>
        el(
          "label",
          {},
          el("input", { type: "radio", name: "level", value: String(level), checked: level === now.autonomy_level }),
          el("b", {}, `${level} ${name}`),
          el("span", {}, ALLOWS[level]),
        ),
      ),
    ),
    el("div", { class: "field" }, el("label", { for: "limit" }, "At level 3, clear alone up to (₹)"), limit),
    el("div", { class: "field" }, el("label", { for: "why" }, "Reason for the change"), reason),
    el("button", { type: "submit", class: "primary" }, "Save"),
  );
}

function earned({ gates, checks }, now) {
  const clears = now.autonomy_level === 3;
  const looked = checks.agreed + checks.disagreed;
  return el(
    "section",
    {},
    el("h2", {}, clears ? "Level 3 is in force" : "Level 3 has to be earned"),
    el(
      "p",
      {},
      clears
        ? "One check that finds a mistake puts the Worker back to level 2."
        : "Nobody can grant it before the version in force has shown this:",
    ),
    el(
      "ul",
      { class: "gates" },
      gates.map((g) =>
        el("li", { "data-passed": String(g.passed) }, el("span", { class: "result" }, g.passed ? "Pass" : "Not yet"), el("b", {}, g.name), el("span", {}, g.detail)),
      ),
    ),
    (clears || looked > 0) &&
      el("p", {}, `Of the cases it cleared alone, humans have checked ${looked} and found ${checks.disagreed} wrong. ${checks.waiting} more are waiting for a check. At 10 the Worker stops clearing.`),
  );
}

function matrix(tools, current) {
  return el(
    "section",
    {},
    el("h2", {}, "Every tool the Worker has"),
    el(
      "div",
      { class: "scroll", tabindex: "0" },
      el(
        "table",
        { class: "matrix" },
        el(
          "thead",
          {},
          el("tr", {}, el("th", { scope: "col" }, "Tool"), LEVELS.map((name, level) => el("th", { scope: "col", "data-now": level === current }, `${level} ${name}`))),
        ),
        el(
          "tbody",
          {},
          tools.map((t) =>
            el(
              "tr",
              {},
              el("th", { scope: "row" }, el("span", { class: "id" }, t.name), el("small", {}, t.description)),
              t.effects.map((effect, level) => el("td", { "data-effect": effect, "data-now": level === current }, EFFECTS[effect])),
            ),
          ),
        ),
      ),
    ),
  );
}

function past(history) {
  return el(
    "section",
    {},
    el("h2", {}, "Who changed them"),
    el(
      "ol",
      { class: "feed" },
      history.map((r) =>
        el(
          "li",
          { "data-actor": "human" },
          el("time", { datetime: r.changed_at }, day(r.changed_at)),
          el("span", { class: "who" }, r.enabled ? `Level ${r.autonomy_level}` : "Switched off"),
          el("div", {}, el("b", {}, r.reason), el("p", {}, `Clear alone up to ${money(r.auto_clear_max_inr)}.`)),
          el("span", { class: "id" }, r.changed_by),
        ),
      ),
    ),
  );
}
