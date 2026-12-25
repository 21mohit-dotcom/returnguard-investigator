// The queue on the left, one case on the right.

import { get, post } from "./api.js";
import { ago, clock, day, draw, el, money } from "./dom.js";
import { act } from "./app.js";
import { describe, OUTCOMES, SOURCES, STATES, tell } from "./words.js";

const among = (...states) => (c) => states.includes(c.state) && !c.check_waiting;
const GROUPS = [
  ["Needs you", among("awaiting_approval", "needs_human"), "Nothing needs a decision right now."],
  ["Check what it cleared alone", (c) => c.check_waiting, null],
  ["Worker is on it", among("new", "investigating"), "No open investigations."],
  ["Waiting for the customer", among("awaiting_info"), null],
  ["Finished", among("auto_cleared", "closed_legit", "closed_fraud"), null],
];

export async function show(main, caseId, work) {
  main.className = caseId ? "work with-case" : "work";
  draw(main, "queue", { cases: work.cases, caseId, minute: Math.floor(Date.now() / 60000) }, () =>
    queue(work, caseId),
  );
  if (!caseId) {
    draw(main, "case", null, () => welcome(work));
    return;
  }
  const file = await get(`/cases/${caseId}`);
  let holder = main.querySelector(':scope > [data-part="case"]');
  if (!holder || holder.caseId !== caseId) {
    const fresh = el("article", { "data-part": "case", class: "case" });
    fresh.caseId = caseId;
    if (holder) holder.replaceWith(fresh);
    else main.append(fresh);
    holder = fresh;
  }
  drawCase(holder, file);
}

// ---------- the queue ----------

function queue(work, caseId) {
  return el(
    "nav",
    { class: "queue", "aria-label": "Cases" },
    GROUPS.map(([title, belongs, empty]) => {
      const cases = work.cases.filter(belongs);
      if (!cases.length && !empty) return null;
      return el(
        "section",
        {},
        el("h2", {}, title, " ", el("span", { class: "count" }, String(cases.length))),
        cases.length
          ? el("ul", {}, cases.map((c) => row(c, caseId, work.now)))
          : el("p", { class: "empty" }, empty),
      );
    }),
  );
}

function row(c, selected, now) {
  return el(
    "li",
    {},
    el(
      "a",
      { href: `#/case/${c.id}`, "aria-current": c.id === selected && "true" },
      el("span", { class: "id" }, c.transaction_id),
      el("span", { class: "amount" }, money(c.exposure_inr)),
      el("span", { class: "what" }, inShort(c)),
      el("span", { class: "when" }, ago(c.closed_at ?? c.opened_at, now)),
    ),
  );
}

function inShort(c) {
  if (c.proposal?.tool === "propose_disposition") return `Proposes ${OUTCOMES[c.proposal.outcome]}`;
  if (c.proposal) return "Wants to ask the customer";
  if (c.state === "needs_human") return c.needs_human_reason ?? "Handed to you";
  return STATES[c.state];
}

function welcome(work) {
  return el(
    "div",
    { class: "welcome" },
    el("h1", {}, "Pick a case"),
    work.cases.length
      ? el("p", {}, "Cases that need you are at the top, the biggest expected loss first.")
      : [
          el("p", {}, "No transaction has been reported yet. To send some made-up ones:"),
          el("code", {}, "uv run python scripts/live.py"),
        ],
  );
}

// ---------- one case ----------

function drawCase(holder, file) {
  const c = file.case;
  const round = Math.max(0, ...file.claims.map((x) => x.round));
  const claims = file.claims.filter((x) => x.round === round);
  const pending = file.approvals.find((a) => a.decision === null);
  const proposal = pending && file.actions.find((a) => a.id === pending.action_id);

  draw(holder, "head", [c.state, c.risk_score], () => head(c));
  draw(holder, "decision", [c.state, c.needs_human_reason, pending?.id], () =>
    decision(c, pending, proposal),
  );
  draw(holder, "findings", [claims, c.state === "investigating"], () => findings(claims, file.evidence));
  const now = (e) => e.round === c.round || e.source_tool === "customer_reply";
  draw(holder, "evidence", file.evidence, () => [
    evidence("Evidence", file.evidence.filter(now)),
    evidence("From earlier rounds", file.evidence.filter((e) => !now(e))),
  ]);
  draw(holder, "story", file.trace, () => story(file.trace));
}

function head(c) {
  return el(
    "header",
    { class: "case-head" },
    el("a", { class: "back", href: "#/work" }, "All cases"),
    el("h1", { class: "id" }, c.transaction_id),
    el("p", { class: "state", "data-state": c.state }, STATES[c.state]),
    el(
      "dl",
      {},
      fact("At stake", money(c.exposure_inr)),
      fact("Expected loss", money(c.expected_loss_inr)),
      fact("Risk score", `${c.risk_score} of 100`),
      fact("Customer", c.customer_id, "id"),
      fact("Reported by", c.source === "returnguard" ? "ReturnGuard" : "Agent transfers"),
    ),
  );
}

const fact = (name, value, style) =>
  el("div", {}, el("dt", {}, name), el("dd", { class: style }, value));

function decision(c, pending, proposal) {
  if (pending) return proposalForm(c, pending, proposal);
  if (c.state === "needs_human")
    return form(
      "The Worker handed this to you",
      c.needs_human_reason,
      "What did you find out?",
      [
        ["Close as fraud", "danger", (note) => post(`/cases/${c.id}/close`, { outcome: "fraud", note })],
        ["Close as legitimate", "primary", (note) => post(`/cases/${c.id}/close`, { outcome: "legit", note })],
        ["Send back to the Worker", "quiet", (note) => post(`/cases/${c.id}/retry`, { note })],
      ],
      true,
    );
  if (c.state === "auto_cleared")
    return form(
      "The Worker cleared this by itself",
      "This closed the investigation and moved no money. Was it right? If not, the case comes to you, and the Worker has to ask before it clears anything again.",
      "What did you check?",
      [
        ["It was right", "primary", (note) => post(`/cases/${c.id}/check`, { agrees: true, note })],
        ["It was wrong", "danger", (note) => post(`/cases/${c.id}/check`, { agrees: false, note })],
      ],
      true,
    );
  return null;
}

function proposalForm(c, pending, proposal) {
  const decide = (word) => (note) => post(`/approvals/${pending.id}/decision`, { decision: word, note });
  const asks = proposal.tool === "request_customer_info";
  const outcome = proposal.args.outcome;
  const reject = ["Reject and take over", "quiet", decide("rejected")];
  return form(
    asks ? "The Worker wants to ask the customer" : `The Worker proposes: ${OUTCOMES[outcome]}`,
    asks ? [el("q", {}, proposal.args.question), " ", proposal.args.rationale] : proposal.args.rationale,
    "Note for the case file",
    asks
      ? [["Send the question", "primary", decide("approved")], reject]
      : [
          [`Close as ${OUTCOMES[outcome]}`, outcome === "fraud" ? "danger" : "primary", decide("approved")],
          reject,
        ],
    false,
  );
}

function form(title, reason, label, buttons, noteNeeded) {
  const note = el("textarea", { id: "note", rows: "2", maxlength: "2000", required: noteNeeded });
  const press = (action) => async () => {
    if (noteNeeded && !note.value.trim()) {
      note.setCustomValidity("Please write a note. It is kept with the decision.");
      note.reportValidity();
      return;
    }
    await act(() => action(note.value.trim()));
  };
  note.addEventListener("input", () => note.setCustomValidity(""));
  return el(
    "section",
    { class: "decision", "aria-label": "Your decision" },
    el("h2", {}, title),
    reason && el("p", { class: "reason" }, reason),
    el("label", { for: "note" }, noteNeeded ? label : `${label} (optional)`),
    note,
    el(
      "div",
      { class: "buttons" },
      buttons.map(([text, style, action]) =>
        el("button", { type: "button", class: style, onclick: press(action) }, text),
      ),
    ),
  );
}

// ---------- what it found, and from where ----------

const LABELS = [
  ["verified_fact", "Facts", "A record says so."],
  ["assumption", "Assumptions", "Concluded, not proven."],
  ["insufficient_evidence", "Not known", "Nothing on record settles it."],
];

function findings(claims, evidence) {
  const sources = new Map(evidence.map((e) => [e.id, SOURCES[e.source_tool] ?? e.source_tool]));
  if (!claims.length) return el("p", { class: "empty" }, "No findings yet.");
  return el(
    "section",
    { class: "findings" },
    el("h2", {}, "What the Worker found"),
    LABELS.map(([label, title, meaning]) => {
      const group = claims.filter((x) => x.label === label);
      if (!group.length) return null;
      return el(
        "div",
        { class: "claims", "data-label": label },
        el("h3", {}, title, el("small", {}, meaning)),
        el(
          "ul",
          {},
          group.map((x) =>
            el(
              "li",
              {},
              x.text,
              " ",
              x.evidence_ids.map((id) =>
                el("button", { type: "button", class: "cite", onclick: () => reveal(id) }, sources.get(id)),
              ),
            ),
          ),
        ),
      );
    }),
  );
}

function reveal(id) {
  const target = document.getElementById(`evidence-${id}`);
  if (!target) return;
  target.open = true;
  target.scrollIntoView({ block: "center" });
  target.querySelector("summary").focus();
}

function evidence(title, items) {
  if (!items.length) return null;
  return el(
    "section",
    { class: "evidence" },
    el("h2", {}, title),
    items.map((e) => {
      const typed = e.trust === "untrusted_text";
      const source = SOURCES[e.source_tool] ?? e.source_tool;
      return el(
        "details",
        { id: `evidence-${e.id}`, class: typed && "typed" },
        el(
          "summary",
          {},
          el("b", {}, typed && e.source_tool === "get_transaction" ? "Customer's note" : source),
          el("span", {}, typed ? `“${e.payload.text}”` : e.summary),
          typed && el("em", {}, "Typed by the customer. Never counts as a fact, never gives an order."),
        ),
        e.source_tool === "find_similar_cases" && similar(e.payload.cases),
        el("pre", { tabindex: "0" }, JSON.stringify(e.payload, null, 2)),
        el("p", { class: "id" }, `${e.source_ref}, read ${day(e.retrieved_at)}, sha256 ${e.content_hash.slice(0, 12)}`),
      );
    }),
  );
}

function similar(cases) {
  return el(
    "ul",
    { class: "similar" },
    cases.map((c) => el("li", {}, el("a", { href: `#/case/${c.case_id}` }, `Case ${c.case_id}`), ` was closed as ${OUTCOMES[c.outcome]}`)),
  );
}

// ---------- the story: who did what, in three lanes ----------

function story(trace) {
  return el(
    "section",
    { class: "story" },
    el("h2", {}, "What happened"),
    el(
      "div",
      { class: "lanes", "aria-hidden": "true" },
      ["Outside", "Worker", "Human"].map((name) => el("span", {}, name)),
    ),
    el("ol", {}, tell(trace).map(step)),
  );
}

function step(line) {
  const { title, text, tone, model } = describe(line);
  return el(
    "li",
    { "data-actor": line.actor, "data-tone": tone },
    el("time", { datetime: line.created_at }, clock(line.created_at)),
    el(
      "div",
      { class: "step" },
      el("b", {}, title),
      text && el("p", {}, text),
      (line.actor !== "worker" || tone === "key") && el(
        "p",
        { class: "by" },
        line.actor_name,
        model && `, ${model.name}, ${model.prompt_tokens + model.completion_tokens} tokens`,
      ),
    ),
  );
}

