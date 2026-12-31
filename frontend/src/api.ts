export let csrf = "";
export function setCsrf(value: string) {
  csrf = value;
}
export const STATIC = import.meta.env.VITE_STATIC === "1";

export async function api<T = any>(path: string, method = "GET", data?: unknown): Promise<T> {
  if (STATIC) {
    const { handle } = await import("./mock/server");
    await new Promise((r) => setTimeout(r, 90 + Math.random() * 120));
    return handle(path, method, data) as T;
  }
  const response = await fetch("/api" + path, {
    method,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(method !== "GET" ? { "X-CSRF-Token": csrf } : {}),
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  }).catch(() => {
    throw new Offline("You seem to be offline. Check your connection and try again.");
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    // The session ended (expired, or closed on another device). The store takes them back to sign-in.
    const signedOut = response.status === 401 && result.detail === SIGNED_OUT;
    if (signedOut) dispatchEvent(new Event("soulplex-signed-out"));
    throw new ApiError(
      typeof result.detail === "string"
        ? result.detail
        : response.status >= 500
          ? "Soulplex is having trouble right now. Please try again in a moment."
          : "Please check the form and try again.",
      response.status,
      signedOut,
    );
  }
  return result;
}

const SIGNED_OUT = "Please sign in.";
/** Nothing answered. A TypeError, because Twin Studio tells a lost connection from a refused answer by the type. */
export class Offline extends TypeError {}
/** The server answered, and said no. */
export class ApiError extends Error {
  constructor(message: string, public status: number, public signedOut = false) {
    super(message);
  }
}

import type { FaceView } from "./faces";
import type { About } from "./about";
export type { FaceView };

export type User = {
  id: string;
  hue: number;
  face: FaceView;
  about: About;
  about_complete: number;
  auto_accept: boolean;
  public_dates?: boolean;
  /** The code name others see until both share. */
  alias?: string;
  name: string;
  email: string;
  age: number;
  city: string;
  gender: string;
  seeking: string[];
  age_min: number;
  age_max: number;
  intent: string;
  contact: string;
  discovery: boolean;
  verified: boolean;
  email_verified: boolean;
  photo_uploads?: boolean;
  age_verified?: boolean;
  /** The starter questions are answered (the deeper lifestyle profile also counts). */
  studio?: {step?:string; voice_adjustment?: string; email_updates?: boolean};
  starter_done?: boolean;
  /** Matching and virtual dates are both allowed: without them the server refuses every date. */
  dates_allowed?: boolean;
  sharing_allowed?: boolean;
  twin_face?: FaceView;
  synthetic: boolean;
  role: string;
  memory_version: number;
};
export type Memory = {
  id: string;
  category: string;
  content: string;
  source_quote: string;
  source_id: string;
  status: string;
  visibility: string;
  /** Marked for dates, but it could identify the owner, so it is held back until reworded. */
  held?: boolean;
  /** The owner said "That's me" to this exact wording. */
  confirmed?: boolean;
  version: number;
  updated: number;
};
/**
 * Another member as you see them. Before both owners share (`anonymous: true`) this is an illustrated twin:
 * `name` is its alias ("Twin Cedar"), and there is no age, gender, real photo or About. After both share
 * (`anonymous: false`) it is the limited profile: real name, age, city, intention, public About and photo.
 */
export type Partner = {
  id: string;
  anonymous?: boolean;
  alias?: string;
  hue: number;
  face: FaceView;
  name: string;
  city: string;
  intent: string;
  synthetic: boolean;
  age?: number;
  about?: About;
  gender?: string;
  /** After the reveal: the illustrated twin this member met first. */
  twin?: FaceView;
};
/** A Discover or search card: always an anonymous twin. */
export type Candidate = Partner & {
  preview: string[];
  traits: number;
  common: string[];
  reason: string;
  outside?: string[];
};
/** A part of life the twins talked about, in words. There is no number. */
export type Dimension = { name: string; note: string; known: boolean };
/** The owner's recap of a date, in words only. */
export type Assessment = {
  summary?: string;
  confidence?: "low" | "medium" | "high";
  method?: string;
  dimensions?: Dimension[];
  shared: string[];
  explore?: string[];
  differ?: string[];
  perspective?: {
    learned_about_partner: string[];
    noticed_about_you: string[];
    growth: string;
  } | null;
};
/** "none": no chat yet. "ready": profiles shown, nobody chose. "waiting": one chose. "open": both chose. "closed": for good. */
export type ChatState = "none" | "ready" | "waiting" | "open" | "closed";
export type DirectMessage = { id: string; mine: boolean; text: string; created: number };
export type Line = { speaker_id: string; speaker: string; text: string; fact_ids: string[]; stage?: number; mood?: string };
/** An anonymous twin on the island: never a real name, photo or gender. */
export type LiveAgent = { name: string; hue: number; face?: FaceView | null };
/** A date happening right now somewhere on the islands (conversations are never included). */
export type LiveDate = {
  id: string;
  type: string;
  spot: number | null; // null: waiting for a free spot
  status: string;
  started: number;
  step: number;
  mine: boolean;
  public?: boolean; // both members let visitors watch where the date is up to (never the conversation)
  /** Display-only island activity. It sits under real dates and is not an account. */
  ambient?: boolean;
  a: LiveAgent;
  b: LiveAgent;
};
/** A date anyone may watch (GET /public/dates/:id): the twins and where it is up to. What they say stays private. */
export type PublicDate = {
  id: string;
  type: string;
  status: string;
  a: LiveAgent;
  b: LiveAgent;
  lines: never[];
  private?: boolean;
};
export type IslandActivity = {
  agents: number;
  active: number;
  today: number;
  by_type: Record<string, number>;
  live: LiveDate[];
  simulated: boolean;
};

export type Experience = {
  id: string;
  venue: string;
  spot?: number;
  status: string;
  incoming: boolean;
  waived: boolean;
  /** A correction made the recap out of date (same as `outdated`). */
  stale: boolean;
  outdated?: boolean;
  /** A café date: only these can lead to an introduction. */
  introducible?: boolean;
  created: number;
  partner: Partner;
  output: {
    dialogue?: Line[];
    question?: string;
    summary?: string;
    evidence?: { id: string; owner_id: string; content: string }[];
    assessment?: Assessment;
  };
  model: string;
  error: string;
  /** Lines the twins have finished, of 8, while a date runs. */
  progress?: number;
  /** Which line of the dialogue stood out, if one did. */
  moment?: number | null;
  tokens: number;
  mine: {
    reviewed: boolean;
    contribution: string;
    decision: string;
    next_step: string;
    feedback: Record<string, unknown>;
    chat?: boolean;
  };
  /** Their decision stays "pending" until you've made yours. `chat` shows only after the reveal. */
  /** `noted`: they left a note, which shows once "See who it is" is tapped */
  other: { contribution: string; decision: string; next_step: string; chat?: boolean; noted?: boolean };
  /** Both shared their limited profiles and nobody has withdrawn since. */
  revealed?: boolean;
  /** Older name for `revealed`. */
  mutual: boolean;
  chat?: ChatState;
  /** Step one can still be taken now. */
  can_connect?: boolean;
  click?: {
    title: string;
    note: string;
    shared: { yours: string; theirs: string; words: string[] }[];
    differences: { yours: string; theirs: string }[];
    moments: string[];
  } | null;
  mind_ready?: boolean;
};
export type Insights = {
  knowledge: number;
  coverage: Record<string, number>;
  traits: { approved: number; shareable: number };
  dates: { id: string; partner: string; hue: number; face?: FaceView; partner_id?: string; venue: string; created: number; stale: boolean }[];
  /** The parts of life the twins covered, in words. */
  discussed: string[];
  strengths: string[];
  shared_themes: [string, number][];
  explore: string[];
  growth: string[];
  learned: { id?: string; partner: string; text: string }[];
  best_venue?: string | null;
  funnel: { dates: number; accepted: number; mutual: number };
  feedback: { responses: number; represented_accurately: number };
};

export const CATEGORIES: { id: string; label: string; hint: string; icon: string }[] = [
  { id: "values", label: "Values", hint: "What matters most to you in a partner", icon: "◆" },
  { id: "lifestyle", label: "Lifestyle", hint: "Your ordinary week, weekends, routines", icon: "☀" },
  { id: "communication", label: "Communication", hint: "How you talk, disagree and make up", icon: "❝" },
  { id: "future", label: "Future", hint: "Where you see the next few years going", icon: "➶" },
  { id: "interests", label: "Interests", hint: "What you love doing or learning", icon: "✦" },
  { id: "backstory", label: "Backstory", hint: "A chapter that shaped you", icon: "❋" },
  { id: "boundaries", label: "Boundaries", hint: "Pace, time and what to respect", icon: "◎" },
];

import { DATE_TYPES, type DateType } from "./dateTypes";

/** Every kind of date, keyed by id (legacy name kept: older code calls these venues). */
export const VENUES: Record<string, DateType> = DATE_TYPES;
export const PLACE_NAME: Record<string, string> = {
  cafe: "Slow Sunday Café",
  bookshop: "The Little Bookshop",
  garden: "Common Ground Garden",
  park: "Island Park Loop",
  market: "Night Market",
  pavilion: "Art Pavilion",
  pier: "Lantern Pier",
};
export const MODE_LABEL: Record<string, string> = { sit: "Sit down", stand: "Stand & talk", walk: "Walk together" };

export const DIM_LABEL: Record<string, string> = {
  values: "Values",
  lifestyle: "Lifestyle",
  communication: "Communication",
  future: "Future",
  interests: "Interests",
};
