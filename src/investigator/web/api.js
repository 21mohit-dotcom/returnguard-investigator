// Talks to the API with the reviewer's key. The key stays in this tab and goes when it is closed.

const KEY = "reviewer-key";

export const hasKey = () => sessionStorage.getItem(KEY) !== null;
export const setKey = (key) => sessionStorage.setItem(KEY, key);
export const forgetKey = () => sessionStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}) {
  let reply;
  try {
    reply = await fetch(path, {
      ...options,
      headers: { "X-Reviewer-Key": sessionStorage.getItem(KEY) ?? "", ...options.headers },
    });
  } catch {
    throw new ApiError(0, "The API is not answering. Is it running?");
  }
  const body = await reply.json().catch(() => ({}));
  if (reply.ok) return body;
  const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join(". ") : body.detail;
  throw new ApiError(reply.status, detail ?? `The API answered with error ${reply.status}.`);
}

export const get = (path) => request(path);
export const post = (path, body = {}) =>
  request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
