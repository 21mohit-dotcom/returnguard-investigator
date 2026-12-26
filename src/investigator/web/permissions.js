// What the Worker may do, who decided that, and the switch that stops it.

import { get, post } from "./api.js";
import { act } from "./app.js";
import { day, draw, el, money } from "./dom.js";
import { ALLOWS, capital, LEVELS } from "./words.js";

const NEVER = {
  block_customer: "block a customer",
  unblock_customer: "unblock a customer",
  authorise_transaction: "authorise a transaction",
  approve_refund: "approve a refund",
  reject_refund: "reject a refund",
  transfer_money: "move money",
  change_risk_policy: "change a risk rule",
  change_autonomy_level: "give itself more freedom",
  approve_proposal: "approve its own suggestion",
  close_case: "close a case as fraud",
};
const EFFECTS = { allow: "Yes", needs_approval: "Asks a person", deny: "No" };

export async function show(main) {
  main.className = "page permissions";
  const [rules, history] = await Promise.all([get("/permissions"), get("/limits")]);
  const now = history[0];
  draw(main, "head", now, () => [
    el("h1", {}, "What the Worker may do"),
    el("p", { class: "lead" }, "These limits are checked before every action. A better version of the Worker gets the same ones."),
  ]);
  draw(main, "never", rules.reserved_for_humans, never);
  draw(main, "controls", now, () => controls(now));
  draw(main, "earned", [rules.level_3, now], () => earned(rules.level_3, now));
  draw(main, "table", [rules.tools, now.autonomy_level], () => matrix(rules.tools, now.autonomy_level));
  draw(main, "history", history, () => past(history));
}

function never(names) {
  return el(
    "section",
    { class: "never" },
    el("h2", {}, "It can never"),
    el("ul", {}, names.map((n) => el("li", {}, NEVER[n] ?? n.replaceAll("_", " ")))),
    el("p", { class: "by" }, "The Worker has no tool for any of these, and its database login cannot record them either."),
  );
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
    el("label", { class: "switch" }, enabled, el("span", {}, "The Worker is on"), el("small", {}, "Switched off, it stops at once and a person gets its cases.")),
    el(
      "fieldset",
      {},
      el("legend", {}, "How much may it do?"),
      LEVELS.map((name, level) =>
        el(
          "label",
          {},
          el("input", { type: "radio", name: "level", value: String(level), checked: level === now.autonomy_level }),
          el("b", {}, `${level}. ${name}`),
          el("span", {}, ALLOWS[level]),
        ),
      ),
    ),
    el("div", { class: "field" }, el("label", { for: "limit" }, "At level 3, it may close cases up to (₹)"), limit),
    el("div", { class: "field" }, el("label", { for: "why" }, "Why are you changing this?"), reason),
    el("button", { type: "submit", class: "primary" }, "Save"),
  );
}

function earned({ gates, checks }, now) {
  const clears = now.autonomy_level === 3;
  const looked = checks.agreed + checks.disagreed;
  return el(
    "section",
    {},
    el("h2", {}, clears ? "The Worker has earned level 3" : "Level 3 has to be earned"),
    el(
      "p",
      {},
      clears
        ? "People check a hidden sample of what it closes. One mistake puts it back to level 2."
        : "Nobody can choose it before the Worker has shown this:",
    ),
    el(
      "ul",
      { class: "gates" },
      gates.map((g) =>
        el("li", { "data-passed": String(g.passed) }, el("span", { class: "result" }, g.passed ? "Pass" : "Not yet"), el("b", {}, g.name), el("span", {}, g.detail)),
      ),
    ),
    (clears || looked > 0) &&
      el("p", {}, `People have checked ${looked} of the cases it closed by itself and found ${checks.disagreed} wrong. ${checks.waiting} still wait for a check. At 10 it stops closing cases.`),
  );
}

function matrix(tools, current) {
  return el(
    "details",
    { class: "more" },
    el("summary", {}, el("b", {}, `All ${tools.length} tools, level by level`), el("span", {}, "Made by the same check that stops the Worker")),
    el(
      "div",
      { class: "scroll", tabindex: "0" },
      el(
        "table",
        { class: "matrix" },
        el(
          "thead",
          {},
          el("tr", {}, el("th", { scope: "col" }, "Tool"), LEVELS.map((name, level) => el("th", { scope: "col", "data-now": level === current }, `${level}. ${name}`))),
        ),
        el(
          "tbody",
          {},
          tools.map((t) =>
            el(
              "tr",
              {},
              el("th", { scope: "row" }, capital(t.description), el("small", { class: "id" }, t.name)),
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
    "details",
    { class: "more" },
    el("summary", {}, el("b", {}, "Who changed the limits"), el("span", {}, `${history.length} ${history.length === 1 ? "entry" : "entries"}`)),
    el(
      "ol",
      { class: "feed" },
      history.map((r) =>
        el(
          "li",
          { "data-actor": "human" },
          el("time", { datetime: r.changed_at }, day(r.changed_at)),
          el("span", { class: "who" }, r.enabled ? `Level ${r.autonomy_level}` : "Off"),
          el("div", {}, el("b", {}, r.reason), el("p", {}, `At level 3, up to ${money(r.auto_clear_max_inr)}.`)),
          el("span", { class: "id" }, r.changed_by),
        ),
      ),
    ),
  );
}
