// Someone came from a return in ReturnGuard. Shows its case, or offers to investigate it now.

import { get, post } from "./api.js";
import { act } from "./app.js";
import { draw, el } from "./dom.js";

const PATIENCE = 90; // seconds; ReturnGuard's free server needs about a minute to wake up
const PROBLEMS = {
  not_held: "ReturnGuard has not put this return on hold, so there is nothing to investigate.",
  low_score: "Its risk score is too low for an investigation.",
};

export async function show(main, id) {
  main.className = "page case";
  const found = await get(`/returns/${encodeURIComponent(id)}`);
  if (found.case_id) {
    location.replace(`#/case/${found.case_id}`);
    return;
  }
  const waited = found.requested_at ? (new Date(found.now) - new Date(found.requested_at)) / 1000 : null;
  const state = found.problem ?? (waited === null ? "new" : waited > PATIENCE ? "late" : "asked");
  draw(main, "return", [id, state], () => page(id, state));
}

function page(id, state) {
  return [
    el("a", { class: "back", href: "#/work" }, "← All cases"),
    el("h1", {}, `Return ${id} from ReturnGuard`),
    state === "asked" || state === "late" ? coming(state) : offer(id, state),
  ];
}

function offer(id, state) {
  const start = () => act(() => post(`/returns/${encodeURIComponent(id)}/investigate`));
  return el(
    "section",
    { class: "decision" },
    el("h2", {}, PROBLEMS[state] ? "There is no investigation" : "Not investigated yet"),
    el("p", {}, PROBLEMS[state] ?? "The Worker reads the customer's records and suggests an answer. It cannot approve or reject the refund."),
    el(
      "div",
      { class: "buttons" },
      el("button", { type: "button", class: PROBLEMS[state] ? "quiet" : "primary", onclick: start }, PROBLEMS[state] ? "Look again" : "Investigate it now"),
    ),
  );
}

function coming(state) {
  return el(
    "section",
    { class: "settled" },
    el("h2", {}, "Fetching it from ReturnGuard"),
    el("p", {}, "The case opens here by itself. If ReturnGuard's free server is asleep, this takes about a minute."),
    state === "late" && [
      el("p", {}, "It is taking longer than usual. Is the connection to ReturnGuard running? This starts it:"),
      el("code", {}, "docker compose -f docker-compose.yml -f docker-compose.sources.yml up --build --detach api worker gateway feed"),
    ],
  );
}
