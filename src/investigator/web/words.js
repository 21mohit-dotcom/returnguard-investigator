// The names the code uses, in the words a reviewer would use.

import { money } from "./dom.js";

export const STATES = {
  new: "Waiting for the Worker",
  investigating: "Worker is investigating",
  awaiting_approval: "Needs your decision",
  awaiting_info: "Waiting for the customer",
  needs_human: "Needs your decision",
  auto_cleared: "Closed as genuine by the Worker",
  closed_legit: "Closed as genuine",
  closed_fraud: "Closed as fraud",
};

export const TOOLS = {
  get_transaction: "read the transaction",
  get_customer_history: "read the customer's history",
  find_linked_customers: "looked for linked customers",
  find_transfer_patterns: "looked for transfer patterns",
  follow_links: "followed the links further",
  find_similar_cases: "looked for similar past cases",
  get_returnguard_record: "asked ReturnGuard for its record",
  get_core_banking_record: "asked Fineract for its record",
  add_note: "wrote a note",
  propose_disposition: "suggested how to close the case",
  request_customer_info: "asked to send the customer a question",
  clear_low_exposure_case: "closed the case by itself",
};

export const SOURCES = {
  get_transaction: "Risk score",
  get_customer_history: "Customer history",
  find_linked_customers: "Shared device, address or account",
  find_transfer_patterns: "Transfer patterns",
  follow_links: "Chain of links",
  find_similar_cases: "Similar past cases",
  get_returnguard_record: "ReturnGuard",
  get_core_banking_record: "Fineract",
  customer_reply: "Customer's reply",
};

export const OUTCOMES = { fraud: "fraud", legit: "genuine" };
const ADVICE = {
  fraud: "It thinks this is fraud",
  legit: "It thinks this is genuine",
  ask_customer: "Not sure: the customer should be asked",
  hand_over: "Not sure: a person has to decide",
};

export const LEVELS = ["Watch", "Suggest", "Suggest and ask", "Close small cases"];
export const ALLOWS = [
  "It only investigates. A person decides every case.",
  "It suggests an answer. A person decides.",
  "It suggests an answer, or a question for the customer. A person approves each one.",
  "It closes small cases that look genuine by itself. A person approves everything else.",
];

// For "Blocked: ...".
const TRIED = {
  propose_disposition: "suggesting how to close the case",
  request_customer_info: "asking the customer a question",
  clear_low_exposure_case: "closing the case by itself",
  add_note: "writing a note",
};

// One line of the trace: a title, the reason, and how it should stand out.
export function describe(line) {
  const d = line.detail;
  switch (line.kind) {
    case "case_opened":
      return {
        title: "Case opened",
        text: `Risk score ${d.risk_score}, ${money(d.exposure_inr)}.`,
      };
    case "event_added":
      return { title: "Another event for this transaction" };
    case "duplicate_event":
      return { title: "Same event again, ignored", text: `Event ${d.event_id}`, tone: "quiet" };
    case "reads":
      return {
        title: "Read the records",
        text: `${d.tools.map((t) => SOURCES[t] ?? t).join(", ")}.`,
      };
    case "tool_denied":
      return { title: `Blocked: ${TRIED[d.tool] ?? d.tool.replaceAll("_", " ")}`, text: d.reason, tone: "blocked" };
    case "tool_call":
      return { title: capital(TOOLS[d.tool] ?? d.tool), text: said(d) };
    case "assessment":
      return { title: ADVICE[d.recommendation], text: d.rationale, model: d.model, tone: "key" };
    case "resumed":
      return { title: "Carried on after a crash", text: d.reason, tone: "recovery" };
    case "failure":
      return { title: "Something failed, so a person gets it", text: d.reason, tone: "recovery" };
    case "model_unavailable":
      return { title: "No answer from the language model", text: d.reason, tone: "recovery" };
    case "stopped":
      return { title: "Stopped, and handed to a person", text: d.reason };
    case "handed_over":
      return { title: "Handed to a person", text: d.reason };
    case "reminder":
      return { title: `Reminder ${d.number} to the ${d.waiting_for}` };
    case "approval_decided":
      return {
        title: d.decision === "approved" ? "Agreed with the Worker" : "Did not agree with the Worker",
        text: d.note,
        tone: "key",
      };
    case "quality_check":
      return {
        title: d.agrees ? "Checked: rightly closed" : "Checked: should not have been closed",
        text: d.note,
        tone: "key",
      };
    case "customer_message":
      return { title: "Question sent to the customer (simulated)", text: d.text };
    case "transition":
      return { title: moved(line), text: d.reason };
    default:
      return { title: capital(line.kind.replaceAll("_", " ")), text: d.reason };
  }
}

function moved({ actor, detail }) {
  if (detail.to === "investigating") {
    return { worker: "Started investigating", human: "Sent back to the Worker", system: "Answer received" }[actor];
  }
  if (detail.to === "needs_human") {
    return "Handed to a person";
  }
  return STATES[detail.to] ?? detail.to;
}

function said(d) {
  if (d.args?.question) return `“${d.args.question}”`;
  if (d.args?.outcome) return `As ${OUTCOMES[d.args.outcome]}.`;
  return d.args?.text;
}

// The trace as someone would tell it. The database keeps every line.
export function tell(trace) {
  const story = [];
  for (const line of trace) {
    const last = story.at(-1);
    if (saidAlready(line, story.findLast((l) => l.case_id === line.case_id))) continue;
    const isRead = line.kind === "tool_call" && line.detail.evidence_ids;
    if (isRead && last?.kind === "reads" && last.case_id === line.case_id && last.round === line.round) {
      last.detail.tools.push(line.detail.tool);
    } else if (isRead) {
      story.push({ ...line, kind: "reads", detail: { tools: [line.detail.tool] } });
    } else {
      story.push(line);
    }
  }
  return story;
}

// An action is written down, and then the change of state it causes. To a reader that is one event.
function saidAlready(line, before) {
  if (line.kind !== "transition") return false;
  if (line.actor === "human") {
    if (before?.kind === "quality_check") return true;
    return before?.kind === "approval_decided" && line.detail.to === "needs_human";
  }
  if (line.detail.to === "awaiting_approval") return true;
  return line.detail.to === "needs_human" && before?.detail.reason === line.detail.reason;
}

export const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
