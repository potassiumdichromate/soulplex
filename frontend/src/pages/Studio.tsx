import {ageHint} from "../ages";
import { useEffect, useState, useRef } from "react";
import {
  Clock, Mail, ArrowLeft,
  ArrowRight,
  Check,
  X,
  Sparkles,
  ShieldCheck,
  Heart,
  Pencil,
  LockKeyhole,
  MessageCircle,
} from "lucide-react";
import { api } from "../api";
import { CityPicker } from "../CityPicker";
import { countryOf } from "../places";
import { useStore } from "../store";
import { Wisp } from "../ui";
import { TwinIntro } from "./TwinIntro";
import { EmailMe } from "./EmailMe";
import {
  changedGrants,
  ENDS_CONNECTION,
  ENDS_MIND,
  MINDS_PERMISSION,
  type MindsStatus,
} from "../minds";

type Option = { id: string; label: string; icon?: string };
type Field = {
  field_id: string;
  prompt: string;
  kind: string;
  required: boolean;
  maximum: number;
  skip: boolean;
  text_max: number;
  options: Option[];
  trigger?: string;
  icon?: string;
  group?: string;
};
type Schema = {
  fields: Field[];
  calibration: {
    id: string;
    title: string;
    prompt: string;
    options: Option[];
  }[];
  calibration_order: string[];
  unseen: { id: string; title: string; prompt: string; options: Option[] }[];
  consents: { id: string; label: string; default: boolean }[];
};
type Answer = {
  answer_version?: number;
  field_id: string;
  option_ids: string[];
  free_text: string;
  status: string;
  permission_scope?: string;
};

import "./studio.css";

const pages = [
  [
    "welcome",
    "Twin studio",
    "What would you say over coffee?",
    "Give your twin a voice and set the basics in five steps. Add your story and preferences whenever you like.",
  ],
  [
    "basics",
    "About you",
    "Let’s start with you",
    "Use your age today and the city you want to meet in. No street address needed.",
  ],
  [
    "voice",
    "Your voice",
    "How do you break the ice?",
    "Try a tone and a favourite topic. Watch the first line change.",
  ],
  [
    "story",
    "Your story",
    "What feels like you?",
    "One choice per question. Leave the rest open.",
  ],
  [
    "people",
    "Your match",
    "Who catches your eye?",
    "These answers guide matching. You can change them later.",
  ],
  [
    "reach",
    "Your search",
    "Where could you meet?",
    "Set the ages you’d consider and how far to look.",
  ],
  [
    "values",
    "Your preferences",
    "What makes it click?",
    "These are optional. Café dates are the first step in this pilot.",
  ],
  [
    "preview",
    "Your reflection",
    "Does this sound like you?",
    "Edit any answer. Choose which notes to add to your private Twin library.",
  ],
  [
    "permissions",
    "Your choices",
    "You set the boundaries",
    "Each choice is separate. You can finish with everything off.",
  ],
  ["done", "Your twin", "Your choices are saved", ""],
] as const;
const groups: string[][] = [
  [],
  ["Q01_gender"],
  ["S01", "S02"],
  [
    "A01_vibe",
    "A03_weekend",
    "A04_life",
    "H01_drinking",
    "H02_smoking",
    "H03_workout",
    "H04_diet",
  ],
  ["Q01_seeking", "Q02"],
  ["Q01_distance"],
  ["Q04", "Q05", "P01_drinking", "P02_smoking", "P03_active", "P04_diet"],
  [],
  [],
  [],
];
const prompts: Record<string, string> = {
  Q01_gender: "My gender",
  Q01_seeking: "I’d like to meet",
  Q02: "I’m looking for",
  S01: "My conversation style",
  S02: "I could talk for hours about",
  A01_vibe: "My friends call me",
  A03_weekend: "A perfect weekend",
  A04_life: "What matters most right now",
  Q04: "I value most in a partner",
  Q05: "I feel most at ease on",
  Q01_distance: "Search area",
};
const labels: Record<string, string> = {
  Q01_seeking_other: "Non-binary or self-described",
  Q01_distance_10km: "My city · close by",
  Q01_distance_nearby: "Nearby UAE cities",
  S01_other: "My own style",
  S02_other: "Another interest",
};
const titles: Record<string, string> = {
  allow_matching: "Find matches",
  allow_virtual_interactions: "Virtual dates",
  allow_shareable_facts: "Approved details on dates",
  allow_episode_memory: "Learn from dates",
  allow_external_minds: "External Minds processing",
  allow_partner_minds: "A partner’s connected Mind",
  allow_research_feedback: "Research feedback",
  notice_ack: "Privacy notice",
};
const factIds = [
  "S01",
  "S02",
  "A01_vibe",
  "A03_weekend",
  "A04_life",
  "Q04",
  "Q05",
];
const optional = [2, 3, 6];
/** The short way in: what matching needs, a voice, and the permissions. Story, preferences and notes can come later. */
const quickPath = [0, 1, 2, 4, 5, 8, 9];
const QUICK = "soulplex.quick-setup";
function storedQuick() {
  try {
    return localStorage.getItem(QUICK) === "1";
  } catch {
    return false; // storage can be blocked; the full path always works
  }
}
const shareKey = "allow_shareable_facts";
function example(style: string, topic: string) {
  const subject: Record<string, string[]> = {
    films: [
      "What’s a film you’d happily watch with someone twice?",
      "What’s the last show you loved?",
      "You get the remote. What are we watching, and can I talk through it?",
    ],
    travel: [
      "Is there a place you’d love to go back to?",
      "Where would you go next?",
      "Surprise weekend away. Are we packing hiking boots or sunglasses?",
    ],
    fitness: [
      "What’s a way of moving that always makes your day better?",
      "What sport do you enjoy most?",
      "If we teamed up for a sport, which one gives us a chance of winning?",
    ],
  };
  return (subject[topic] ?? [
    "What’s something small that’s made you smile lately?",
    "What makes a good weekend for you?",
    "Important coffee question. Are we splitting dessert or getting two?",
  ])[style === "playful" ? 2 : style === "direct" ? 1 : 0];
}
export function Studio({ onClose }: { start?: number; onClose: () => void }) {
  const { user, load, go:navigate } = useStore();
  const [resent,markSent]=useState(false);
  const [kept,markKept]=useState(false);
  const [beforeEdit, snapshot] = useState<{
    age: string;
    city: string;
    min: string;
    max: string;
    answers: Record<string, Answer>;
    scopes: Record<string, string>;
  }>();
  const [schema, setSchema] = useState<Schema | null>(null);
  const [step, setStep] = useState(0),
    [edit, setEdit] = useState(false);
  const [answers, setAnswers] = useState<Record<string, Answer>>({}),
    [saved, setSaved] = useState<Record<string, Answer>>({});
  const [grants, setGrants] = useState<Record<string, boolean>>({}),
    [initial, setInitial] = useState<Record<string, boolean>>({});
  const [scopes, setScopes] = useState<Record<string, string>>({});
  const [city, setCity] = useState(user?.city || ""),
    [age, setAge] = useState(user?.age_verified ? String(user.age) : "");
  const [min, setMin] = useState(String(user?.age_min ?? 25)),
    [max, setMax] = useState(String(user?.age_max ?? 38));
  const [linked, setLinked] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [changing, setChanging] = useState(false);
  const [preview, setPreview] = useState<string[]>([]),
    [omit, setOmit] = useState<Record<string, boolean>>({});
  const [missing, setMissing] = useState<string[]>([]),
    [confirmClose, setClose] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null),
    scroll = useRef<HTMLDivElement>(null),
    lock = useRef(false);
  const [quick, setQuickState] = useState(storedQuick);
  const setQuick = (on: boolean) => {
    setQuickState(on);
    try {
      if (on) localStorage.setItem(QUICK, "1");
      else localStorage.removeItem(QUICK);
    } catch {
      /* the choice then lasts for this visit only */
    }
  };
  const total = quick ? quickPath.length - 2 : 8;
  const position = quick ? quickPath.indexOf(step) : step;
  const before = (n: number) => (quick ? quickPath[quickPath.indexOf(n) - 1] : n - 1);
  const [id, chapter, title, hint] = pages[step];
  // Keep the action above the keyboard on browsers that shrink only the visual viewport.
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    function resize() {
      if (!dialog.current || !viewport || viewport.scale !== 1) return;
      dialog.current.style.setProperty(
        "--visible-height",
        viewport.height + "px",
      );
      dialog.current.style.setProperty(
        "--visible-top",
        viewport.offsetTop + "px",
      );
      const focused = document.activeElement;
      if (
        focused instanceof HTMLInputElement &&
        focused.type !== "checkbox" &&
        dialog.current.contains(focused)
      )
        focused.scrollIntoView({ block: "nearest" });
    }
    resize();
    viewport.addEventListener("resize", resize);
    return () => viewport.removeEventListener("resize", resize);
  }, []);
  const field = (key: string) => schema?.fields.find((f) => f.field_id === key);
  const option = (key: string) => answers[key]?.option_ids?.[0] ?? "";
  const label = (k: string, o: Option) => labels[k + "_" + o.id] ?? o.label;
  const value = (k: string) => {
    const o = field(k)?.options.find((o) => o.id === option(k));
    return o
      ? option(k) === "other" && answers[k].free_text
        ? answers[k].free_text
        : label(k, o)
      : "";
  };
  const dirty = (k: string) =>
    option(k) !== (saved[k]?.option_ids?.[0] ?? "") ||
    (answers[k]?.free_text ?? "") !== (saved[k]?.free_text ?? "");
  const settled = !changing && !edit && !!city && !!option("Q01_gender") && option("Q01_gender") !== "other";
  const selected = factIds.filter((k) => option(k) && option(k) !== "other");
  const validAge = (v: string) =>
    /^\d{2,3}$/.test(v) && Number(v) >= 18 && Number(v) <= 100;
  const invalid = groups[step].find(
    (k) =>
      (field(k)?.required && !option(k)) ||
      (option(k) === "other" &&
        k !== "Q01_seeking" &&
        !answers[k]?.free_text.trim()),
  );
  const problem =
    step === 1 && (!validAge(age) || !city)
      ? "Enter an age from 18 to 100 and choose a city."
      : step === 5 && (!validAge(min) || !validAge(max) || +max < +min)
        ? "Use ages 18–100, youngest first."
        : invalid
          ? option(invalid) === "other"
            ? "Add a few words or choose another option."
            : "Choose an answer for “" +
              (prompts[invalid] || field(invalid)?.prompt) +
              "”."
          : "";
  const run = async (task: () => Promise<void>) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await task();
    } catch (e) {
      setError(
        e instanceof TypeError
          ? "Connection lost. Your changes are still here. Please try again."
          : (e as Error).message || "Couldn’t save. Please try again.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };
  async function reflection() {
    const result = await api<{ lines: string[] }>(
      "/onboarding/preview",
      "POST",
    );
    setPreview(result.lines);
  }
  async function initialize() {
    const [s, state] = await Promise.all([
      api<Schema>("/onboarding/schema"),
      api<{
        answers: Answer[];
        age_verified: boolean;
        studio?: { step?: string };
        consents: Record<string, boolean>;
      }>("/onboarding"),
    ]);
    const a = Object.fromEntries(
      (state.answers as Answer[]).map((x) => [x.field_id, x]),
    );
    const old = state.studio?.step ?? "";
    let at = pages.findIndex((p) => p[0] === old);
    if (at < 0) at = groups.findIndex((g) => g.includes(old));
    if (at < 0)
      at =
        (
          {
            age: 1,
            mode: 1,
            habits: 3,
            ages: 5,
            partner: 6,
            facts: 7,
          } as Record<string, number>
        )[old] ?? 0;
    if (at > 1 && !state.age_verified) at = 1;
    if (at > 1 && !a.Q01_gender?.option_ids.length) at = 1;
    if (
      at > 4 &&
      (!a.Q01_seeking?.option_ids.length || !a.Q02?.option_ids.length)
    )
      at = 4;
    if (at > 5 && !a.Q01_distance?.option_ids.length) at = 5;
    if (at === 9) at = 0;
    // Someone resuming at a page the short path leaves out is adding detail, so show them everything.
    if (at === 0 || !quickPath.includes(at)) setQuick(false);
    if (at === 7) await reflection();
    const gender = user?.gender;
    const first =
      !a.Q01_gender && gender && ["woman", "man", "nonbinary"].includes(gender)
        ? {
            ...a,
            Q01_gender: {
              field_id: "Q01_gender",
              option_ids: [gender],
              free_text: "",
              status: "answered",
            },
          }
        : a;
    setSchema(s);
    setAnswers(first);
    setSaved(a);
    setStep(at);
    setInitial(state.consents || {});
    setGrants(state.consents || {});
    setScopes(
      Object.fromEntries(
        (state.answers as Answer[]).map((x) => [
          x.field_id,
          x.permission_scope || "private",
        ]),
      ),
    );
  }
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    void run(initialize);
    return () => el.close();
  }, []);
  useEffect(() => {
    if (scroll.current) scroll.current.scrollTop = 0;
    dialog.current
      ?.querySelector<HTMLElement>("h2")
      ?.focus({ preventScroll: true });
    if (step === 8)
      api<MindsStatus>("/minds/connect")
        .then((m) => setLinked(m.available && m.can_disconnect))
        .catch(() => {});
  }, [step, schema, reviewing]);
  const go = (n: number) => {
    setClose(false);
    setError("");
    setStep(n);
  };
  const end = async () => {
    await load();
    onClose();
  };
  const exit = () => {
    if (busy) return;
    if (step === 9 || !schema) {
      onClose();
      return;
    }
    if (
      step === 8 ||
      (step === 7 && reviewing) ||
      (!!invalid && option(invalid) === "other") ||
      (problem && groups[step].some(dirty)) ||
      (step === 1 && (!validAge(age) || !city)) ||
      (step === 5 && (!validAge(min) || !validAge(max) || +min > +max))
    ) {
      setClose(true);
      return;
    }
    void run(() => save(true));
  };
  async function save(exiting = false, short = quick) {
    if (step === 8) {
      await finish();
      return;
    }
    if (step === 7 && !exiting && !reviewing) {
      setReviewing(true);
      return;
    }
    if (step === 7 && !exiting) {
      const lines = preview.filter((line) => !omit[line]);
      if (lines.length)
        await api("/onboarding/preview/approve", "POST", { lines });
    }
    const n = exiting
      ? step
      : edit && step === 1 && !option("Q01_distance")
        ? 5
        : edit
          ? 7
          : short
            ? quickPath[quickPath.indexOf(step) + 1]
            : step + 1;
    const rows = Object.fromEntries(
      groups[step].filter(dirty).map((k) => [k, answers[k]]),
    );
    const result = await api<{ answers: Answer[] }>("/onboarding/page", "PUT", {
      step: pages[n][0],
      answers: rows,
      ...(step === 1 && validAge(age) ? { age: +age } : {}),
      ...((step === 1 && city) || step === 5
        ? { area: { age_min: +min, age_max: +max, city } }
        : {}),
    });
    const changed = Object.fromEntries(
      result.answers.map((a) => [a.field_id, a]),
    );
    setAnswers((a) => ({ ...a, ...changed }));
    setSaved((a) => ({ ...a, ...changed }));
    if (exiting) {
      await end();
      return;
    }
    if (n === 7) await reflection();
    setEdit(false);
    setReviewing(false);
    go(n);
  }
  async function finish() {
    const unanswered = Object.fromEntries(
      (schema?.consents ?? [])
        .filter((c) => !(c.id in initial) && c.id !== MINDS_PERMISSION)
        .map((c) => [c.id, !!grants[c.id]]),
    );
    const diff = { ...unanswered, ...changedGrants(initial, grants) };
    const facts: Record<string, { scope: string; version: number }> = {};
    for (const k of selected) {
      const scope = scopes[k] ?? "private";
      if (
        scope === (saved[k]?.permission_scope ?? "private") ||
        (scope === "shareable" && !grants[shareKey])
      )
        continue;
      facts[k] = { scope, version: saved[k].answer_version! };
    }
    const result = await api<{
      grants: Record<string, boolean>;
      answers: Answer[];
    }>("/onboarding/choices", "PUT", {
      grants: diff,
      previous: initial,
      facts,
    });
    setInitial(result.grants);
    setGrants(result.grants);
    setSaved((a) => ({
      ...a,
      ...Object.fromEntries(result.answers.map((x) => [x.field_id, x])),
    }));
    const auth = await api<{ missing: string[] }>("/twin/authorize", "POST");
    setMissing(auth.missing);
    // After the short path, "Resume" on the home screen picks up at the first page it left out.
    await api("/onboarding/state", "PUT", { step: quick ? "story" : "welcome", mode: "taps" });
    setQuick(false);
    await load();
    go(9);
  }
  function pick(k: string, o: Option) {
    const skip = field(k)?.skip && option(k) === o.id;
    setError("");
    setAnswers((prev) => ({
      ...prev,
      [k]: {
        field_id: k,
        option_ids: skip ? [] : [o.id],
        free_text: !skip && option(k) === o.id ? prev[k].free_text : "",
        status: skip ? "skipped" : "answered",
        permission_scope: "private",
      },
    }));
    setScopes((prev) => ({
      ...prev,
      [k]:
        !skip && saved[k]?.option_ids[0] === o.id
          ? saved[k]?.permission_scope || "private"
          : "private",
    }));
  }
  function question(k: string) {
    const f = field(k);
    if (!f) return null;
    const opts = f.options.filter(
      (o) =>
        k !== "Q01_distance" ||
        o.id === "city" ||
        (o.id === "uae" && countryOf(city) === "United Arab Emirates") ||
        option(k) === o.id,
    );
    return (
      <fieldset key={k} id={"studio-" + k} className="ts-field">
        <legend>{prompts[k] || f.prompt}</legend>
        <div className="ts-grid">
          {opts.map((o) => (
            <button
              key={o.id}
              type="button"
              aria-pressed={option(k) === o.id}
              onClick={() => pick(k, o)}
            >
              {option(k) === o.id ? (
                <Check size={17} />
              ) : o.icon && !["Q01_seeking", "Q01_gender"].includes(k) ? (
                <span aria-hidden="true">{o.icon}</span>
              ) : null}
              {label(k, o)}
            </button>
          ))}
        </div>
        {option(k) === "other" && k !== "Q01_seeking" && (
          <label className="ts-own">
            In your words · private
            <input
              autoFocus
              placeholder={k === "S02" ? "For example, pottery" : "A few words"}
              value={answers[k].free_text}
              maxLength={f.text_max || 80}
              onChange={(e) => {
                setError("");
                setAnswers({
                  ...answers,
                  [k]: { ...answers[k], free_text: e.target.value },
                });
              }}
            />
            <small>Leave out workplaces, addresses and social handles.</small>
          </label>
        )}
        {dirty(k) &&
          saved[k]?.permission_scope &&
          saved[k].permission_scope !== "private" && (
            <small>Changing this answer makes it private again.</small>
          )}
      </fieldset>
    );
  }
  const face = (n: number) => (
    <Wisp
      hue={user?.hue ?? 330}
      size={n}
      self
      face={user?.face}
      seed={user?.id}
    />
  );
  const line = example(option("S01"), option("S02"));
  const sample = (
    <div className="ts-sample" aria-live="polite">
      {face(45)}
      <div>
        <b>Practice line · only you</b>
        <p>“{line}”</p>
        {[option("S01"), option("S02")].includes("other") && (
          <small>
            Custom words stay private. This example uses a general prompt.
          </small>
        )}
      </div>
    </div>
  );
  const moveBack = () => {
    if (busy) return;
    if (step === 7 && reviewing) {
      setReviewing(false);
      scroll.current?.scrollTo(0, 0);
      return;
    }
    if (
      edit &&
      beforeEdit &&
      step === 5 &&
      !beforeEdit.answers.Q01_distance?.option_ids?.length
    ) {
      setEdit(false);
      go(4);
      return;
    }
    if (edit && beforeEdit) {
      setAnswers(beforeEdit.answers);
      setScopes(beforeEdit.scopes);
      setAge(beforeEdit.age);
      setCity(beforeEdit.city);
      setMin(beforeEdit.min);
      setMax(beforeEdit.max);
      setEdit(false);
      go(7);
      return;
    }
    if (step === 8 && !quick)
      void run(async () => {
        await reflection();
        setReviewing(true);
        go(7);
      });
    else go(Math.max(0, before(step)));
  };
  const sharedCount = selected.filter((k) => scopes[k] === "shareable").length;
  const notesCount = preview.filter((t) => !omit[t]).length;
  const action =
    step === 0
      ? "Quick start · 5 steps"
      : step === 7
        ? !reviewing
          ? "Choose private notes"
          : preview.some((t) => !omit[t])
            ? "Save " +
              notesCount +
              " private note" +
              (notesCount === 1 ? "" : "s")
            : "Continue without notes"
        : step === 8
          ? "Save my choices"
          : step === 9
            ? "Back to Soulplex"
            : edit
              ? "Update my reflection"
              : step === 6
                ? "See my reflection"
                : "Continue";
  return (
    <dialog
      ref={dialog}
      className="ts-dialog"
      aria-labelledby="twin-heading"
      onCancel={(e) => {
        e.preventDefault();
        exit();
      }}
    >
      <div className="ts-frame" aria-busy={busy}>
        <header className="ts-top">
          {step > 0 && step < 9 ? (
            <button
              aria-label={edit ? "Cancel edit" : "Back"}
              disabled={busy}
              onClick={moveBack}
            >
              <ArrowLeft size={20} />
            </button>
          ) : (
            <Sparkles size={20} />
          )}
          <div>
            {step === 0 || step === 9 ? (
              "soulplex"
            ) : (
              <>
                <strong>{position} / {total}</strong> · {chapter}
              </>
            )}
          </div>
          <button
            disabled={busy}
            onClick={exit}
            aria-label={
              step === 0 || step === 9
                ? "Close setup"
                : step === 8 || reviewing
                  ? "Exit"
                  : "Save and exit"
            }
          >
            {step === 0 || step === 9 ? (
              <X size={20} />
            ) : step === 8 || reviewing ? (
              "Exit"
            ) : (
              "Save and exit"
            )}
          </button>
        </header>
        {step > 0 && step < 9 && (
          <div className="ts-progress" aria-hidden="true">
            {Array.from({ length: total }, (_, i) => (
              <i className={i < position ? "lit" : ""} key={i} />
            ))}
          </div>
        )}
        <div ref={scroll} className="ts-scroll" key={id} data-page={id}>
          {!schema ? (
            <p role="status">
              {busy
                ? "Getting your questions ready…"
                : "We couldn’t load your questions."}
            </p>
          ) : (
            <>
              {step === 0 && (
                <div className="ts-orbit">
                  <i />
                  <i />
                  {face(106)}
                  <span>
                    <Heart fill="currentColor" size={21} />
                  </span>
                  <span>
                    <MessageCircle size={21} />
                  </span>
                </div>
              )}
              {step === 9 && <div className="ts-final">{face(84)}</div>}
              <h2 id="twin-heading" tabIndex={-1}>
                {reviewing ? "What should I remember?" : title}
              </h2>
              {hint && (
                <p className="ts-hint">
                  {reviewing
                    ? "Only checked lines will be added as private notes. Unticking leaves your answers and any existing notes unchanged. Manage saved notes in Twin."
                    : hint}
                </p>
              )}
              <fieldset className="ts-content" disabled={busy}>
                {step === 0 && (
                  <>
                    <div className="ts-guide">
                      {[
                        [
                          <MessageCircle />,
                          "Try a conversation",
                          "See how a different tone changes a first hello.",
                        ],
                        [
                          <Heart />,
                          "Tell me what matters",
                          "Skip optional questions and come back later.",
                        ],
                        [
                          <LockKeyhole />,
                          "Choose what I can say",
                          "Nothing in this preview sends a message.",
                        ],
                      ].map(([icon, t, h], i) => (
                        <div key={i}>
                          {icon}
                          <div>
                            <b>{t}</b>
                            <small>{h}</small>
                          </div>
                        </div>
                      ))}
                    </div>
                  </>
                )}
                {step === 1 && (
                  <>
                    <div className={"ts-area" + (settled ? " only-age" : "")}>
                      <label>
                        My age
                        <input
                          type="text"
                          inputMode="numeric"
                          placeholder="18+"
                          maxLength={3}
                          value={age}
                          onChange={(e) => {
                            setAge(e.target.value.replace(/[^0-9]/g, ""));
                            setError("");
                          }}
                        />
                      </label>
                      {settled ? null : <CityPicker
                        city={city}
                        onChange={(v) => {
                          setCity(v);
                          setError("");
                          if (
                            countryOf(v) !== "United Arab Emirates" &&
                            ["nearby", "uae"].includes(option("Q01_distance"))
                          ) {
                            setAnswers({
                              ...answers,
                              Q01_distance: {
                                field_id: "Q01_distance",
                                option_ids: [],
                                free_text: "",
                                status: "skipped",
                              },
                            });
                          }
                        }}
                      />}
                    </div>
                    {settled ? (
                      <div className="ts-settled">
                        <span><b>{city} · {value("Q01_gender")}</b><small>From your sign-up</small></span>
                        <button type="button" onClick={() => setChanging(true)}>Change</button>
                      </div>
                    ) : question("Q01_gender")}
                    <small>
                      Soulplex is for adults. Your gender guides mutual
                      matching. Profiles appear only after you both agree.
                    </small>
                  </>
                )}
                {step === 2 && (
                  <>
                    {question("S01")}
                    {question("S02")}
                    {sample}
                    <small>This is a scripted example. Nothing is sent.</small>
                  </>
                )}
                {step === 3 && groups[3].slice(0, 3).map(question)}
                {step === 4 && groups[4].map(question)}
                {step === 5 && (
                  <>
                    <div className="ts-ages">
                      {[
                        ["Youngest", min, setMin],
                        ["Oldest", max, setMax],
                      ].map(([l, v, set]) => (
                        <label key={l as string}>
                          {l as string}
                          <input
                            inputMode="numeric"
                            maxLength={3}
                            value={v as string}
                            onChange={(e) => {
                              (set as (x: string) => void)(e.target.value);
                              setError("");
                            }}
                          />
                        </label>
                      ))}
                    </div>
                    <small role="status">{ageHint(+min,+max)}</small>
                    {question("Q01_distance")}
                    <small>
                      Based on city, not GPS. A wider search needs both people
                      to opt in.
                    </small>
                  </>
                )}
                {step === 6 && groups[6].slice(0, 2).map(question)}
                {(step === 3 || step === 6) && (
                  <details className="ts-extra">
                    <summary>
                      {step === 3
                        ? "My lifestyle"
                        : "Partner lifestyle preferences"}{" "}
                      · optional
                    </summary>
                    <small>
                      {step === 3
                        ? "Used for matching. Leave any question blank."
                        : "Some choices can rule people out. Leave blank to keep things open."}
                    </small>
                    {groups[step].slice(step === 3 ? 3 : 2).map(question)}
                  </details>
                )}
                {step === 7 && !reviewing && (
                  <>
                    {sample}
                    <div className="ts-review">
                      {groups.slice(1, 7).map((keys, i) => (
                        <button
                          key={i}
                          onClick={() => {
                            snapshot({ age, city, min, max, answers, scopes });
                            setEdit(true);
                            go(i + 1);
                          }}
                          aria-label={"Edit " + pages[i + 1][1]}
                        >
                          <span>
                            <b>{pages[i + 1][1]}</b>
                            <small>
                              {[
                                i === 0
                                  ? age + " · " + city
                                  : i === 4
                                    ? min + "–" + max
                                    : "",
                                ...keys.map(value),
                              ]
                                .filter(Boolean)
                                .join(" · ") || "Add a detail"}
                            </small>
                          </span>
                          <Pencil size={16} />
                        </button>
                      ))}
                    </div>
                  </>
                )}
                {step === 7 && reviewing && (
                  <>
                    <button
                      className="ts-reset"
                      onClick={() =>
                        setOmit(
                          preview.some((t) => !omit[t])
                            ? Object.fromEntries(preview.map((t) => [t, true]))
                            : {},
                        )
                      }
                    >
                      {preview.some((t) => !omit[t])
                        ? "Clear all"
                        : "Select all"}
                    </button>
                    {preview.map((t) => (
                      <label className="ts-note" key={t}>
                        <input
                          type="checkbox"
                          checked={!omit[t]}
                          onChange={(e) =>
                            setOmit({ ...omit, [t]: !e.target.checked })
                          }
                        />
                        {t}
                      </label>
                    ))}
                  </>
                )}
                {step === 8 && (
                  <>
                    <div className="ts-notice">
                      <ShieldCheck size={21} />
                      <span>
                        Answers are stored in your account. Matching uses your
                        preferences. You control what your twin can mention on a
                        date.
                      </span>
                    </div>
                    {schema.consents.map((c) => (
                      <div key={c.id} id={"ts-" + c.id}>
                        <label className="ts-toggle">
                          <span>
                            <b>{titles[c.id] || "Optional"}</b>
                            <small>{c.label}</small>
                            {[
                              "allow_matching",
                              "allow_virtual_interactions",
                            ].includes(c.id) && <em>Needed for dates</em>}
                          </span>
                          <input
                            type="checkbox"
                            role="switch"
                            aria-label={titles[c.id]}
                            checked={!!grants[c.id]}
                            onChange={(e) =>
                              setGrants({ ...grants, [c.id]: e.target.checked })
                            }
                          />
                        </label>
                        {c.id === shareKey && grants[shareKey] && (
                          <div className="ts-mention" id="ts-mention">
                            <h3>What can I mention?</h3>
                            <small>
                              “On dates” lets others find it in search and your twin say it. “Twin only” guides your
                              twin, who never says it. This also covers details you approved in My twin.
                            </small>
                            {selected.length > 0 && sharedCount < selected.length && (
                              <button type="button" className="ts-all" onClick={() => setScopes({ ...scopes, ...Object.fromEntries(selected.map((k) => [k, "shareable"])) })}>
                                {selected.length === 1 ? "Let my twin mention this" : `Let my twin mention all ${selected.length}`}
                              </button>
                            )}
                            {!selected.length && <p>Nothing to choose yet. You can add your own words in My twin.</p>}
                            {selected.map((k) => (
                              <label className="ts-scope" key={k}>
                                <span>
                                  {value(k)}
                                  <small>{prompts[k]}</small>
                                </span>
                                <select value={scopes[k] || "private"} onChange={(e) => setScopes({ ...scopes, [k]: e.target.value })}>
                                  <option value="private">Private</option>
                                  <option value="twin">Twin only</option>
                                  <option value="shareable">On dates</option>
                                </select>
                              </label>
                            ))}
                          </div>
                        )}
                        {c.id === MINDS_PERMISSION &&
                          initial[c.id] &&
                          !grants[c.id] && (
                            <p role="alert">
                              {linked ? ENDS_CONNECTION : ENDS_MIND}
                            </p>
                          )}
                      </div>
                    ))}
                  </>
                )}
                {step === 9 && user && (
                  <>
                    <TwinIntro style={option("S01")} line={line} onTone={() => go(2)} onTopics={() => {
                      // straight to the choices, with the switch that opens them
                      go(8);
                      setTimeout(() => (document.getElementById("ts-mention") ?? document.getElementById("ts-" + shareKey))?.scrollIntoView({ block: "center" }), 60);
                    }} />
                    <h3>{missing.length ? "Your twin is almost ready" : "Ready to meet other twins"}</h3>
                    <div className="ts-checklist">
                      <div><Check size={18}/><span>Answers saved<small>Add or change them any time in My twin.</small></span></div>
                      <div>
                        {!missing.includes("face") || kept ? <Check size={18}/> : <Pencil size={17}/>}
                        <span>{missing.includes("face") && !kept ? "Choose your look" : "Appearance chosen"}
                          {missing.includes("face") && !kept && <>
                            <small>Keep this illustration or create your own. No photo needed.</small>
                            <div className="ts-ready-actions">
                              {user.face?.kind==="illustrated" && <button className="ts-keep" onClick={()=>void run(async()=>{
                                await api("/face","PUT",{kind:"illustrated",spec:user.face?.kind==="illustrated"?user.face.spec:{}});
                                await load();
                                markKept(true);
                                const status=await api<{missing:string[]}>("/twin/authorize","POST");
                                setMissing(status.missing);
                              })}>Keep this look</button>}
                              <button onClick={()=>{onClose();navigate("agent","face")}}>Customise</button>
                            </div>
                          </>}
                        </span>
                      </div>
                      <div>{user.email_verified?<Check size={18}/>:<Mail size={17}/>}
                        <span>{user.email_verified?"Email verified":"Verify your email"}
                        {!user.email_verified && <><small role="status">{resent?"Link requested. Check your inbox and spam folder.":"Open the link in your inbox."}</small>
                        <button disabled={resent} onClick={()=>void run(async()=>{
                          await api("/auth/resend-verification","POST");markSent(true);
                        })}>{resent?"Requested":"Resend link"}</button></>}
                        </span>
                      </div>
                      <div>{user.dates_allowed?<Check size={18}/>:<ShieldCheck size={17}/>}
                        <span>{user.dates_allowed?"Matching and dates allowed":"Virtual dates are off"}
                        <small>{user.discovery?"Discovery is on.":"Discovery is off. It can turn on after email verification and choosing a face."} You control dating permissions.</small>
                        <button onClick={()=>go(8)}>{user.dates_allowed?"Review permissions":"Allow dates"}</button></span>
                      </div>
                      {!user.studio?.email_updates && <div><Mail size={17}/>
                        <span>Hear about invitations
                          <small>Invitations and replies can come when you're away. We never put names or dating in the subject.</small>
                          <EmailMe label="Email me when something happens" /></span>
                      </div>}
                      <div>{user.verified?<Check size={18}/>:<Clock size={17}/>}
                        <span>{user.verified?"Pilot approved":"Waiting for pilot approval"}
                          {!user.verified && <small>The team reviews each account before dates. No action needed here.</small>}
                        </span>
                      </div>
                    </div>
                  </>
                )}
              </fieldset>
            </>
          )}
        </div>
        <footer className="ts-foot">
          {error && <div role="alert">{error}</div>}
          {confirmClose ? (
            <>
              <p>
                Leave this screen? Earlier saved steps stay in your account.
                Unsaved choices on this screen will be lost.
              </p>
              <div className="ts-buttons">
                <button onClick={() => setClose(false)}>Stay</button>
                <button
                  className="ts-next"
                  disabled={busy}
                  onClick={() => run(end)}
                >
                  Leave without saving
                </button>
              </div>
            </>
          ) : !schema ? (
            <button
              className="ts-next"
              disabled={busy}
              onClick={() => run(initialize)}
            >
              {busy ? "Loading…" : "Try again"}
            </button>
          ) : (
            <>
              {optional.includes(step) && (
                <small>Optional · Tap a choice again to clear it.</small>
              )}
              {step === 8 && (
                <small>
                  {grants[shareKey]
                    ? sharedCount +
                      " studio detail" +
                      (sharedCount === 1 ? "" : "s") +
                      " allowed on dates"
                    : "Date sharing off"}{" "}
                  · {grants.allow_matching ? "Matching on" : "Matching off"}
                </small>
              )}
              <div className={"ts-buttons" + (step === 0 ? " ts-start" : "")}>
                <button
                  className="ts-next"
                  disabled={busy}
                  onClick={() => {
                    if (problem) {
                      setError(problem);
                      if (invalid) {
                        const f = document.getElementById("studio-" + invalid);
                        f?.closest("details")?.setAttribute("open", "");
                        f?.scrollIntoView({ block: "nearest" });
                      }
                      return;
                    }
                    if (step === 9) {
                      onClose();
                      return;
                    }
                    if (step === 0) setQuick(true);
                    void run(() => save(false, step === 0 || quick));
                  }}
                >
                  {busy
                    ? "Saving…"
                    : optional.includes(step) &&
                        !groups[step].some(option) &&
                        !edit
                      ? "Skip for now"
                      : action}
                  {step >= 8 ? <Check size={18} /> : <ArrowRight size={18} />}
                </button>
                {step === 0 && (
                  <button
                    className="ts-full"
                    disabled={busy}
                    onClick={() => {
                      setQuick(false);
                      void run(() => save(false, false));
                    }}
                  >
                    Answer everything · 8 steps
                  </button>
                )}
              </div>
            </>
          )}
        </footer>
      </div>
    </dialog>
  );
}
/** One optional question. Several triggers share one card, so a screen never stacks them. */
export function CoachCard({ trigger }: { trigger: string }) {
  const { perform } = useStore();
  const [field, setField] = useState<Field | null>(null);
  const [hidden, setHidden] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    api<Schema>("/onboarding/schema")
      .then(async (s) => {
        const state = await api<{ answers: Answer[] }>("/onboarding");
        const answered = new Set(state.answers.map((a) => a.field_id));
        const nextField = trigger.split(" ").map((t) => s.fields.find((f) =>
          !answered.has(f.field_id) && (t === "agent" ? f.field_id.startsWith("S0") : f.trigger === t),
        )).find(Boolean);
        setField(nextField ?? null);
      })
      .catch(() => setField(null));
  }, [trigger, tick]);
  if (!field || hidden) return null;
  return (
    <section className="glass card coach-card">
      <p className="eyebrow">One more detail · optional</p>
      <h3 aria-level={2}>{field.prompt}</h3>
      <div className="w-chips">
        {field.options.map((o) => (
          <button
            key={o.id}
            type="button"
            onClick={() =>
              perform(async () => {
                await api("/onboarding/answers/" + field.field_id, "PUT", {
                  option_ids: [o.id],
                  status: "answered",
                });
                setHidden(false);
                setTick((n) => n + 1);
              })
            }
          >
            {o.label}
          </button>
        ))}
      </div>
      <button
        className="link"
        onClick={() =>
          perform(async () => {
            await api("/onboarding/answers/" + field.field_id, "PUT", {
              option_ids: [],
              status: "skipped",
            });
            setHidden(true);
          })
        }
      >
        Skip for now
      </button>
    </section>
  );
}
