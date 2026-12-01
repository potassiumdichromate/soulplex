/* Minds Connect: what the server reports, and the fixed words for it. The contract is docs/MINDS_CONNECT.md. */

export type MindsStatus = {
  available: boolean;
  state: "none" | "connecting" | "connected" | "reconnect" | "disconnecting";
  /** Where the twin's Mind lives: Soulplex's account, the member's own, or nowhere until they choose. */
  home: "soulplex" | "member" | "none";
  needs_permission: boolean;
  can_connect: boolean;
  can_disconnect: boolean;
  can_host: boolean;
  problem: string;
  /** The one address sign-in works on. */
  site: string;
  partner_minds_allowed: boolean;
};

/** The permission Connect needs. It is only ever changed by the member, in the Permission Center. */
export const MINDS_PERMISSION = "allow_external_minds";
export const PARTNER_PERMISSION = "allow_partner_minds";

/** Read by the Permission Center and by "Teach your twin". */
export const ENDS_CONNECTION =
  "Saving now disconnects your Hello Minds account. Your Mind is told to forget and switched off, but not deleted.";
export const ENDS_MIND = "Saving now turns Hello Minds off. Your Mind is told to forget and switched off, but not deleted.";

/**
 * Only the permissions the member changed here. A page that has been open for a while must not write back old values:
 * they may have turned one on from their phone since, and turning off Hello Minds also disconnects their account.
 */
export function changedGrants(before: Record<string, boolean>, now: Record<string, boolean>) {
  return Object.fromEntries(Object.entries(now).filter(([id, on]) => on !== !!before[id]));
}

export const CONNECTED_MESSAGE = "Connected. We're waking your Mind.";

/** Hello Minds sends the member back with one of these words. Anything else is dropped without a message. */
const RETURNED: Record<string, { text: string; tone: "ok" | "err" }> = {
  connecting: { text: CONNECTED_MESSAGE, tone: "ok" },
  denied: { text: "You didn't allow it. Nothing changed.", tone: "ok" },
  scopes: { text: "Soulplex needs all of the listed permissions. Try again and allow them all.", tone: "err" },
  in_use: { text: "That Hello Minds account is linked to another Soulplex member.", tone: "err" },
  already: { text: "Your account is already connected.", tone: "ok" },
  expired: { text: "That took too long or opened in another tab. Try again.", tone: "err" },
  failed: { text: "Hello Minds could not finish signing you in. Try again.", tone: "err" },
};

/** Take `?minds=<word>` off the address and return its message, so a reload or a bookmark can't show it twice. */
export function takeMindsReturn() {
  const url = new URL(location.href);
  const word = url.searchParams.get("minds");
  if (word === null) return null;
  url.searchParams.delete("minds");
  history.replaceState(history.state, "", url.pathname + url.search + url.hash);
  return Object.hasOwn(RETURNED, word) ? RETURNED[word] : null;
}

export const PROBLEMS: Record<string, string> = {
  awaken_failed: "No Mind could be made on your Hello Minds account, so nothing changed.",
  reconnect_needed: "Your Hello Minds sign-in ended.",
  not_told:
    "Soulplex could not reach your Mind to tell it to forget. Switch it off or delete it in your Hello Minds account.",
  withdrawn: "Your Hello Minds account was disconnected because its permission was turned off.",
};
