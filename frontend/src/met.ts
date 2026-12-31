import type { Experience } from "./api";

/** Both people said yes, but this one hasn't tapped "See who it is" yet. Until then the date keeps showing the twin,
 *  everywhere in the app, so a title, a list or a notice never gives the person away first. */
const here = new Set<string>();
const key = (id: string) => "soulplex-met-" + id;

export function hasMet(id: string) {
  if (here.has(id)) return true;
  try { return !!localStorage.getItem(key(id)); } catch { return false; }
}

export function markMet(id: string) {
  here.add(id);
  try { localStorage.setItem(key(id), "1"); } catch { /* private browsing: remembered until the page closes */ }
}

export const isRevealed = (s: Experience) => !!(s.revealed ?? s.mutual);
export const toMeet = (s: Experience) => isRevealed(s) && s.chat !== "open" && s.chat !== "closed" && !hasMet(s.id);

export function veil(s: Experience): Experience {
  if (!toMeet(s) || s.partner.anonymous) return s;
  const { id, hue, city, intent, synthetic, twin } = s.partner;
  const alias = s.partner.alias || "The other twin";
  return {
    ...s,
    other: { ...s.other, contribution: "", noted: !!s.other.contribution },
    partner: { id, hue, city, intent, synthetic, alias, name: alias, anonymous: true, face: twin as Experience["partner"]["face"] },
    output: { ...s.output, dialogue: s.output?.dialogue?.map((l) => (l.speaker_id === id ? { ...l, speaker: alias } : l)) },
  };
}
