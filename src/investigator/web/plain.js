// Turns what is on record into sentences that need no explanation. A sentence says only what its
// record says. The record itself is one click away, under "Records behind this".

import { capital, OUTCOMES } from "./words.js";
import { money } from "./dom.js";

const HIGH = 71; // the same line as in assessment.py
const SHARED = { device: "device", address: "address", payout_account: "payout account" };

// The made-up customers are called "bina-4c3784" and their transactions "txn-bina-4c3784".
export function nameOf(id) {
  const demo = /^(?:txn-)?([a-z]+)(?:-\d+)?-[0-9a-f]{6}$/.exec(id);
  if (demo) return capital(demo[1]);
  // Names stay in ReturnGuard. Its customers arrive here as "rg-1107".
  const returnGuard = /^rg-(\d+)$/.exec(id);
  return returnGuard ? `Customer ${returnGuard[1]}` : id;
}

// In the source's own currency if there is one, so the number is the same in ReturnGuard and here.
export function amountOf(c) {
  if (!c.original_amount) return money(c.exposure_inr);
  const [currency, amount] = c.original_amount.split(" ");
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(Number(amount));
}

export const kindOf = (c) => (c.source === "returnguard" ? "return" : "transfer");

function people(ids) {
  const names = [...new Set(ids.map(nameOf))];
  if (names.length > 3) return `${names.length} other customers`;
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
}

function sharedWith({ shared }) {
  const things = Object.keys(shared).map((k) => SHARED[k] ?? k.replaceAll("_", " "));
  return things.join(" and ");
}

const PLAIN = {
  get_transaction({ risk_score, reasons }) {
    const high = risk_score >= HIGH ? "high" : "not high";
    return `The risk score is ${risk_score} of 100, which is ${high}. ${reasons.length ? `Reason given: ${reasons.join(", ")}.` : "No reason was given."}`;
  },
  get_customer_history({ earlier_events, earlier_exposure_inr, confirmed_fraud }) {
    const before = earlier_events
      ? `${earlier_events} other ${earlier_events === 1 ? "transaction" : "transactions"} reported here in the last 90 days, worth ${money(earlier_exposure_inr)}.`
      : "No other transaction reported here in the last 90 days.";
    return `${before} ${confirmed_fraud ? "This customer has committed fraud before, confirmed by a person." : "No confirmed fraud by this customer."}`;
  },
  find_linked_customers({ shared, customers, confirmed_fraud }) {
    if (!customers.length) return "No other customer uses the same device, address or payout account.";
    const same = `Uses the same ${sharedWith({ shared })} as ${people(customers)}.`;
    return confirmed_fraud.length
      ? `${same} A person has confirmed fraud by ${people(confirmed_fraud)}.`
      : `${same} No fraud is confirmed there.`;
  },
  find_transfer_patterns({ in_24_hours, just_under_limit, limit_inr, newcomers_on_payout_account: newcomers }) {
    const many = `${in_24_hours} ${in_24_hours === 1 ? "transaction" : "transactions"} in 24 hours, ${just_under_limit} of them just under ${money(limit_inr)}.`;
    return newcomers.length ? `${many} ${people(newcomers)} recently started using the same payout account.` : many;
  },
  get_returnguard_record({ found, record }) {
    if (!found) return "ReturnGuard has no record of this return.";
    const n = record.earlier_returns;
    const vague = record.earlier_vague_reasons;
    const before = n === null
      ? "ReturnGuard has no history for this customer."
      : n === 0
        ? "It is this customer's first return."
        : `Before this, the customer returned ${n} ${n === 1 ? "order" : "orders"} worth ${money(record.earlier_refunds_inr)}${vague ? `, ${n === 1 ? "" : `${vague} of them `}with a vague reason` : ""}.`;
    const item = !record.inspection_result
      ? " The item has not been inspected."
      : record.inspection_result === "not_received"
        ? " The item never reached the warehouse."
        : ` The inspection of the item says: ${record.inspection_result.replaceAll("_", " ")}.`;
    const fraud = record.confirmed_fraud_cases
      ? ` ReturnGuard's analysts have confirmed fraud by this customer ${record.confirmed_fraud_cases === 1 ? "once" : `${record.confirmed_fraud_cases} times`}.`
      : " ReturnGuard's analysts have not confirmed fraud by this customer.";
    return before + item + fraud;
  },
  find_similar_cases({ cases }) {
    if (!cases.length) return "No similar case has been closed yet.";
    const fraud = cases.filter((c) => c.outcome === "fraud").length;
    return `People have closed ${cases.length} similar cases: ${fraud} as fraud, ${cases.length - fraud} as genuine.`;
  },
};

// ReturnGuard sends no device, address or payout account, so an empty answer proves nothing there.
const linksUnknown = (e) =>
  e.source_tool === "find_linked_customers" && e.source_ref.startsWith("customers/rg-") && !e.payload.customers.length;

export function plain(e) {
  if (e.trust !== "trusted_data") return e.summary;
  if (linksUnknown(e))
    return "ReturnGuard sends no device, address or payout account, so links to other customers could not be checked.";
  return PLAIN[e.source_tool]?.(e.payload) || e.summary;
}

// Rule-based versions quote a record's summary as a fact. A model writes its own sentence, and
// that is shown as it is.
export function plainClaim(claim, evidence) {
  const source = claim.evidence_ids.length === 1 && evidence.find((e) => e.id === claim.evidence_ids[0]);
  return source && source.summary === claim.text ? plain(source) : claim.text;
}

// One line for the list: the thing that makes this case different from the next one.
export function headline(c) {
  const last = (tool) => c.evidence.findLast((e) => e.source_tool === tool && e.trust === "trusted_data")?.payload;
  const links = last("find_linked_customers");
  const pattern = last("find_transfer_patterns");
  const reply = c.evidence.findLast((e) => e.source_tool === "customer_reply");
  if (links?.confirmed_fraud.length)
    return `Same ${sharedWith(links)} as ${people(links.confirmed_fraud)}, a confirmed fraud`;
  if (last("get_customer_history")?.confirmed_fraud || last("get_returnguard_record")?.confirmed_fraud) return "This customer has committed fraud before";
  if (pattern?.just_under_limit > 2)
    return `${pattern.just_under_limit} transfers just under ${money(pattern.limit_inr)} in one day`;
  if (reply) return "The customer has replied, but nobody has checked the answer";
  if (links?.customers.length) return `Same ${sharedWith(links)} as ${people(links.customers)}, nothing proven`;
  const reasons = last("get_transaction")?.reasons ?? [];
  const high = c.risk_score >= HIGH;
  if (reasons.length) return `${high ? "High risk" : "Risk"} score ${c.risk_score}: ${reasons[0]}`;
  return high ? `High risk score ${c.risk_score}, no reason given` : `Risk score ${c.risk_score}, no link to fraud found`;
}

// The rules give this one reason for every unclear case. Which signals disagree is on record.
const UNCLEAR = "The signals disagree, and the records alone cannot settle it.";

export function reasonFor(rationale, c, evidence) {
  if (rationale !== UNCLEAR) return rationale;
  const links = evidence.findLast((e) => e.source_tool === "find_linked_customers")?.payload;
  const score = c.risk_score >= HIGH ? "The risk score is high" : "The risk score is not high";
  if (links?.customers.length)
    return `${score}, and the ${sharedWith(links)} is shared with ${people(links.customers)}. That can be fraud, or for example a family.`;
  return c.risk_score >= HIGH ? "The risk score is high, but no record links this customer to fraud." : rationale;
}

export const verdictOf = (c) => {
  if (c.proposal?.outcome) return { kind: c.proposal.outcome, text: capital(OUTCOMES[c.proposal.outcome]) };
  if (c.proposal) return { kind: "unsure", text: "Not sure, wants to ask" };
  if (c.state === "needs_human") return { kind: "unsure", text: "Could not settle it" };
  if (c.state === "closed_fraud") return { kind: "fraud", text: "Fraud" };
  if (c.state === "closed_legit" || c.state === "auto_cleared") return { kind: "legit", text: "Genuine" };
  return null;
};
