import { ApiError, Offline, STATIC } from "./api";

/** A page broke on someone's screen: tell our server where, and nothing else.
 *
 *  An error's message can quote a name, a chat line or a link, so it is only read here to pick one of these words. What
 *  leaves the device is that word, the kind of error, which page, the width of the screen and positions in our own
 *  scripts. The server checks it all again (backend/app/errors.py). */
const WHAT: [string, RegExp][] = [
  ["download", /dynamically imported module|importing a module script|preload CSS/i],
  ["react", /Minified React error/],
  ["dom", /removeChild|insertBefore/],
  ["null_write", /^Cannot set propert/],
  ["null_read", /^Cannot read propert|(undefined|null) is not an object|is (undefined|null)$|can't access (property|dead object)/],
  ["not_function", /is not a function/],
  ["not_iterable", /is not iterable/],
  ["not_defined", /is not defined$|^Can't find variable/],
  ["too_deep", /call stack|too much recursion/i],
  ["json", /JSON|Unexpected (token|end)/],
  ["storage", /quota/i],
];
const TYPES = ["TypeError", "ReferenceError", "RangeError", "SyntaxError", "EvalError", "URIError", "AggregateError", "NotFoundError",
  "HierarchyRequestError", "InvalidStateError", "QuotaExceededError", "SecurityError", "NotAllowedError", "NotSupportedError", "DataCloneError"];
const PAGES = ["home", "agent", "discover", "dates", "insights", "settings", "operator"];

type Frame = { file: string; line: number; col: number };

const words = (e: unknown) => String((e as Error)?.message ?? "");
export const whatBroke = (e: unknown) => WHAT.find(([, looks]) => looks.test(words(e)))?.[0] ?? "other";

/** Where it was in our own scripts. Lines from add-ons, other sites and the message itself don't match. */
function frames(e: unknown): Frame[] {
  const found: Frame[] = [];
  for (const line of String((e as Error)?.stack ?? "").split("\n")) {
    const at = /(?:^|[\s(@])(https?:\/\/[^\s/]+)\/assets\/([\w-]+\.js):(\d+):(\d+)\)?$/.exec(line.trim());
    if (at && at[1] === location.origin && found.length < 12) found.push({ file: at[2], line: +at[3], col: +at[4] });
  }
  return found;
}

const told = new Set<string>();

export function report(kind: "error" | "promise" | "screen", e: unknown) {
  try {
    if (STATIC || told.size >= 5) return;
    if (e instanceof ApiError || e instanceof Offline || (e as Error)?.name === "AbortError") return; // an answer, not a fault
    const at = frames(e);
    const what = whatBroke(e);
    if (kind !== "screen" && !at.length) return; // not from our code
    const once = what + (at[0] ? at[0].file + at[0].line + ":" + at[0].col : "");
    if (told.has(once)) return;
    told.add(once);
    const page = /^#\/?(\w+)/.exec(location.hash)?.[1] ?? "home";
    const name = (e as Error)?.name;
    void fetch("/api/page-error", {
      method: "POST",
      keepalive: true, // still sent when they leave at once
      credentials: "omit", // so not even the sign-in cookie says who it was
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        kind, what, type: TYPES.includes(name) ? name : "Error", page: PAGES.includes(page) ? page : "front", width: Math.round(innerWidth), frames: at,
        react: what === "react" ? +(/error #(\d{1,4})/.exec(words(e))?.[1] ?? 0) : 0,
      }),
    }).catch(() => {});
  } catch { /* a report must never break the page a second time */ }
}

export function watchForErrors() {
  (window as { soulplexStarted?: boolean }).soulplexStarted = true; // public/start.js can rest
  addEventListener("error", (e) => report("error", e.error));
  addEventListener("unhandledrejection", (e) => report("promise", e.reason));
}
