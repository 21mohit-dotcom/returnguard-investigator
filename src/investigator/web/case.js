// One case on one page: the question, the choices, and the reasons. The rest opens on request.

import { get, post } from "./api.js";
import { act } from "./app.js";
import { clock, day, draw, el, money } from "./dom.js";
import { needsYou } from "./list.js";
import { amountOf, kindOf, nameOf, plain, plainClaim, reasonFor } from "./plain.js";
import { capital, describe, OUTCOMES, SOURCES, tell } from "./words.js";

export async function show(main, caseId, work) {
  main.className = "page case";
  const file = await get(`/cases/${caseId}`);
  let holder = main.querySelector(":scope > article");
  if (holder?.caseId !== caseId) {
    holder = skeleton();
    holder.caseId = caseId;
    main.replaceChildren(holder);
  }
  const c = file.case;
  const round = Math.max(0, ...file.claims.map((x) => x.round));
  const claims = file.claims.filter((x) => x.round === round);
  const pending = file.approvals.find((a) => a.decision === null);
  const proposal = pending && file.actions.find((a) => a.id === pending.action_id);
  const next = work.cases.find((x) => needsYou(x) && x.id !== caseId);
  const shared = Math.max(0, ...file.evidence.map((e) => e.round));

  const [top, history, records] = ["top", "history", "records"].map((n) => holder.querySelector(`[data-zone="${n}"]`));
  const link = file.returnguard_link;
  draw(top, "head", [c.state, c.risk_score, link], () => head(c, link));
  draw(top, "steps", [c.state, pending?.id, file.trace.length], () => steps(file, proposal));
  const checking = work.cases.some((x) => x.id === caseId && x.check_waiting);
  draw(top, "decision", [c.state, pending?.id, checking, next?.id], () => decision(file, pending, proposal, checking, next));
  draw(top, "reasons", [claims, file.evidence, c.state === "investigating"], () => reasons(c, claims, file.evidence, holder));

  const story = tell(file.trace);
  draw(history.querySelector("summary"), "title", story.length, () => heading("Everything that happened", `${story.length} steps, each with who did it`));
  draw(history.querySelector("div.inside"), "story", file.trace, () => lanes(story));
  const current = file.evidence.filter((e) => e.round === shared || e.source_tool === "customer_reply");
  draw(records.querySelector("summary"), "title", file.evidence.length, () => heading("Records behind this", "The original data, where it came from and when"));
  draw(records.querySelector("div.inside"), "records", file.evidence, () => [
    current.map(record),
    current.length < file.evidence.length && el("h3", {}, "Read earlier, before the customer answered"),
    file.evidence.filter((e) => !current.includes(e)).map(record),
  ]);
}

const heading = (title, text) => [el("b", {}, title), el("span", {}, text)];

// What someone has opened stays open: these boxes are made once, and only their contents change.
function skeleton() {
  const box = (name) => el("details", { class: "more", "data-zone": name }, el("summary", {}), el("div", { class: "inside" }));
  return el("article", {}, el("div", { "data-zone": "top" }), box("history"), box("records"));
}

function head(c, link) {
  return [
    el("a", { class: "back", href: "#/work" }, "← All cases"),
    el("h1", {}, `${nameOf(c.customer_id)}, ${amountOf(c)} ${kindOf(c)}`),
    el(
      "p",
      { class: "lead" },
      `Reported ${day(c.opened_at)} with risk score ${c.risk_score} of 100${c.original_amount ? `, about ${money(c.exposure_inr)}` : ""}. `,
      el("span", { class: "id" }, link ? `return ${c.transaction_id}` : c.transaction_id),
    ),
    link && el("p", { class: "origin" }, "ReturnGuard put this return on hold. ", el("a", { href: link }, "See it in ReturnGuard")),
  ];
}

// ---------- where the case stands ----------

function steps(file, proposal) {
  const c = file.case;
  const asked = file.actions.findLast((a) => a.tool === "request_customer_info");
  const reply = file.evidence.findLast((e) => e.source_tool === "customer_reply");
  const read = new Set(file.evidence.map((e) => e.source_tool).filter((t) => t !== "customer_reply")).size;
  const working = c.state === "new" || c.state === "investigating";
  const asking = proposal?.tool === "request_customer_info";
  const rejected = asked && !asking && !reply && c.state !== "awaiting_info" && !working;
  const list = [
    ["Reported", clock(c.opened_at), "done"],
    ["Worker investigates", read ? `${read} records read` : "Starting", working && !reply ? "now" : "done"],
  ];
  if (asked && !rejected) {
    const text = asking ? "Needs your OK" : c.state === "awaiting_info" ? "No answer yet" : reply ? "Answered" : "Asked";
    list.push(["Customer is asked", text, asking || c.state === "awaiting_info" ? "now" : "done"]);
    if (working && reply) list.push(["Worker looks again", "With the answer", "now"]);
  }
  if (c.state === "auto_cleared") list.push(["Worker closed it", "Small and genuine", "done"]);
  else {
    const yours = c.state === "needs_human" || (proposal && !asking);
    list.push(["You decide", c.closed_at ? "Done" : yours ? "Now" : "Later", c.closed_at ? "done" : yours ? "now" : "later"]);
  }
  return el(
    "ol",
    { class: "steps", "aria-label": "Where this case stands" },
    list.map(([name, text, when]) =>
      el("li", { "data-when": when, "aria-current": when === "now" && "step" }, el("b", {}, name), el("span", {}, text)),
    ),
  );
}

// ---------- your decision ----------

const SAFE = "This closes the case and nothing else. No money moves and nobody is blocked.";

function decision(file, pending, proposal, checking, next) {
  const c = file.case;
  const close = (outcome) => (note) => post(`/cases/${c.id}/close`, { outcome, note });
  if (pending) return proposed(file, pending, proposal, close);
  if (c.state === "needs_human")
    return question(
      "Is this fraud or genuine?",
      c.needs_human_reason ?? "The Worker could not settle this.",
      [],
      [
        ["It is fraud", "fraud", "What shows that it is fraud?", close("fraud")],
        ["It is genuine", "legit", "What shows that it is genuine?", close("legit")],
        ["Let the Worker look again", "", "What has changed?", (note) => post(`/cases/${c.id}/retry`, { note })],
      ],
      SAFE,
    );
  if (checking)
    return question(
      "The Worker closed this by itself. Was it right?",
      "If it was wrong, you get the case, and the Worker must ask again before it closes anything.",
      [],
      [
        ["It was right", "legit", "What did you check?", (note) => post(`/cases/${c.id}/check`, { agrees: true, note })],
        ["It was wrong", "fraud", "What did you check?", (note) => post(`/cases/${c.id}/check`, { agrees: false, note })],
      ],
      "No money has moved.",
    );
  return nothingToDo(file, next);
}

function proposed({ case: c, evidence }, pending, proposal, close) {
  const reason = reasonFor(proposal.args.rationale, c, evidence);
  const answer = (word, note = "") => post(`/approvals/${pending.id}/decision`, { decision: word, note });
  // Deciding otherwise is two steps on record: the suggestion is rejected, and then a person closes the case.
  const instead = (outcome) => async (note) => {
    await answer("rejected", note);
    await close(outcome)(note);
  };
  const fraud = ["It is fraud", "fraud", "What shows that it is fraud?", instead("fraud")];
  const genuine = ["It is genuine", "legit", "What shows that it is genuine?", instead("legit")];
  if (proposal.tool === "request_customer_info")
    return question(
      "The Worker is not sure and wants to ask the customer",
      reason,
      [["Send this question", () => answer("approved")]],
      [fraud, genuine],
      "Nothing is sent until you agree.",
      proposal.args.question,
    );
  const outcome = proposal.args.outcome;
  return question(
    outcome === "fraud" ? "The Worker thinks this is fraud" : "The Worker thinks this is genuine",
    reason,
    [[outcome === "fraud" ? "Agree, it is fraud" : "Agree, it is genuine", () => answer("approved")]],
    [outcome === "fraud" ? genuine : fraud],
    SAFE,
  );
}

function question(title, reason, agree, others, after, quote) {
  const why = el("div", { class: "why-form" });
  const open = ([text, , label, action], button) => {
    for (const b of buttons.querySelectorAll("button")) b.setAttribute("aria-expanded", String(b === button));
    const note = el("textarea", { id: "note", rows: "2", maxlength: "2000", required: true });
    const send = async (event) => {
      event.preventDefault();
      if (note.value.trim()) await act(() => action(note.value.trim()));
      else note.focus();
    };
    why.replaceChildren(
      el(
        "form",
        { onsubmit: send },
        el("label", { for: "note" }, label),
        el("small", {}, "One sentence is enough. It is kept with your decision."),
        note,
        el("button", { type: "submit", class: "primary" }, `Confirm: ${text.toLowerCase()}`),
      ),
    );
    note.focus();
  };
  const buttons = el(
    "div",
    { class: "buttons" },
    agree.map(([text, action]) => el("button", { type: "button", class: "primary", onclick: () => act(action) }, text)),
    agree.length > 0 && el("span", { class: "or" }, "or decide yourself:"),
    others.map((o) => el("button", { type: "button", "data-verdict": o[1], "aria-expanded": "false", onclick: (e) => open(o, e.currentTarget) }, o[0])),
  );
  return el(
    "section",
    { class: "decision", "aria-label": "Your decision" },
    el("h2", {}, title),
    el("p", {}, reason),
    quote && el("blockquote", {}, quote),
    buttons,
    why,
    el("p", { class: "after" }, after),
  );
}

function nothingToDo({ case: c, trace, returnguard_link: link }, next) {
  const last = trace.findLast((l) => l.actor === "human" && l.detail.reason !== undefined && l.kind === "transition");
  const approved = trace.findLast((l) => l.kind === "approval_decided" && l.detail.note);
  const reason = last?.detail.reason ?? approved?.detail.note;
  const note = reason === "Approved the proposal." ? "A person agreed with the Worker." : reason;
  const say = {
    new: ["The Worker will start on this in a moment", null],
    investigating: ["The Worker is investigating", "This page updates by itself."],
    awaiting_info: ["Waiting for the customer's answer", "The Worker looks at the case again when it arrives."],
    auto_cleared: ["The Worker closed this as genuine", "It was small and looked genuine. No money moved."],
    closed_legit: ["Closed as genuine", note],
    closed_fraud: ["Closed as fraud", note],
  }[c.state];
  return el(
    "section",
    { class: "settled", "data-state": c.state },
    el("h2", {}, say[0]),
    say[1] && el("p", {}, say[1]),
    link && c.closed_at &&
      el("p", {}, "The refund itself is decided in ReturnGuard. ", el("a", { href: link }, "Decide the refund")),
    next
      ? el("a", { class: "button", href: `#/case/${next.id}` }, `Next: ${nameOf(next.customer_id)}, ${amountOf(next)}`)
      : el("a", { class: "button", href: "#/work" }, "Back to all cases"),
  );
}

// ---------- why ----------

const LABELS = [
  ["verified_fact", "Known", "A record shows it"],
  ["assumption", "Assumed", "The Worker concludes it, nothing proves it"],
  ["insufficient_evidence", "Not known", "No record settles it"],
];

function reasons(c, claims, evidence, holder) {
  if (!claims.length) return c.state === "investigating" ? el("p", { class: "empty" }, "The Worker has no findings yet.") : null;
  const said = evidence.filter((e) => e.trust === "untrusted_text");
  return [
    el(
      "section",
      { class: "reasons" },
      el("h2", {}, "What the Worker found"),
      LABELS.map(([label, title, meaning]) => {
        const group = claims.filter((x) => x.label === label);
        if (!group.length) return null;
        return el(
          "div",
          { class: "claims", "data-label": label },
          el("h3", {}, title, el("small", {}, meaning)),
          el("ul", {}, group.map((x) => claim(x, evidence, holder))),
        );
      }),
    ),
    said.length > 0 &&
      el(
        "section",
        { class: "said" },
        el("h2", {}, "What the customer says"),
        said.map((e) => el("blockquote", {}, e.payload.text)),
        el("p", { class: "by" }, "Only the customer's own words. The Worker does not count them as proof and does not follow orders in them."),
      ),
  ];
}

function claim(x, evidence, holder) {
  const sources = x.evidence_ids.map((id) => evidence.find((e) => e.id === id)).filter(Boolean);
  return el(
    "li",
    {},
    el("span", {}, plainClaim(x, evidence)),
    x.label === "verified_fact" &&
      sources.map((e) => el("button", { type: "button", class: "cite", onclick: () => reveal(holder, e.id) }, "See record")),
  );
}

function reveal(holder, id) {
  holder.querySelector('[data-zone="records"]').open = true;
  const target = holder.querySelector(`#record-${id}`);
  target.scrollIntoView({ block: "center" });
  target.focus();
}

// ---------- on request: the records, and the whole story in three lanes ----------

function record(e) {
  const typed = e.trust === "untrusted_text";
  const title = typed && e.source_tool === "get_transaction" ? "Customer's note" : (SOURCES[e.source_tool] ?? e.source_tool);
  return el(
    "section",
    { class: "record", id: `record-${e.id}`, tabindex: "-1" },
    el("h3", {}, title),
    el("p", {}, typed ? `“${e.payload.text}”` : plain(e)),
    e.source_tool === "find_similar_cases" &&
      el(
        "ul",
        { class: "similar" },
        e.payload.cases.map((x) => el("li", {}, el("a", { href: `#/case/${x.case_id}` }, `Case ${x.case_id}`), ` was closed as ${OUTCOMES[x.outcome]}`)),
      ),
    el(
      "details",
      {},
      el("summary", {}, "Raw data"),
      el("pre", { tabindex: "0" }, JSON.stringify(e.payload, null, 2)),
      el("p", { class: "id" }, `${e.source_ref}, read ${day(e.retrieved_at)}, sha256 ${e.content_hash.slice(0, 12)}`),
    ),
  );
}

function lanes(story) {
  return el(
    "div",
    { class: "story" },
    el("div", { class: "lanes", "aria-hidden": "true" }, ["Outside", "Worker", "Person"].map((name) => el("span", {}, name))),
    el("ol", {}, story.map(step)),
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
      el("b", {}, capital(title)),
      text && el("p", {}, text),
      (line.actor !== "worker" || tone === "key") &&
        el(
          "p",
          { class: "by" },
          line.actor_name,
          model && `, ${model.name}, ${model.prompt_tokens + model.completion_tokens} tokens`,
        ),
    ),
  );
}
