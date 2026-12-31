import { LegalLinks, timeAgo, Wisp } from "../ui";
import {ageHint} from "../ages";
import { useEffect, useRef, useState } from "react";
import { Download, Trash2, LogOut, Mail, Save, ShieldCheck, Ban, Check, RotateCcw } from "lucide-react";
import { api, STATIC } from "../api";
import { useStore } from "../store";
import { Panel, Head } from "./Shell";
import { ProfileEditor } from "./ProfileEditor";
import { CityPicker } from "../CityPicker";
import { HelloMinds, MindsPilotNote, useMinds } from "./HelloMinds";
import { changedGrants, ENDS_CONNECTION, ENDS_MIND, MINDS_PERMISSION } from "../minds";

const GENDERS = [
  ["woman", "Women"],
  ["man", "Men"],
  ["nonbinary", "Non-binary people"],
  ["self-described", "People who self-describe their gender"],
  ["prefer_not", "People who prefer not to say"],
];
/** A twin can't date without both of these. */
const NEEDED = ["allow_matching", "allow_virtual_interactions"];

export function Settings() {
  const { user, setUser, perform, busy, load, logout, notify, arg } = useStore();
  const [p, setP] = useState({ ...user! });
  const [pw, setPw] = useState("");
  const [delAsk, setDelAsk] = useState(false);
  const [editor, setEditor] = useState(false);
  const [perms, setPerms] = useState<{ id: string; label: string }[]>([]);
  const [grants, setGrants] = useState<Record<string, boolean>>({});
  // what the server last said, so that only real changes are sent back
  const [saved, setSaved] = useState<Record<string, boolean>>({});
  const loadGrants = () =>
    api<{ grants: Record<string, boolean> }>("/privacy/permissions").then((p) => {
      setGrants(p.grants);
      setSaved(p.grants);
    });
  useEffect(() => {
    api<{ consents: { id: string; label: string }[] }>("/onboarding/schema").then((s) => setPerms(s.consents)).catch(() => {});
    loadGrants().catch(() => {});
  }, [user?.id]);
  // Something else on the page saving, or the server's news, must not undo what they are typing.
  const typed = useRef(new Set<string>());
  useEffect(() => setP((old) => ({ ...user!, ...Object.fromEntries([...typed.current].map((k) => [k, old[k as keyof typeof old]])) })), [user]);
  // "Allow virtual dates" on the checklist links straight to the permissions
  const center = useRef<HTMLElement>(null);
  useEffect(() => {
    if (arg === "permissions" && perms.length) center.current?.scrollIntoView({ block: "start" });
  }, [arg, perms.length]);
  const { minds, refresh: refreshMinds } = useMinds(user?.id);
  // coming back from Hello Minds opens its section
  const mindsShown = !!minds?.available;
  useEffect(() => {
    if (arg !== "minds" || !mindsShown) return;
    document.getElementById("hello-minds")?.scrollIntoView({ block: "start" });
  }, [arg, mindsShown]);
  const showPermission = (id: string) => {
    const box = document.getElementById("perm-" + id);
    const row = box?.closest("label");
    row?.scrollIntoView({ block: "center" });
    row?.classList.add("pointed");
    setTimeout(() => row?.classList.remove("pointed"), 4000);
    box?.focus({ preventScroll: true });
  };
  // these three also end a connection to the member's own Hello Minds account
  const linked = mindsShown && !!minds?.can_disconnect;
  const set = (k: string, v: unknown) => {
    typed.current.add(k);
    setP((old) => ({ ...old, [k]: v }));
  };
  return (
    <Panel wide>
      <Head eyebrow="Settings" title={<>The practical <em>things.</em></>} />
      <form
        className="glass card form-card"
        onSubmit={(e) => {
          e.preventDefault();
          perform(async () => {
            const { name, age, city, gender, seeking, age_min, age_max, intent, contact, discovery } = p;
            const updated = await api("/profile", "PUT", {
              name,
              age,
              city,
              gender,
              seeking,
              age_min,
              age_max,
              intent,
              contact,
              discovery,
            });
            typed.current.clear();
            setUser(updated);
            await load();
          }, "Saved.");
        }}
      >
        <h3 aria-level={2}>Profile &amp; preferences</h3>
        <div className="row2">
          <label>
            Name
            <input required maxLength={40} value={p.name} onChange={(e) => set("name", e.target.value)} />
          </label>
          <label>
            Age
            <input type="number" min={18} max={100} value={p.age} onChange={(e) => set("age", +e.target.value)} />
          </label>
        </div>
        <div className="row2">
          <CityPicker city={p.city} onChange={(c) => set("city", c)} />
        </div>
        <div className="row2">
          <label>
            I am
            <select value={p.gender} onChange={(e) => set("gender", e.target.value)}>
              <option value="woman">Woman</option>
              <option value="man">Man</option>
              <option value="nonbinary">Non-binary</option>
              <option value="self-described">I describe my gender another way</option>
              <option value="prefer_not">Prefer not to say</option>
            </select>
          </label>
        </div>
        <fieldset>
          <legend>Interested in</legend>
          <div className="pills">
            {GENDERS.map(([v, l]) => (
              <button
                type="button"
                key={v}
                className={p.seeking.includes(v) ? "on" : ""}
                onClick={() => {
                  const s = p.seeking.includes(v) ? p.seeking.filter((x) => x !== v) : [...p.seeking, v];
                  if (s.length) set("seeking", s);
                }}
              >
                {p.seeking.includes(v) && <Check size={12} />} {l}
              </button>
            ))}
          </div>
        </fieldset>
        <div className="row3">
          <label>
            Age from
            <input type="number" min={18} max={100} value={p.age_min} onChange={(e) => set("age_min", +e.target.value)} />
          </label>
          <label>
            to
            <input type="number" min={18} max={100} value={p.age_max} onChange={(e) => set("age_max", +e.target.value)} />
          </label>
          <label>
            Looking for
            <select value={p.intent} onChange={(e) => set("intent", e.target.value)}>
              <option value="relationship">A relationship</option>
              <option value="marriage">Marriage</option>
              <option value="dating">Dating</option>
            </select>
          </label>
        </div>
        <p className="fine">{ageHint(p.age_min,p.age_max)}</p>
        <label>
          Private contact (optional)
          <input
            maxLength={160}
            placeholder="e.g. phone, email or Instagram handle"
            value={p.contact}
            onChange={(e) => set("contact", e.target.value)}
          />
          <small>Kept private. Never given to twins and never sent to another member. Share it yourself in a private chat if you want to.</small>
        </label>
        <label className="switch big">
          <input type="checkbox" checked={p.discovery} onChange={(e) => set("discovery", e.target.checked)} />
          <i />
          <span>
            <b>Discovery</b>: let my twin meet other twins and be found
            {!user!.email_verified && " (opens once your email is verified)"}
          </span>
        </label>
        <button className="btn primary" disabled={busy}>
          <Save size={16} /> Save changes
        </button>
      </form>

      <section className="glass card" ref={center}>
        <h3 aria-level={2}>Twin Permission Center</h3>
        <p className="fine">Optional uses stay off until you turn them on. Revoking stops new virtual dates.</p>
        {perms.map((c) => (
          <label key={c.id} className="switch big">
            <input
              type="checkbox"
              id={"perm-" + c.id}
              checked={!!grants[c.id]}
              onChange={(e) => setGrants({ ...grants, [c.id]: e.target.checked })}
            />
            <i />
            <span>
              {c.label}
              {NEEDED.includes(c.id) && <small className="fine"> Needed for dates.</small>}
              {c.id === MINDS_PERMISSION && linked && (
                <small className="fine"> Turning this off also disconnects your Hello Minds account.</small>
              )}
            </span>
          </label>
        ))}
        {saved[MINDS_PERMISSION] && !grants[MINDS_PERMISSION] && (
          <p className="minds-problem" role="status">{linked ? ENDS_CONNECTION : ENDS_MIND}</p>
        )}
        {linked && (
          <p className="fine">Withdrawing consent also disconnects your Hello Minds account.</p>
        )}
        <div className="btn-row">
          <button className="btn primary sm" type="button" disabled={busy} onClick={() => perform(async () => {
            await api("/privacy/permissions", "PUT", { grants: changedGrants(saved, grants) });
            await Promise.all([loadGrants(), load(), refreshMinds()]);
          }, "Permissions saved.")}>Save permissions</button>
          <button className="btn ghost sm" type="button" disabled={busy} onClick={() => perform(async () => {
            await api("/privacy/revoke", "POST");
            await Promise.all([loadGrants(), load(), refreshMinds()]);
          }, "Future sharing and virtual dates are stopped.")}>Withdraw consent</button>
          <button className="btn ghost sm" type="button" disabled={busy} onClick={() => perform(async () => {
            const status = await api<{ identity_status: string }>("/trust/identity", "POST");
            notify(status.identity_status === "verified" ? "Identity is already verified." : "Identity check requested. An operator reviews it.");
          })}>Request identity check</button>
          <button className="btn ghost sm" type="button" onClick={() => setEditor(true)}>Edit saved lifestyle profile</button>
        </div>
        {editor && <ProfileEditor onClose={() => setEditor(false)} />}
      </section>

      {mindsShown ? (
        <HelloMinds minds={minds!} refresh={refreshMinds} onPermission={showPermission} />
      ) : (
        minds && <MindsPilotNote />
      )}

      <section className="glass card">
        <h3 aria-level={2}>Invitations</h3>
        <label className="switch big">
          <input
            type="checkbox"
            checked={user!.auto_accept !== false}
            onChange={(e) =>
              perform(
                async () => setUser(await api("/settings", "PUT", { auto_accept: e.target.checked })),
                e.target.checked ? "Your twin will accept invitations from matches automatically." : "You'll review each invitation before your twin goes.",
              )
            }
          />
          <i />
          <span>
            <b>Let my twin accept invitations automatically</b>
            <small className="fine"> Off unless you turn it on. Your twin will not accept a virtual date by itself.</small>
          </span>
        </label>
      </section>

      <section className="glass card">
        <h3 aria-level={2}>Emails</h3>
        <label className="switch big">
          <input
            type="checkbox"
            checked={!!user!.studio?.email_updates}
            onChange={(e) =>
              perform(
                async () => setUser(await api("/settings", "PUT", { email_updates: e.target.checked })),
                e.target.checked ? "We'll email you when something happens." : "No more update emails.",
              )
            }
          />
          <i />
          <span>
            <b>Email me when something happens</b>
            <small className="fine">
              {" "}
              When your twin is back, someone invites it, you both share, or a message arrives. Never who it is or what was
              said, and at most six a day.
            </small>
          </span>
        </label>
      </section>

      <section className="glass card">
        <h3 aria-level={2}>Who can watch my twin's dates</h3>
        <label className="switch big">
          <input
            type="checkbox"
            checked={!!user!.public_dates}
            onChange={(e) =>
              perform(
                async () => setUser(await api("/settings", "PUT", { public_dates: e.target.checked })),
                e.target.checked ? "Visitors can now watch your twin's dates." : "Your twin's dates are private again.",
              )
            }
          />
          <i />
          <span>
            <b>Let anyone watch my twin's dates</b>
            <small className="fine">
              {" "}
              Visitors, even without an account, can see two anonymous twins and where the date is up to. It is shown only
              when the other person allows it too. Your name, photo and what the twins say are never shown.
            </small>
          </span>
        </label>
      </section>

      <section className="glass card">
        <h3 aria-level={2}>Account</h3>
        <p className="fine">
          {user!.email} · {user!.email_verified ? "email verified" : "email not verified"}
        </p>
        <div className="btn-row">
          {!user!.email_verified && (
            <button
              className="btn ghost sm"
              onClick={() => perform(async () => void (await api("/auth/resend-verification", "POST")), "Verification link sent.")}
            >
              <Mail size={14} /> Resend verification
            </button>
          )}
          <button
            className="btn ghost sm"
            onClick={() =>
              perform(async () => {
                const data = await api("/export");
                const text = JSON.stringify(data, null, 2);
                if (STATIC) {
                  await navigator.clipboard.writeText(text).catch(() => {
                    throw new Error("Copying isn't allowed here. Your data is still only in this browser.");
                  });
                  return;
                }
                const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
                const a = document.createElement("a");
                a.href = url;
                a.download = "soulplex-export.json";
                a.click();
                URL.revokeObjectURL(url);
              }, STATIC ? "Your data was copied as JSON." : "Your data export is downloading.")
            }
          >
            <Download size={14} /> {STATIC ? "Copy my data" : "Export my data"}
          </button>
          {STATIC && (
            <button
              className="btn ghost sm"
              onClick={async () => {
                const { resetDemo } = await import("../mock/server");
                resetDemo();
                await logout();
                notify("The demo was reset to its starting state.");
              }}
            >
              <RotateCcw size={14} /> Reset demo
            </button>
          )}
          <button className="btn ghost sm" onClick={logout}>
            <LogOut size={14} /> Sign out
          </button>
        </div>
      </section>

      {!STATIC && <BlockedMembers />}
      {!STATIC && <LegalLinks />}

      <section className="glass card danger-zone">
        <h3 aria-level={2}>Delete account</h3>
        <p className="fine">Permanently removes your profile, twin memory, chats and dates.</p>
        {linked && (
          <p className="fine">
            It also disconnects Hello Minds: your Mind is told to forget and switched off, but it stays in your Hello
            Minds account until you delete it there.
          </p>
        )}
        <div className="btn-row">
          <input
            type="password"
            aria-label="Password"
            placeholder="Your password"
            value={pw}
            onChange={(e) => setPw(e.target.value)}
          />
          <button
            className="btn danger sm"
            disabled={busy || !pw}
            onClick={() => {
              if (!delAsk) return setDelAsk(true);
              perform(async () => {
                await api("/account", "DELETE", { confirmation: "DELETE", password: pw });
                await logout();
                notify("Your account is deleted, with your answers, dates and messages.");
              });
            }}
          >
            <Trash2 size={14} /> {delAsk ? "Yes, delete permanently" : "Delete"}
          </button>
          {delAsk && (
            <button className="link" onClick={() => setDelAsk(false)}>
              Cancel
            </button>
          )}
        </div>
      </section>
    </Panel>
  );
}

type Blocked = { id: string; name: string; alias: string; hue: number; face: any; since: number | null };

/** Private: nobody else can see this list, or find out that they are on one. */
function BlockedMembers() {
  const { perform, busy, load } = useStore();
  const [rows, setRows] = useState<Blocked[] | null>(null);
  const [asking, setAsking] = useState("");
  const read = () => api<Blocked[]>("/blocks").then(setRows, () => setRows(null));
  useEffect(() => { void read(); }, []);
  if (!rows) return null;
  return (
    <section className="glass card">
      <h3 aria-level={2}>Blocked members</h3>
      <p className="fine">Only you can see this. The people here can't find you, meet your twin or write to you, and they aren't told.</p>
      {!rows.length ? <p className="fine">You haven't blocked anyone.</p> : (
        <ul className="blocked">
          {rows.map((b) => (
            <li key={b.id}>
              <Wisp hue={b.hue} size={40} face={b.face} seed={b.id} />
              <span><b>{b.name}</b><small>{b.name !== b.alias ? `${b.alias} · ` : ""}{b.since ? `blocked ${timeAgo(b.since)}` : "blocked"}</small></span>
              {asking !== b.id ? <button className="btn ghost sm" onClick={() => setAsking(b.id)}>Unblock</button> : (
                <div className="blocked-ask" role="group" aria-label={`Unblock ${b.name}?`}>
                  <p>Your twins could meet again. Your old date, chat and profiles stay closed for both of you, and {b.name} isn't told.</p>
                  <button className="btn ghost sm" onClick={() => setAsking("")}>Keep blocked</button>
                  <button className="btn primary sm" disabled={busy} onClick={() => perform(async () => {
                    await api("/blocks/" + b.id, "DELETE");
                    setAsking("");
                    await read();
                    await load();
                  }, `${b.name} is unblocked.`)}>Yes, unblock</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Before strangers meet: alerts that reach a person, and two names. */
function SafetySetup({ s }: { s: any }) {
  const { perform, busy } = useStore();
  const rows: [string, boolean, string][] = [
    ["Alerts from the website", s.alerts, s.alerts ? "An address is set" : "Nobody hears about a report. Set ALERT_WEBHOOK_URL"],
    ["Alerts from the worker", !!s.worker_alerts, s.worker_alerts ? "An address is set" : s.worker_alerts === null ? "Waiting for the worker" : "Set ALERT_WEBHOOK_URL on the worker too"],
    ["Reads reports first", !!s.first, s.first || "Nobody is named. Set SAFETY_FIRST"],
    ["Stands in", !!s.backup, s.backup || "Nobody is named. Set SAFETY_BACKUP"],
    ["Privacy notice and terms", !!s.notice, s.notice ? "They say who runs the site and where to write" : "They don't say who runs the site. Set SITE_OWNER and CONTACT_EMAIL"],
  ];
  const missing = rows.filter((r) => !r[1]).length;
  return (
    <section className="glass card">
      <h3 aria-level={2}>Safety</h3>
      <p className={missing ? "safety-missing" : "fine"}>{missing ? `Don't invite anyone yet: ${missing} of ${rows.length} still to do.` : `Set up. Reports are raised again after ${s.reply_hours} hours.`}{s.open ? ` ${s.open} open, the oldest for ${s.oldest_hours} hours.` : " No open reports."}</p>
      <div className="table">
        {rows.map(([label, ok, text]) => (
          <div key={label} className="tr"><span><b>{label}</b> <small>{text}</small></span><span className={"tag " + (ok ? "ok" : "warn")}>{ok ? "ready" : "missing"}</span></div>
        ))}
      </div>
      <button className="btn ghost sm" disabled={busy || !s.alerts} onClick={() => perform(() => api("/admin/test-alert", "POST"), "Sent. Check that it arrived, and that both people saw it.")}>Send a test alert</button>
    </section>
  );
}

type Early = { waiting: number; people: { id: string; email_hint: string; created: number; invited: number }[] };

/** People without a code who asked for one. Inviting emails them a link that works once. */
function EarlyAccess({ first }: { first: Early }) {
  const { perform, busy } = useStore();
  const [list, setList] = useState(first);
  const read = async () => setList((await api("/admin")).early_access);
  return (
    <section className="glass card">
      <h3 aria-level={2}>Asked for an invitation</h3>
      <p className="fine">{list.waiting ? `${list.waiting} waiting, the longest first. Invite in small groups, with a balance of who can meet whom.` : "Nobody is waiting."}</p>
      <div className="table">
        {list.people.map((p) => (
          <div key={p.id} className="tr">
            <span><b>{p.email_hint}</b> <small>asked {timeAgo(p.created)}{p.invited ? ` · invited ${timeAgo(p.invited)}` : ""}</small></span>
            <span className="btn-row">
              <button className="btn ghost sm" disabled={busy} onClick={() => perform(async () => { await api(`/admin/early-access/${p.id}/invite`, "POST"); await read(); }, "Invitation sent.")}>{p.invited ? "Send again" : "Invite"}</button>
              <button className="link" disabled={busy} onClick={() => perform(async () => { await api(`/admin/early-access/${p.id}`, "DELETE"); await read(); }, "Removed.")}>Remove</button>
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

type TwoStep = { enrolled: boolean; pending?: boolean; proven: boolean };

/** Operators prove they hold their authenticator app before any operator page opens. Setting one up happens on the
 * server, so a stolen password can't enrol someone else's phone. */
function TwoStepGate({ status, onProven }: { status: TwoStep; onProven: () => void }) {
  const { perform, busy } = useStore();
  const [code, setCode] = useState("");
  const verify = () =>
    perform(async () => {
      await api("/admin/mfa/verify", "POST", { code: code.trim() });
      setCode("");
      onProven();
    });
  const ready = status.enrolled || status.pending;
  return (
    <Panel>
      <Head eyebrow="Pilot operations" title={<>Two-step <em>sign-in.</em></>} />
      <section className="glass card">
        {!ready ? (
          <>
            <p>Operator pages need a code from an authenticator app (Google Authenticator, 1Password, Authy and the like) as well as your password.</p>
            <p className="fine">
              Whoever runs the server sets it up for you with <code>python -m app.mfa setup your-email</code>, which prints a key to add to
              your app. Then come back here and type the code it shows.
            </p>
          </>
        ) : (
          <>
            <p>{status.pending ? "Type the first code from your authenticator app to finish setting it up." : "Type the six-digit code from your authenticator app."}</p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                verify();
              }}
            >
              <input
                required
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                placeholder="123456"
                aria-label="Six-digit code"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              />
              <button className="btn primary" disabled={busy || code.length !== 6}>
                <Check size={16} /> Confirm
              </button>
            </form>
          </>
        )}
      </section>
    </Panel>
  );
}

const pct = (v: number | null) => (v === null || v === undefined ? "–" : v + "%");

/** Counts and rates only: nothing in it names anyone, so it can be shared. */
function PilotNumbers({ r }: { r: any }) {
  const rows: [string, string, string][] = [
    ["Signed up", String(r.onboarding.signed_up), `${r.onboarding.email_verified} verified email · ${r.onboarding.approved} approved`],
    ["Went on a first date", String(r.onboarding.went_on_a_date), pct(r.onboarding.rate_to_first_date) + " of sign-ups"],
    ["Dates", `${r.dates.completed} of ${r.dates.requested}`, `${pct(r.dates.completion_rate)} completed · ${r.dates.failed} failed · ${r.dates.declined} declined`],
    ["Introductions", String(r.introductions.both_shared_profiles), `${r.introductions.someone_said_yes} café dates with a yes · ${pct(r.introductions.rate_both_shared)} both shared`],
    ...(r.second_date ? [["Chose another date", `${r.second_date.chose_another} of ${r.second_date.a_week_ago}`, `sent their twin out again 12 hours to 7 days after the first · ${r.second_date.only_accepted} more only said yes to an invitation${r.second_date.went_on_one > r.second_date.a_week_ago ? ` · ${r.second_date.went_on_one - r.second_date.a_week_ago} too recent to count` : ""}`] as [string, string, string]] : []),
    ["Chats", `${r.chat.chat_opened} opened`, `${pct(r.chat.rate_opened)} of introductions · ${pct(r.chat.rate_both_wrote)} where both wrote`],
    ["Active members", String(r.active_members.last_7_days), `${r.active_members.today} today · ${r.active_members.last_30_days} in 30 days`],
    ...(r.ai_cost.minds_dates_today ? [["Hello Minds dates today", `${r.ai_cost.minds_dates_today.used} of ${r.ai_cost.minds_dates_today.limit || "no limit"}`, "on Soulplex's account; the model speaks once they're used up"] as [string, string, string]] : []),
    ["AI cost", `${r.ai_cost.tokens.toLocaleString()} tokens`, r.ai_cost.tokens_per_completed_date ? `${r.ai_cost.tokens_per_completed_date.toLocaleString()} per completed date` : "no completed dates yet"],
  ];
  return (
    <section className="glass card">
      <h3 aria-level={2}>Pilot numbers, last {r.days} days</h3>
      <div className="table">
        {rows.map(([label, big, small]) => (
          <div key={label} className="tr">
            <span>
              <b>{label}</b> <small>{small}</small>
            </span>
            <span className="tag">{big}</span>
          </div>
        ))}
      </div>
      <h3 aria-level={2}>Coming back</h3>
      <div className="table">
        {r.retention.map((w: any) => (
          <div key={w.week_starting} className="tr">
            <span>
              <b>Week of {w.week_starting}</b> <small>{w.joined} joined</small>
            </span>
            {[1, 2, 3, 4].map((n) => (w["week_" + n] === undefined ? null : <span key={n} className="tag">wk {n}: {pct(w["week_" + n])}</span>))}
          </div>
        ))}
      </div>
    </section>
  );
}

export function Operator() {
  const { perform, user } = useStore();
  const [d, setD] = useState<any>(null);
  const [usage, setUsage] = useState<any>(null);
  const [numbers, setNumbers] = useState<any>(null);
  const [twoStep, setTwoStep] = useState<TwoStep | null>(null);
  const refresh = async () => {
    setD(await api("/admin"));
    setUsage(await api("/admin/ai-usage?days=7").catch(() => null));
    setNumbers(await api("/admin/analytics?days=30").catch(() => null));
  };
  const open = async () => {
    const status = await api<TwoStep>("/admin/mfa");
    setTwoStep(status);
    if (status.proven) await refresh();
  };
  useEffect(() => {
    if (user?.role === "admin") perform(open);
  }, [user?.id]);
  if (user?.role !== "admin") return <Panel><p>Operator access required.</p></Panel>;
  if (twoStep && !twoStep.proven) return <TwoStepGate status={twoStep} onProven={() => perform(open)} />;
  return (
    <Panel wide>
      <Head eyebrow="Pilot operations" title={<>Keep the island <em>safe.</em></>} />
      {d && (
        <>
          {d.safety && <SafetySetup s={d.safety} />}
          {d.early_access && <EarlyAccess first={d.early_access} />}
          {d.owner_reviews && <details className="voice-choice">
            <summary>Does the twin sound like its owner?</summary>
            <p className="fine">First completed replay per member on each route. Nonresponses stay in the denominator. Routing alone cannot prove live usage.</p>
            {["hellominds","other"].map(route=>{
              const count=d.owner_reviews[route];
              return <section key={route}><h4 aria-level={3}>{route==="hellominds"?"Hello Minds route":"Other routes"} · {count.reviewed} reviews from {count.first_dates} members</h4>
                {["represented","natural","values","boundaries","decision","trust"].map(key=><p className="fine" key={key}>{key} · {count[key].yes} yes · {count[key].somewhat} partly · {count[key].no} no · {count[key].unsure} unsure</p>)}
                {count.length && <p className="fine">date length · {count.length.short} too short · {count.length.right} about right · {count.length.long} too long</p>}
              </section>;
            })}
          </details>}
          <div className="kpis four">
            {Object.entries(d.metrics).map(([k, v]) => (
              <div key={k} className="glass kpi">
                <span className="big">{String(v)}</span>
                <div>
                  <strong>{k.replace(/_/g, " ")}</strong>
                </div>
              </div>
            ))}
          </div>
          {usage && (
            <section className="glass card">
              <h3 aria-level={2}>AI usage, last {usage.days} days</h3>
              <p className="fine">
                {usage.totals.calls} model calls · {usage.totals.total_tokens.toLocaleString()} tokens
                {usage.totals.reasoning_tokens > 0 && <> · {usage.totals.reasoning_tokens.toLocaleString()} spent on hidden reasoning</>}
                {usage.refused_for_balance > 0 && <> · {usage.refused_for_balance} refused for an empty balance</>}
              </p>
              {!usage.by_area.length && <p className="fine">No model calls yet.</p>}
              <div className="table">
                {usage.by_area.map((r: any) => (
                  <div key={r.area + r.feature} className="tr">
                    <span>
                      <b>{r.feature.replace(/_/g, " ")}</b> <small>{r.area}</small>
                    </span>
                    <span className="tag">{r.calls} calls</span>
                    <span className="tag">{r.total_tokens.toLocaleString()} tokens</span>
                  </div>
                ))}
              </div>
            </section>
          )}
          {numbers && <PilotNumbers r={numbers} />}
          <section className="glass card">
            <h3 aria-level={2}>Members</h3>
            <div className="table">
              {d.members.map((m: any) => (
                <div key={m.id} className="tr">
                  <span>
                    <b>{m.name}</b>{m.age ? `, ${m.age}` : ""} <small>{m.email_hint} · {m.city} · joined {timeAgo(m.joined)}{m.age ? "" : " · hasn't confirmed 18+"}{m.email_verified ? "" : " · email not verified"}{m.synthetic ? " · fictional" : ""}{m.flags?.length ? " · " + m.flags.join(" ") : ""}</small>
                  </span>
                  <span className={"tag " + (m.verified ? "ok" : "")}>{m.verified ? "verified" : "unverified"}</span>
                  {m.disabled && <span className="tag warn">suspended</span>}
                  <span className="tr-actions">
                    <button
                      className="btn ghost sm"
                      onClick={() =>
                        perform(async () => {
                          await api("/admin/users/" + m.id, "PATCH", { verified: !m.verified, disabled: m.disabled });
                          await refresh();
                        })
                      }
                    >
                      <ShieldCheck size={13} /> {m.verified ? "Unverify" : "Verify"}
                    </button>
                    <button
                      className="btn ghost sm"
                      onClick={() =>
                        perform(async () => {
                          await api("/admin/users/" + m.id, "PATCH", { verified: m.verified, disabled: !m.disabled });
                          await refresh();
                        })
                      }
                    >
                      <Ban size={13} /> {m.disabled ? "Restore" : "Suspend"}
                    </button>
                  </span>
                </div>
              ))}
            </div>
          </section>
          <section className="glass card">
            <h3 aria-level={2}>Reports</h3>
            {!d.reports.length && <p className="fine">No reports. 🌙</p>}
            {d.reports.map((r: any) => (
              <div key={r.id} className="tr">
                <span>
                  <b>About {r.about ? r.about.name : "someone who has left"}</b>{" "}
                  <small>{r.about && `${r.about.email} · `}from {r.by ? `${r.by.name}, ${r.by.email}` : "someone who has left"} · {timeAgo(r.created)}</small>
                  <br />{r.reason}
                </span>
                {r.about?.disabled && <span className="tag warn">suspended</span>}
                {r.about && !r.about.operator && !r.about.disabled && r.status !== "resolved" && (
                  <button className="btn danger sm" onClick={() => perform(async () => {
                    await api("/admin/users/" + r.target, "PATCH", { verified: r.about.verified, disabled: true });
                    await refresh();
                  }, `${r.about.name} is suspended. They can't sign in, and their twin won't date.`)}><Ban size={13} /> Suspend</button>
                )}
                <span className={"tag " + (r.status === "resolved" ? "ok" : "warn")}>{r.status}</span>
                {r.status !== "resolved" && (
                  <button
                    className="btn ghost sm"
                    onClick={() =>
                      perform(async () => {
                        await api("/admin/reports/" + r.id + "/resolve", "POST");
                        await refresh();
                      })
                    }
                  >
                    Resolve
                  </button>
                )}
              </div>
            ))}
          </section>
        </>
      )}
    </Panel>
  );
}
