// The names the code uses, in the words a reviewer would use.

import { money } from "./dom.js";

export const STATES = {
  new: "Waiting for the Worker",
  investigating: "Worker is investigating",
  awaiting_approval: "Waiting for your decision",
  awaiting_info: "Waiting for the customer",
  needs_human: "Handed to you",
  auto_cleared: "Cleared by the Worker",
  closed_legit: "Closed as legitimate",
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
  propose_disposition: "proposed how to close the case",
  request_customer_info: "asked to send the customer a question",
  clear_low_exposure_case: "cleared the case",
};

export const SOURCES = {
  get_transaction: "Transaction",
  get_customer_history: "Customer history",
  find_linked_customers: "Linked customers",
  find_transfer_patterns: "Transfer patterns",
  follow_links: "Chain of links",
  find_similar_cases: "Similar past cases",
  get_returnguard_record: "ReturnGuard",
  get_core_banking_record: "Fineract",
  customer_reply: "Customer's reply",
};

export const OUTCOMES = { fraud: "fraud", legit: "legitimate" };
const ADVICE = {
  fraud: "This looks like fraud",
  legit: "This looks legitimate",
  ask_customer: "The customer should be asked",
  hand_over: "A human has to settle this",
};

export const LEVELS = ["Shadow", "Suggest", "Assist", "Bounded"];

// One line of the trace: a title, the reason, and how it should stand out.
export function describe(line) {
  const d = line.detail;
  switch (line.kind) {
    case "case_opened":
      return {
        title: "Case opened",
        text: `Score ${d.risk_score}, ${money(d.exposure_inr)} at stake.`,
      };
    case "event_added":
      return { title: "Another event for this transaction" };
    case "duplicate_event":
      return { title: "Same event again, ignored", text: `Event ${d.event_id}`, tone: "quiet" };
    case "reads":
      return {
        title: "Gathered evidence",
        text: `${d.tools.map((t) => SOURCES[t] ?? t).join(", ")}.`,
      };
    case "tool_denied":
      return { title: `Blocked: ${d.tool}`, text: d.reason, tone: "blocked" };
    case "tool_call":
      return { title: capital(TOOLS[d.tool] ?? d.tool), text: said(d) };
    case "assessment":
      return { title: ADVICE[d.recommendation], text: d.rationale, model: d.model, tone: "key" };
    case "resumed":
      return { title: "Carried on after a crash", text: d.reason, tone: "recovery" };
    case "failure":
      return { title: "Something failed, so a human gets it", text: d.reason, tone: "recovery" };
    case "model_unavailable":
      return { title: "No answer from the language model", text: d.reason, tone: "recovery" };
    case "stopped":
      return { title: "Stopped, and handed to a human", text: d.reason };
    case "handed_over":
      return { title: "Handed to a human", text: d.reason };
    case "reminder":
      return { title: `Reminder ${d.number} to the ${d.waiting_for}` };
    case "approval_decided":
      return {
        title: d.decision === "approved" ? "Approved the proposal" : "Rejected the proposal",
        text: d.note,
        tone: "key",
      };
    case "quality_check":
      return {
        title: d.agrees ? "Checked: rightly cleared" : "Checked: should not have been cleared",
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
    return "Handed to a human";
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
