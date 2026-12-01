import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Check, X, Sparkles, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { CityPicker } from "../CityPicker";
import { countryOf } from "../places";
import { useStore } from "../store";
import { Wisp } from "../ui";
import { changedGrants, ENDS_CONNECTION, ENDS_MIND, MINDS_PERMISSION, PARTNER_PERMISSION, type MindsStatus } from "../minds";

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
  calibration: { id: string; title: string; prompt: string; options: Option[] }[];
  calibration_order: string[];
  unseen: { id: string; title: string; prompt: string; options: Option[] }[];
  consents: { id: string; label: string; default: boolean }[];
};
type Answer = { field_id: string; option_ids: string[]; free_text: string; status: string; permission_scope?: string };

const STEPS = ["welcome", "age", "Q01_gender", "A01_vibe", "S02", "A03_weekend", "A04_life", "habits", "S01", "Q01_seeking", "ages", "Q01_distance", "Q02", "partner", "Q04", "Q05", "preview", "facts", "permissions", "ready"] as const;
const GROUPS: Record<string, string[]> = {
  habits: ["H01_drinking", "H02_smoking", "H03_workout", "H04_diet"],
  partner: ["P01_drinking", "P02_smoking", "P03_active", "P04_diet"],
};
const ABOUT = new Set(["Q01_gender", "A01_vibe", "S02", "A03_weekend", "A04_life", "habits", "S01"]);
const LOOKING = new Set(["Q01_seeking", "ages", "Q01_distance", "Q02", "partner", "Q04", "Q05"]);

/* The twin talks; the person taps. Titles are what the twin says, hints are the small print. */
const COPY: Record<string, { title: string; hint: string }> = {
  welcome: { title: "Hey, I'm your twin 👋", hint: "I'll go on the first dates for you, so I'd love to get to know you a little. Every question has four answers: just tap one. Takes about two minutes." },
  age: { title: "Quick thing first", hint: "Soulplex is for adults. Everything you tell me stays private until you choose to share it, and you can skip anything." },
  Q01_gender: { title: "Let's start with you. I am a…", hint: "This only helps me find people who'd like to meet you too." },
  A01_vibe: { title: "How would your friends describe you?", hint: "Just pick the closest one." },
  S02: { title: "What are you into most?", hint: "The thing you could talk about for hours." },
  A03_weekend: { title: "Your perfect weekend looks like…", hint: "Just pick the one that sounds most like you." },
  A04_life: { title: "What matters most to you right now?", hint: "No wrong answer." },
  habits: { title: "A few quick lifestyle bits", hint: "Tap what fits. Skip anything you'd rather not say." },
  S01: { title: "When you're chatting with someone new, you're usually…", hint: "So I can sound like you on dates." },
  Q01_seeking: { title: "Now, who would you like to meet?", hint: "You can change this any time." },
  ages: { title: "What age range feels right?", hint: "You can change this any time." },
  Q01_distance: { title: "How far should I look?", hint: "Other cities only if you both say yes." },
  Q02: { title: "What are you hoping to find?", hint: "No wrong answer here." },
  partner: { title: "Any preferences about their lifestyle?", hint: "\u201cDoesn't matter\u201d keeps things open. I'll only rule people out on what you pick here." },
  Q04: { title: "What matters most in a partner?", hint: "Pick the one that matters most." },
  Q05: { title: "Where would you feel most yourself on a first date?", hint: "I'll start our dates there." },
  preview: { title: "Here's you, in a nutshell", hint: "This is just what you picked, not a personality test. Untick anything that doesn't sound right." },
  facts: { title: "Who gets to see what?", hint: "Everything starts private. Make something shareable only if you want me to mention it on dates." },
  permissions: { title: "What I'm allowed to do", hint: "Every switch starts off. Turn on only what you're comfortable with." },
  ready: { title: "That's it, we're ready! 🎉", hint: "You can answer a few more quick questions any time from the Twin tab." },
  H01_drinking: { title: "Drinking", hint: "" }, H02_smoking: { title: "Smoking", hint: "" }, H03_workout: { title: "Working out", hint: "" }, H04_diet: { title: "Food", hint: "" },
  P01_drinking: { title: "Their drinking", hint: "" }, P02_smoking: { title: "Their smoking", hint: "" }, P03_active: { title: "Their activity", hint: "" }, P04_diet: { title: "Their food", hint: "" },
  Q03: { title: "Definite nos", hint: "" },
};

function fieldOf(schema: Schema | null, id: string) {
  return schema?.fields.find((f) => f.field_id === id);
}

export function Studio({ onClose }: { start?: number; onClose: () => void }) {
  const { user, perform, busy, load } = useStore();
  const [schema, setSchema] = useState<Schema | null>(null);
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const mode = "taps";
  const [note, setNote] = useState("");
  // "Other" was tapped on this question: show a small box for their own words
  const [other, setOther] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [ageMin, setAgeMin] = useState(user?.age_min ?? 25);
  const [ageMax, setAgeMax] = useState(user?.age_max ?? 40);
  const [city, setCity] = useState(user?.city || "");
  // sign-up stores a placeholder age; start empty unless they've already confirmed it here
  const [myAge, setMyAge] = useState(user?.age_verified && user?.age ? String(user.age) : "");
  const [preview, setPreview] = useState<string[]>([]);
  const [keep, setKeep] = useState<Record<string, boolean>>({});
  const [grants, setGrants] = useState<Record<string, boolean>>({});
  // the permissions as the server had them when this opened
  const [saved, setSaved] = useState<Record<string, boolean>>({});
  const [linked, setLinked] = useState(false);
  const [ready, setReady] = useState("");
  const [fidelity, setFidelity] = useState("");

  useEffect(() => {
    perform(async () => {
      const [s, state] = await Promise.all([api<Schema>("/onboarding/schema"), api<any>("/onboarding")]);
      setSchema(s);
      const map: Record<string, Answer> = {};
      for (const a of state.answers as Answer[]) map[a.field_id] = a;
      setAnswers(map);
      setGrants(state.consents || {});
      setSaved(state.consents || {});
      if (state.fidelity?.label) setFidelity(state.fidelity.label);
      const resume = STEPS.indexOf(state.studio?.step);
      if (resume > 0) setStep(resume);
    });
  }, []);

  const id = STEPS[step];
  const field = fieldOf(schema, id);
  const selected = answers[id]?.option_ids ?? [];
  // twins only travel between cities inside the UAE so far: don't offer a reach that can't work
  const options = (field?.options ?? []).filter((o) => id !== "Q01_distance" || !["uae", "nearby"].includes(o.id) || countryOf(city) === "United Arab Emirates");

  const saveAnswer = (fieldId: string, optionIds: string[], status = "answered", free = note) =>
    perform(async () => {
      const row = await api<Answer>("/onboarding/answers/" + fieldId, "PUT", {
        option_ids: optionIds,
        free_text: free,
        status,
        mode,
      });
      setAnswers((prev) => ({ ...prev, [fieldId]: row }));
      setNote("");
      setOther(null);
    });

  const exit = () =>
    perform(async () => {
      await api("/onboarding/state", "PUT", { step: id, mode });
      await load();
      onClose();
    }, "Saved. You can resume this step.");

  const next = () => { setOther(null); setNote(""); setStep((n) => Math.min(STEPS.length - 1, n + 1)); };
  const back = () => { setOther(null); setNote(""); setStep((n) => Math.max(0, n - 1)); };

  const loadPreview = () =>
    perform(async () => {
      const body = await api<{ lines: string[] }>("/onboarding/preview", "POST");
      setPreview(body.lines);
      setKeep(Object.fromEntries(body.lines.map((line) => [line, true])));
      await api("/onboarding/state", "PUT", { step: "preview", mode });
    });

  useEffect(() => {
    if (id === "preview" && !preview.length) loadPreview();
    // fresh each time the permissions come up: the account may have been connected since this opened
    if (id === "permissions") api<MindsStatus>("/minds/connect").then((m) => setLinked(m.available && m.can_disconnect)).catch(() => {});
  }, [id]);


  const finishPermissions = () =>
    perform(async () => {
      // Every choice shown here that was never answered is answered now, also the ones left off. Anything answered
      // before is sent only if it was changed here. Hello Minds is sent only if it was touched: an unanswered "no"
      // from an old page must not end what they set up on their phone.
      const unanswered = Object.fromEntries(
        (schema?.consents ?? [])
          .filter((c) => !(c.id in saved) && c.id !== MINDS_PERMISSION && c.id !== PARTNER_PERMISSION)
          .map((c) => [c.id, !!grants[c.id]]),
      );
      await api("/privacy/permissions", "PUT", { grants: { ...unanswered, ...changedGrants(saved, grants) } });
      setSaved({ ...saved, ...grants });
      const auth = await api<{ readiness: string; fidelity: { label: string } }>("/twin/authorize", "POST");
      setReady(auth.readiness);
      setFidelity(auth.fidelity.label);
      await load();
      next();
    });

  const progress = Math.round((step / (STEPS.length - 1)) * 100);
  const copy = COPY[id] ?? COPY.welcome;
  const aboutSteps = STEPS.filter((x) => ABOUT.has(x));
  const lookSteps = STEPS.filter((x) => LOOKING.has(x));
  const section = ABOUT.has(id)
    ? `About you · ${aboutSteps.indexOf(id as any) + 1} of ${aboutSteps.length}`
    : LOOKING.has(id)
      ? `Who you're looking for · ${lookSteps.indexOf(id as any) + 1} of ${lookSteps.length}`
      : ["facts", "permissions"].includes(id) ? "Your privacy" : "Your twin";
  const group = GROUPS[id];
  const pickInGroup = (f: Field, o: Option) => {
    const same = answers[f.field_id]?.option_ids?.[0] === o.id && answers[f.field_id]?.status === "answered";
    const free = !same && o.id === "other" ? (notes[f.field_id] ?? answers[f.field_id]?.free_text ?? "") : "";
    setAnswers((prev) => ({ ...prev, [f.field_id]: { field_id: f.field_id, option_ids: same ? [] : [o.id], free_text: free, status: same ? "skipped" : "answered" } }));
    saveAnswer(f.field_id, same ? [] : [o.id], same ? "skipped" : "answered", free);
  };
  const saveGroupNote = (f: Field) => {
    const text = (notes[f.field_id] ?? "").trim();
    if (answers[f.field_id]?.option_ids?.[0] === "other" && text !== (answers[f.field_id]?.free_text ?? "")) saveAnswer(f.field_id, ["other"], "answered", text);
  };

  return (
    <div className="wizard-backdrop">
      <div className="wizard studio-flow glass" role="dialog" aria-modal="true" aria-label="Teach your twin">
        <header className="studio-top">
          <button className="icon-btn" aria-label="Back" onClick={back} disabled={step === 0}>
            <ArrowLeft size={18} />
          </button>
          <div className="studio-meter" aria-hidden="true"><i style={{ width: progress + "%" }} /></div>
          <button className="link" onClick={exit}>Save and exit</button>
          <button className="icon-btn" aria-label="Close setup" onClick={exit}><X size={18} /></button>
        </header>
        <div className="w-body studio-body">
          <div className="studio-say">
            <Wisp hue={user?.hue ?? 330} size={54} self face={user?.face} seed={user?.id} />
            <div className="studio-bubble">
              <p className="eyebrow">{section}</p>
              <h2>{copy.title}</h2>
              {copy.hint && <p className="hint">{copy.hint}</p>}
            </div>
          </div>

          {id === "welcome" && (
            <button className="btn primary" onClick={next}>Let's go <ArrowRight size={16} /></button>
          )}
          {id === "age" && (
            <div className="studio-note">
              <ShieldCheck size={18} />
              <p>I only share what you allow, one thing at a time. Skipped questions just stay unknown.</p>
              <label className="studio-age">
                How old are you?
                <input type="number" min={18} max={100} inputMode="numeric" placeholder="Your age" value={myAge} onChange={(e) => setMyAge(e.target.value)} />
              </label>
              {myAge !== "" && +myAge < 18 && <p className="hint">Soulplex is for adults (18 and over).</p>}
              <button className="btn primary" disabled={busy || !(+myAge >= 18 && +myAge <= 100)} onClick={() => perform(async () => { await api("/onboarding/age", "POST", { adult: true, age: Math.round(+myAge) }); next(); })}>
                Continue <ArrowRight size={16} />
              </button>
            </div>
          )}
          {group && schema && (
            <div className="studio-groups">
              {group.map((fid) => fieldOf(schema, fid)).filter(Boolean).map((f) => (
                <div key={f!.field_id} className="studio-group">
                  <span className="studio-group-label">{f!.icon} {f!.prompt}</span>
                  <div className="w-chips">
                    {f!.options.map((o) => {
                      const on = answers[f!.field_id]?.status === "answered" && answers[f!.field_id]?.option_ids?.[0] === o.id;
                      return (
                        <button key={o.id} type="button" className={on ? "on" : ""} aria-pressed={on} onClick={() => pickInGroup(f!, o)}>{o.label}</button>
                      );
                    })}
                  </div>
                  {answers[f!.field_id]?.status === "answered" && answers[f!.field_id]?.option_ids?.[0] === "other" && (
                    <input className="studio-other" type="text" maxLength={f!.text_max || 80} placeholder="In your own words (optional)"
                      value={notes[f!.field_id] ?? answers[f!.field_id]?.free_text ?? ""}
                      onChange={(e) => setNotes({ ...notes, [f!.field_id]: e.target.value })} onBlur={() => saveGroupNote(f!)} />
                  )}
                </div>
              ))}
              <div className="btn-row">
                <button className="btn primary" disabled={busy} onClick={() => { group.forEach((fid) => { const f = fieldOf(schema, fid); if (f) saveGroupNote(f); }); next(); }}>Continue <ArrowRight size={16} /></button>
              </div>
            </div>
          )}
          {id === "ages" && (
            <div className="studio-ages">
              <label>From {ageMin}<input type="range" min={18} max={100} value={ageMin} onChange={(e) => setAgeMin(Math.min(+e.target.value, ageMax))} /></label>
              <label>To {ageMax}<input type="range" min={18} max={100} value={ageMax} onChange={(e) => setAgeMax(Math.max(+e.target.value, ageMin))} /></label>
              <CityPicker city={city} onChange={setCity} />
              <button className="btn primary" disabled={busy || !city} onClick={() => perform(async () => {
                await api("/onboarding/range", "PUT", { age_min: ageMin, age_max: ageMax, city });
                await load();
                next();
              })}>Continue</button>
            </div>
          )}
          {field && id !== "ages" && !group && (
            <>
              <div className="w-chips big four">
                {options.map((o) => {
                  const on = other !== null ? o.id === "other" : selected.includes(o.id);
                  return (
                    <button key={o.id} type="button" className={on ? "on" : ""} aria-pressed={on} disabled={busy} onClick={() => {
                      if (o.id === "other" && field.text_max > 0) {
                        setOther(answers[id]?.option_ids?.[0] === "other" ? answers[id]?.free_text ?? "" : "");
                        return;
                      }
                      saveAnswer(field.field_id, [o.id], "answered", "").then((ok) => ok && next());
                    }}>{o.icon && <span className="chip-ico" aria-hidden="true">{o.icon}</span>}{o.label}</button>
                  );
                })}
              </div>
              {other !== null && (
                <form className="studio-other-row" onSubmit={(e) => { e.preventDefault(); saveAnswer(field.field_id, ["other"], "answered", other.trim()).then((ok) => ok && next()); }}>
                  <input className="studio-other" type="text" autoFocus maxLength={field.text_max} placeholder="Tell me in a few words" value={other} onChange={(e) => setOther(e.target.value)} />
                  <button className="btn primary" disabled={busy || !other.trim()}>Continue <ArrowRight size={16} /></button>
                </form>
              )}
              <div className="btn-row">
                {field.skip && <button className="btn ghost" disabled={busy} onClick={() => { saveAnswer(field.field_id, [], "skipped", "").then((ok) => ok && next()); }}>Skip</button>}
              </div>
            </>
          )}
          {id === "preview" && (
            <div className="studio-preview">
              {preview.map((line) => (
                <label key={line} className="studio-line">
                  <input type="checkbox" checked={keep[line] !== false} onChange={(e) => setKeep({ ...keep, [line]: e.target.checked })} />
                  <span>{line}</span>
                </label>
              ))}
              {!preview.length && <p className="fine">Pick a few things and they'll show up here.</p>}
              <p className="fine">Saved lines stay private until you decide otherwise.</p>
              <button className="btn primary" disabled={busy} onClick={() => perform(async () => {
                const lines = preview.filter((line) => keep[line] !== false);
                if (lines.length) await api("/onboarding/preview/approve", "POST", { lines });
                next();
              })}><Sparkles size={15} /> This sounds like me</button>
            </div>
          )}
          {id === "facts" && (
            <div className="studio-facts">
              {Object.values(answers).filter((a) => a.status === "answered").map((a) => (
                <article key={a.field_id}>
                  <b>{COPY[a.field_id]?.title || a.field_id}</b>
                  <div className="w-chips">
                    {(["private", "twin", "shareable"] as const).map((scope) => (
                      <button key={scope} type="button" className={(a.permission_scope || "private") === scope ? "on" : ""} onClick={() => perform(async () => {
                        const grantsNow = grants.allow_shareable_facts ? grants : { ...grants, allow_shareable_facts: scope === "shareable" };
                        if (scope === "shareable" && !grants.allow_shareable_facts) {
                          await api("/privacy/permissions", "PUT", { grants: { allow_shareable_facts: true } });
                          setGrants({ ...grantsNow, allow_shareable_facts: true });
                          setSaved({ ...saved, allow_shareable_facts: true });
                        }
                        const row = await api<Answer>("/onboarding/facts/" + a.field_id, "PUT", { field_id: a.field_id, permission_scope: scope });
                        setAnswers((prev) => ({ ...prev, [a.field_id]: row }));
                      })}>{scope === "twin" ? "Twin only" : scope === "shareable" ? "Shareable" : "Private"}</button>
                    ))}
                  </div>
                </article>
              ))}
              <button className="btn primary" onClick={next}>Continue</button>
            </div>
          )}
          {id === "permissions" && schema && (
            <div className="studio-perms">
              {schema.consents.map((c) => (
                <label key={c.id} className="switch big">
                  <input type="checkbox" checked={!!grants[c.id]} onChange={(e) => setGrants({ ...grants, [c.id]: e.target.checked })} />
                  <i />
                  <span>
                    {c.label}
                    {["allow_matching", "allow_virtual_interactions"].includes(c.id) && <small className="fine"> Needed for dates.</small>}
                    {c.id === MINDS_PERMISSION && linked && (
                      <small className="fine"> Turning this off also disconnects your Hello Minds account.</small>
                    )}
                  </span>
                </label>
              ))}
              {saved[MINDS_PERMISSION] && !grants[MINDS_PERMISSION] && (
                <p className="minds-problem" role="status">{linked ? ENDS_CONNECTION : ENDS_MIND}</p>
              )}
              <button className="btn primary" disabled={busy} onClick={finishPermissions}>Save and finish</button>
            </div>
          )}
          {id === "ready" && (
            <div className="studio-note">
              <p>{ready === "ready" ? "Matching and virtual dates are on, inside the permissions you set." : ready === "local_only" ? "Your twin stays on this device’s rules. Outside processing is off." : "Your twin stays private. You can turn matching on later in Settings."}</p>
              {fidelity && <p className="fine">{fidelity}</p>}
              <button className="btn primary" onClick={onClose}><Check size={16} /> Done</button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function CoachCard({ trigger }: { trigger: string }) {
  const { perform } = useStore();
  const [field, setField] = useState<Field | null>(null);
  const [hidden, setHidden] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    api<Schema>("/onboarding/schema").then(async (s) => {
      const state = await api<{ answers: Answer[] }>("/onboarding");
      const answered = new Set(state.answers.map((a) => a.field_id));
      const nextField = s.fields.find((f) => {
        if (answered.has(f.field_id)) return false;
        if (trigger === "agent") return f.field_id.startsWith("S0");
        return f.trigger === trigger;
      });
      setField(nextField ?? null);
    }).catch(() => setField(null));
  }, [trigger, tick]);
  if (!field || hidden) return null;
  return (
    <section className="glass card coach-card">
      <p className="eyebrow">Optional · {field.field_id}</p>
      <h3>{field.prompt}</h3>
      <div className="w-chips">
        {field.options.map((o) => (
          <button key={o.id} type="button" onClick={() => perform(async () => {
            await api("/onboarding/answers/" + field.field_id, "PUT", { option_ids: [o.id], status: "answered" });
            setHidden(false);
            setTick((n) => n + 1);
          })}>{o.label}</button>
        ))}
      </div>
      <button className="link" onClick={() => perform(async () => {
        await api("/onboarding/answers/" + field.field_id, "PUT", { option_ids: [], status: "skipped" });
        setHidden(true);
      })}>Skip for now</button>
    </section>
  );
}
