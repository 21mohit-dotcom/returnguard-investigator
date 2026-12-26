// Builds the page out of elements. Text is always set as text, never as HTML: customers can type
// anything into a note, and it ends up on this screen.

export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

// Draws a part of the page again only if its data has changed. So a refresh every two seconds does
// not close what someone has opened, or empty what they are typing.
export function draw(parent, name, data, build) {
  const print = JSON.stringify(data);
  let slot = parent.querySelector(`:scope > [data-part="${name}"]`);
  if (slot && slot.print === print) return;
  const fresh = el("div", { "data-part": name }, build(data));
  fresh.print = print;
  if (slot) slot.replaceWith(fresh);
  else parent.append(fresh);
}

export function money(amount) {
  const options = { style: "currency", currency: "INR", maximumFractionDigits: 0 };
  return new Intl.NumberFormat("en-IN", options).format(Number(amount));
}

export const percent = (part) => `${Math.round(part * 100)}%`;

export function clock(moment) {
  return new Date(moment).toLocaleTimeString("en-IN", { hour12: false });
}

export function day(moment) {
  const options = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
  return new Date(moment).toLocaleString("en-IN", { ...options, hour12: false });
}

export function ago(moment, now) {
  const seconds = Math.max(0, Math.round((new Date(now) - new Date(moment)) / 1000));
  if (seconds < 60) return `${seconds} s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  const days = Math.round(seconds / 86400);
  return days === 1 ? "1 day ago" : `${days} days ago`;
}

// "5 s ago" goes out of date while its data stays the same, so draw() would never touch it again.
export function age(moment, now) {
  return el("span", { class: "when", "data-since": moment }, ago(moment, now));
}

export function updateAges(parent, now) {
  for (const node of parent.querySelectorAll("[data-since]")) node.textContent = ago(node.dataset.since, now);
}
