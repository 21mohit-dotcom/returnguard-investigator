// Everything the Worker and the humans did, in all cases, newest first.

import { get } from "./api.js";
import { day, draw, el } from "./dom.js";
import { act } from "./app.js";
import { describe, tell } from "./words.js";

const FILTERS = [
  [null, "all", "Everything"],
  ["blocked", "blocked", "Blocked actions"],
  ["recovery", "recovery", "Failures and recovery"],
  ["human", "human", "Human decisions"],
  ["follow_up", "follow_up", "Follow-ups"],
  ["duplicates", "duplicates", "Duplicates ignored"],
];
const NOTHING = {
  blocked: "Nothing has been blocked. The policy check runs before every single action.",
  recovery: "Nothing has failed yet. To see a recovery, stop the Worker in the middle of a case and start it again.",
  human: "No human has decided anything yet.",
  follow_up: "Nobody has kept the Worker waiting long enough for a reminder.",
  duplicates: "No event has arrived twice.",
};
let older = [];
let shownGroup;

export async function show(main, group) {
  main.className = "page activity";
  if (group !== shownGroup) older = [];
  shownGroup = group;
  const data = await get(`/activity${group ? `?group=${group}` : ""}`);
  draw(main, "head", [data.counts, group], () => [
    el("h1", {}, "Activity"),
    el(
      "nav",
      { class: "filters", "aria-label": "Show" },
      FILTERS.map(([key, count, title]) =>
        el(
          "a",
          { href: key ? `#/activity/${key}` : "#/activity", "aria-current": key === (group ?? null) && "page" },
          title,
          " ",
          el("span", { class: "count" }, String(data.counts[count])),
        ),
      ),
    ),
  ]);
  const first = older.at(0)?.id ?? 0;
  const lines = [...data.lines.filter((l) => l.id > first), ...older];
  draw(main, "lines", lines, () => (lines.length ? table(lines, group) : el("p", { class: "empty" }, NOTHING[group] ?? "Nothing has happened yet.")));
}

function table(lines, group) {
  const more = async () => {
    const path = `/activity?before=${lines.at(-1).id}${group ? `&group=${group}` : ""}`;
    await act(async () => {
      older = [...lines, ...(await get(path)).lines];
    });
  };
  return [
    el(
      "ol",
      { class: "feed" },
      // Newest first, but told oldest first, so that reads of one case can be taken together.
      tell(lines.toReversed()).toReversed().map((line) => {
        const { title, text, tone } = describe(line);
        return el(
          "li",
          { "data-actor": line.actor, "data-tone": tone },
          el("time", { datetime: line.created_at }, day(line.created_at)),
          el("span", { class: "who" }, { worker: "Worker", human: "Human", system: "Outside" }[line.actor]),
          el("div", {}, el("b", {}, title), text && el("p", {}, text)),
          el("a", { class: "id", href: `#/case/${line.case_id}` }, line.transaction_id),
        );
      }),
    ),
    lines.length >= 100 && el("button", { type: "button", class: "quiet", onclick: more }, "Show older"),
  ];
}
