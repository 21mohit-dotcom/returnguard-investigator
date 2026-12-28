// Start here: signing in, the top bar, which screen to show, and refreshing it every two seconds.

import * as activity from "./activity.js";
import { forgetKey, get, hasKey, setKey } from "./api.js";
import * as oneCase from "./case.js";
import { ago, draw, el, updateAges } from "./dom.js";
import * as list from "./list.js";
import * as permissions from "./permissions.js";
import * as results from "./results.js";
import * as oneReturn from "./return.js";
import * as versions from "./versions.js";

const EVERY = 2000;
const SILENT_AFTER = 20;
const SILENT_AFTER_WITH_MODEL = 180; // one answer can take minutes on a laptop
const top = document.getElementById("top");
const main = document.getElementById("main");
const notice = document.getElementById("notice");
const SCREENS = [
  ["work", "Cases"],
  ["results", "Results"],
  ["activity", "Activity log"],
  ["versions", "Versions"],
  ["permissions", "Limits"],
];

let shown = null;
let turn = 0;

function route() {
  const [, screen = "work", rest] = location.hash.split("/");
  if (screen === "case") return { screen: "work", caseId: Number(rest), key: "case" };
  if (screen === "return") return { screen: "work", returnId: rest, key: "return" };
  return { screen, rest, key: screen };
}

export async function refresh() {
  if (!hasKey()) return signIn();
  const mine = ++turn;
  const { screen, rest, caseId, returnId, key } = route();
  if (key !== shown) {
    main.replaceChildren();
    shown = key;
  }
  try {
    const data = await get("/work");
    if (mine !== turn) return; // something newer has started in the meantime
    draw(top, "bar", [data.worker, data.returnguard_url, screen, silence(data)], () => bar(data, screen));
    if (screen === "activity") await activity.show(main, rest);
    else if (screen === "results") await results.show(main, data.worker);
    else if (screen === "versions") await versions.show(main);
    else if (screen === "permissions") await permissions.show(main);
    else if (returnId) await oneReturn.show(main, returnId);
    else if (caseId) await oneCase.show(main, caseId, data);
    else list.show(main, data);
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
      el(
        "span",
        { class: "brand" },
        el("img", { src: "icon.svg", alt: "", width: 18, height: 18 }),
        data.returnguard_url
          ? el("a", { href: `${data.returnguard_url.replace(/\/+$/, "")}/investigator`, title: "Back to ReturnGuard" }, "ReturnGuard")
          : "ReturnGuard",
        el("a", { class: "here", href: "#/work" }, "Investigator"),
      ),
      el(
        "nav",
        { "aria-label": "Screens" },
        SCREENS.map(([key, title]) => el("a", { href: `#/${key}`, "aria-current": key === screen && "page" }, title)),
      ),
      el(
        "a",
        { class: "worker", href: "#/permissions", "data-on": String(worker.enabled) },
        worker.enabled ? "The Worker is on" : "The Worker is off",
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

// Anyone can read this key in the README. It works only where nobody has set another one.
const LOCAL_KEY = "local-reviewer-key";
const onThisComputer = ["localhost", "127.0.0.1"].includes(location.hostname);
let offered = null; // the key behind "Open the demo", if this copy has one

async function signIn(problem) {
  offered ??= await get("/demo").then((demo) => demo.key, () => "");
  const demoKey = offered || (onThisComputer && LOCAL_KEY);
  top.replaceChildren();
  shown = null;
  if (document.getElementById("key") && !problem) return;
  main.className = "sign-in";
  const key = el("input", { type: "password", id: "key", required: true, autocomplete: "off" });
  const enter = (value) => {
    setKey(value);
    refresh();
  };
  const submit = (event) => {
    event.preventDefault();
    enter(key.value.trim());
  };
  main.replaceChildren(
    el(
      "form",
      { onsubmit: submit },
      el("h1", {}, "ReturnGuard Investigator"),
      el("p", {}, "A Worker investigates suspicious payments and returns. You make the decision."),
      demoKey && [
        el("button", { type: "button", class: "primary", onclick: () => enter(demoKey) }, "Open the demo"),
        el(
          "p",
          { class: "by" },
          offered
            ? "All customers and payments are made up. You can decide every case. Notes are not kept, and the demo starts afresh after a break."
            : "Uses the demo key from the README. All customers and payments are made up.",
        ),
      ],
      el("label", { for: "key" }, demoKey ? "Or sign in with your own reviewer key" : "Reviewer key"),
      el("small", {}, "It is set as INVESTIGATOR_REVIEWER_KEYS on the server, and puts your name on each decision."),
      key,
      problem && el("p", { class: "problem", role: "alert" }, problem),
      el("button", { type: "submit", class: demoKey ? "quiet" : "primary" }, "Sign in"),
    ),
  );
  if (!demoKey) key.focus();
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
