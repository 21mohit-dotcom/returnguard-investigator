// Start here: signing in, the top bar, which screen to show, and refreshing it every two seconds.

import * as activity from "./activity.js";
import { forgetKey, get, hasKey, setKey } from "./api.js";
import { ago, draw, el, updateAges } from "./dom.js";
import * as permissions from "./permissions.js";
import * as results from "./results.js";
import * as versions from "./versions.js";
import { LEVELS } from "./words.js";
import * as work from "./work.js";

const EVERY = 2000;
const SILENT_AFTER = 20;
const SILENT_AFTER_WITH_MODEL = 180; // one answer can take minutes on a laptop
const top = document.getElementById("top");
const main = document.getElementById("main");
const notice = document.getElementById("notice");
const SCREENS = [
  ["work", "Cases"],
  ["results", "Results"],
  ["activity", "Activity"],
  ["versions", "Versions"],
  ["permissions", "Permissions"],
];

let shown = null;
let turn = 0;

function route() {
  const [, screen = "work", rest] = location.hash.split("/");
  if (screen === "case") return { screen: "work", caseId: Number(rest), key: "work" };
  return { screen, rest, key: screen };
}

export async function refresh() {
  if (!hasKey()) return signIn();
  const mine = ++turn;
  const { screen, rest, caseId, key } = route();
  if (key !== shown) {
    main.replaceChildren();
    shown = key;
  }
  try {
    const data = await get("/work");
    if (mine !== turn) return; // something newer has started in the meantime
    draw(top, "bar", [data.worker, screen, silence(data)], () => bar(data, screen));
    if (screen === "activity") await activity.show(main, rest);
    else if (screen === "results") await results.show(main);
    else if (screen === "versions") await versions.show(main);
    else if (screen === "permissions") await permissions.show(main);
    else await work.show(main, caseId, data);
    updateAges(main, data.now);
    if (notice.dataset.kind === "offline") say("");
  } catch (error) {
    if (error.status === 401) {
      forgetKey();
      return signIn("That key was not accepted.");
    }
    if (error.status === 404) location.hash = "#/work";
    say(error.message, error.status === 0 ? "offline" : "error");
  }
}

// Does something for the reviewer, then shows the result at once.
export async function act(action) {
  say("");
  for (const button of main.querySelectorAll("button")) button.disabled = true;
  try {
    await action();
  } catch (error) {
    say(error.message, "error");
  } finally {
    for (const button of main.querySelectorAll("button")) button.disabled = false;
  }
  await refresh();
}

function say(text, kind = "") {
  notice.textContent = text;
  notice.dataset.kind = kind;
}

// ---------- the top bar ----------

// Work is waiting and the Worker has done nothing for a while. Nothing is lost: it is all queued.
function silence(data) {
  const waiting = data.cases.filter((c) => c.state === "new" || c.state === "investigating");
  if (!waiting.length || !data.worker.enabled) return null;
  const patience = data.worker.uses_model ? SILENT_AFTER_WITH_MODEL : SILENT_AFTER;
  const oldest = Math.min(...waiting.map((c) => new Date(c.opened_at)));
  const since = Math.max(oldest, new Date(data.worker.last_seen ?? 0));
  if (new Date(data.now) - since < patience * 1000) return null;
  const cases = waiting.length === 1 ? "1 open case is" : `${waiting.length} open cases are`;
  return `The Worker last did something ${ago(since, data.now)}. ${cases} saved, and will go on where it stopped.`;
}

function bar(data, screen) {
  const { worker } = data;
  const silent = silence(data);
  return [
    el(
      "div",
      { class: "bar" },
      el("a", { class: "brand", href: "#/work" }, "ReturnGuard Investigator"),
      el(
        "nav",
        { "aria-label": "Screens" },
        SCREENS.map(([key, title]) => el("a", { href: `#/${key}`, "aria-current": key === screen && "page" }, title)),
      ),
      el(
        "p",
        { class: "worker", "data-on": String(worker.enabled) },
        worker.enabled ? `Worker on, level ${worker.level} ${LEVELS[worker.level]}, ${worker.champion}` : "Worker switched off",
      ),
      el("button", { type: "button", class: "plain", onclick: signOut }, "Sign out"),
    ),
    silent && el("p", { class: "silent", role: "alert" }, silent),
  ];
}

function signOut() {
  forgetKey();
  refresh();
}

function signIn(problem) {
  top.replaceChildren();
  shown = null;
  if (document.getElementById("key") && !problem) return;
  main.className = "sign-in";
  const key = el("input", { type: "password", id: "key", required: true, autocomplete: "off" });
  const enter = (event) => {
    event.preventDefault();
    setKey(key.value.trim());
    refresh();
  };
  main.replaceChildren(
    el(
      "form",
      { onsubmit: enter },
      el("h1", {}, "ReturnGuard Investigator"),
      el("p", {}, "The Worker investigates. You decide. Every decision is kept under your name."),
      el("label", { for: "key" }, "Reviewer key"),
      key,
      problem && el("p", { class: "problem", role: "alert" }, problem),
      el("button", { type: "submit", class: "primary" }, "Sign in"),
    ),
  );
  key.focus();
}

window.addEventListener("hashchange", () => {
  say("");
  window.scrollTo(0, 0);
  refresh();
});
setInterval(() => {
  if (!document.hidden && hasKey()) refresh();
}, EVERY);
refresh();
