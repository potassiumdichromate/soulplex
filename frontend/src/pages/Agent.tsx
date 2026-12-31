import { VoiceChoice } from "./TwinReview";
import { useEffect, useRef, useState } from "react";
import { Trash2, Check, Globe2, Lock, ListChecks, Inbox, Pencil, X, Smile, Camera, ChevronLeft, ChevronRight, HelpCircle } from "lucide-react";
import { api, CATEGORIES, type Memory } from "../api";
import { useStore } from "../store";
import { Panel, Head } from "./Shell";
import { Wisp, Empty } from "../ui";
import { QUICK_QUESTIONS, sentence } from "../quickQuestions";
import { Essentials } from "./Home";
import { FaceStudio } from "./FaceStudio";
import { CoachCard } from "./Studio";
import { useDraft } from "../drafts";
import { SharingOff } from "./SharingOff";
import { MeetTwin } from "./MeetTwin";

/** Where this came from, so nobody has to wonder what is theirs and what was picked up. */
const origin = (m: Memory) =>
  m.source_id.startsWith("date-correction:") ? "Your correction after a date"
    : m.source_id.startsWith("about:") ? "From your profile"
    : m.source_id.startsWith("studio:") || m.source_id.startsWith("quick:") ? "Your answer"
    : m.source_id === "owner-written" ? "You wrote this"
    : m.status === "proposed" ? "Your twin noticed this" : "Noticed in your chat, approved by you";

/** "Is this you?" Three things at a time, in the words the twin has. Nothing here is guessed. */
function Learned({ onRefine }: { onRefine: (m: Memory) => void }) {
  const { memories, perform, load, busy } = useStore();
  const open = memories.filter((m) => m.status === "approved" && !m.confirmed && !m.held);
  const one = CATEGORIES.map((c) => open.find((m) => m.category === c.id)).filter(Boolean) as Memory[];
  const show = [...one, ...open.filter((m) => !one.includes(m))].slice(0, 3);
  const checked = memories.filter((m) => m.status === "approved" && m.confirmed).length;
  if (!show.length) return null;
  return (
    <section className="glass card learned-card" aria-label="What your twin has learned about you">
      <h3 aria-level={2}>What I've learned about you</h3>
      <p className="fine">Only from what you've told me. {checked > 0 && `You've checked ${checked} so far.`}</p>
      <ul>
        {show.map((m) => (
          <li key={m.id + m.version}>
            <p>{m.content}</p>
            <small>{origin(m)}{m.category === "boundaries" ? " · a boundary" : ""}</small>
            <span className="btn-row">
              <button className="btn ghost sm" disabled={busy} onClick={() => perform(async () => {
                await api("/memories/" + m.id + "/confirm", "POST");
                await load();
              })}><Check size={14} /> That's me</button>
              <button className="link" onClick={() => onRefine(m)}>Refine</button>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function TraitCard({ m, startEditing = false }: { m: Memory; startEditing?: boolean }) {
  const { perform, load, go, busy } = useStore();
  const [choosing, chooseScope] = useState(false);
  const [scope, setScope] = useState(m.visibility);
  const fromProfile = m.source_id.startsWith("about:");
  const fromQuestion = m.source_id.startsWith("quick:");
  const [edit, setEdit] = useState(startEditing);
  const correction = m.source_id.startsWith("date-correction:");
  const [text, setText] = useState(m.content);
  const cat = CATEGORIES.find((c) => c.id === m.category);
  const save = (visibility: string, status = "approved", content = text) =>
    perform(async () => {
      await api("/memories/" + m.id, "PATCH", { content, visibility, status, expected_version: m.version });
      setEdit(false);
      await load();
    });
  return (
    <article className={"trait " + m.status}>
      <div className="trait-top">
        <span className="cat">
          {cat?.icon} {cat?.label ?? m.category}
        </span>
        <button className={"vis " + m.visibility} aria-expanded={choosing} disabled={edit||busy}
          onClick={() => {setScope(m.visibility);chooseScope(!choosing)}}>
          {m.visibility === "shareable" ? <Globe2 size={13} /> : <Lock size={13} />}
          {m.status==="proposed" ? "Review" : m.held ? "Needs a rewrite" : m.visibility === "shareable" ? "Shareable" : m.visibility === "twin" ? "Twin only" : "Private"} ▾
        </button>
      </div>
      {choosing && <div className="memory-scope">
        <label>Who can use this?
          <select value={scope} onChange={e=>setScope(e.target.value)}>
            <option value="private">Private</option>
            <option value="twin">Twin only</option>
            <option value="shareable">Search and dates</option>
          </select>
        </label>
        <small>{scope==="shareable"?"Eligible members may find this in search and hear it on a date. Remove names, workplaces and handles first.":scope==="twin"?"Guidance for your twin. It must not quote this detail on dates.":"Keep this memory off dates and out of search."}</small>
        {m.visibility==="shareable" && scope!=="shareable" && <small>Dates where your twin already said this will close.</small>}
        {fromProfile && <small>Your lifestyle profile is separate. Review it in Settings before sharing profiles.</small>}
        <div className="btn-row"><button className="btn primary sm" disabled={busy || (m.status==="approved" && m.visibility===scope)}
          onClick={()=>save(scope,"approved",m.content)}>{scope==="shareable"?"Allow search and dates":scope==="twin"?"Use as guidance":"Keep private"}</button>
          <button className="link" onClick={()=>chooseScope(false)}>Cancel</button></div>
        {scope==="shareable" && <SharingOff />}
      </div>}
      {edit ? (
        <textarea value={text} maxLength={600} onChange={(e) => setText(e.target.value)} autoFocus />
      ) : (
        <p>{m.content}</p>
      )}
      <small className="origin">{origin(m)}{m.confirmed ? " · checked by you" : ""}</small>
      {m.held && (
        <p className="held-note" role="note">
          This could identify you, so it stays off dates and out of search. {fromProfile ? "Change it in your lifestyle profile" : "Edit it"} to
          leave out names, workplaces and places you go every week.
        </p>
      )}
      {fromProfile && (
        <button className="from-profile" onClick={() => go("settings","permissions")}>
          From your lifestyle profile · Open Settings
        </button>
      )}
      {!fromProfile && !fromQuestion && m.source_id !== "owner-written" && m.source_quote !== m.content && (
        <details>
          <summary>Where this came from</summary>
          <q>{m.source_quote}</q>
        </details>
      )}
      <div className="trait-actions" style={{display:choosing?"none":undefined}}>
        {m.status === "proposed" ? (
          <>
            <button className="btn primary sm" onClick={() => save(correction ? "twin" : "private")}>
              <Check size={14} /> {correction ? "Teach my twin this" : "Approve (private)"}
            </button>
            <button className="btn ghost sm" onClick={() => {setScope("shareable");chooseScope(true)}}>
              <Globe2 size={14} /> Review sharing
            </button>
            <button className="link" onClick={() => save(m.visibility, "rejected", m.content)}>
              Reject
            </button>
          </>
        ) : edit ? (
          <>
            <button className="btn primary sm" onClick={() => save(m.visibility)}>
              Save
            </button>
            <button className="icon-btn" aria-label="Cancel" onClick={() => (setEdit(false), setText(m.content))}>
              <X size={15} />
            </button>
          </>
        ) : fromProfile || fromQuestion ? null : (
          <button className="icon-btn" aria-label="Edit" onClick={() => setEdit(true)}>
            <Pencil size={15} />
          </button>
        )}
        <button
          className="icon-btn danger"
          aria-label="Forget this"
          onClick={() =>
            perform(async () => {
              await api("/memories/" + m.id, "DELETE");
              await load();
            }, "Forgotten. Your twin won't use this any more.")
          }
        >
          <Trash2 size={15} />
        </button>
      </div>
    </article>
  );
}

/** One question at a time, four answers each. "Other" opens a box for their own words. */
function QuickQuestions({ first = "" }: { first?: string }) {
  const { memories, perform, load, busy } = useStore();
  const answered = new Map(memories.filter((m) => m.source_id.startsWith("quick:")).map((m) => [m.source_id.slice(6), m]));
  const firstOpen = QUICK_QUESTIONS.findIndex((q) => !answered.has(q.id));
  const asked = QUICK_QUESTIONS.findIndex((q) => q.id === first);
  const [at, setAt] = useState(asked >= 0 ? asked : firstOpen < 0 ? 0 : firstOpen);
  const q = QUICK_QUESTIONS[at];
  const [other, setOther] = useDraft("quick:" + q.id);
  const [writing, setOwn] = useState(false);
  const own = writing || !!other; // words from before are shown again, not just kept
  const shared = (n: number) => answered.get(QUICK_QUESTIONS[n]?.id)?.visibility === "shareable";
  const [share, setShare] = useState(shared(at));
  const done = QUICK_QUESTIONS.filter((x) => answered.has(x.id)).length;
  const go = (n: number) => { const to = (n + QUICK_QUESTIONS.length) % QUICK_QUESTIONS.length; if (answered.has(QUICK_QUESTIONS[to].id)) setShare(shared(to)); // otherwise their last choice stands
    setOwn(false); setAt(to); };
  const save = (answer: string) =>
    perform(async () => {
      await api("/memories", "POST", { category: q.category, content: sentence(q, answer), visibility: share ? "shareable" : "private", question_id: q.id });
      setOther("");
      await load();
      const nextOpen = QUICK_QUESTIONS.findIndex((x, i) => i > at && !answered.has(x.id));
      go(nextOpen < 0 ? at + 1 : nextOpen);
    });
  const current = answered.get(q.id);
  return (
    <section className="quickq glass card" aria-live="polite">
      <div className="quickq-top">
        <span className="eyebrow">Question {at + 1} of {QUICK_QUESTIONS.length} · {done} answered</span>
        <span>
          <button className="icon-btn" aria-label="Previous question" onClick={() => go(at - 1)}><ChevronLeft size={16} /></button>
          <button className="icon-btn" aria-label="Next question" onClick={() => go(at + 1)}><ChevronRight size={16} /></button>
        </span>
      </div>
      <h3 aria-level={2}>{q.ask}</h3>
      {current && <p className="fine">Your answer: “{current.content}” Tap another to change it.</p>}
      <div className="w-chips big four">
        {q.options.map((o) => (
          <button key={o} type="button" disabled={busy} className={(o === "Other" ? own : current?.content === sentence(q, o)) ? "on" : ""}
            onClick={() => (o === "Other" ? setOwn(true) : save(o))}>{o}</button>
        ))}
      </div>
      {own && (
        <form className="studio-other-row" onSubmit={(e) => { e.preventDefault(); if (other.trim().length >= 2) save(other); }}>
          <textarea className="studio-other" rows={2} autoFocus maxLength={200} aria-label="In your own words" placeholder="Say it the way you'd say it" value={other} onChange={(e) => setOther(e.target.value)} />
          <button className="btn primary" disabled={busy || other.trim().length < 2}>Save</button>
        </form>
      )}
      <label className="switch">
        <input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} />
        <i />
        <span>{share ? "Allow search and dates" : "Private · Off dates and search"}</span>
      </label>
      {share && <SharingOff />}
      {share && <p className="fine">Leave out your name, workplace, neighbourhood and social handles.</p>}
    </section>
  );
}

export function Agent() {
  const { user, memories, arg, openSetup, go } = useStore();
  const approved = memories.filter((m) => m.status === "approved");
  const proposals = memories.filter((m) => m.status === "proposed");
  const [tab, setTab] = useState(arg === "face" ? "face" : arg === "traits" ? "traits" : proposals.length ? "review" : "questions");
  const [refining, setRefining] = useState("");
  const refine = (m: Memory) => {
    if (m.source_id.startsWith("about:")) return go("settings", "permissions");
    if (m.source_id.startsWith("quick:")) return setAsk(m.source_id.slice(6)), setTab("questions");
    setRefining(m.id);
    setTab("traits");
  };
  const [ask, setAsk] = useState("");
  // Sent here to do one thing: go straight to it instead of to the top of the page.
  const tabs = useRef<HTMLDivElement>(null);
  const aimed = refining + ask || (arg === "traits" || arg === "questions" ? arg : "");
  useEffect(() => { if (aimed) tabs.current?.scrollIntoView({ block: "start" }); }, [aimed]);
  useEffect(() => { if (arg === "talk") document.querySelector(".meet-twin")?.scrollIntoView({ block: "start" }); }, [arg]);
  const groups = CATEGORIES.map((c) => ({ ...c, items: approved.filter((m) => m.category === c.id) })).filter(
    (g) => g.items.length,
  );
  return (
    <Panel wide>
      <Head eyebrow="Your twin" title={<>Help your twin <em>get to know you.</em></>}>
        <button className="btn ghost" onClick={() => openSetup(0)}>
          {user?.studio?.step && !["welcome","ready","done"].includes(user.studio.step)?"Resume Twin Studio":user?.age_verified?"Review my answers":"Set up my twin"}
        </button>
      </Head>
      <div className="studio-hero">
        <button className="studio-wisp" onClick={() => setTab("face")} title="Change your twin's face">
          <Wisp hue={user!.hue} size={84} self face={user!.face} seed={user!.id} />
          <span className="edit-face">
            <Camera size={13} /> Face
          </span>
        </button>
        <Essentials />
      </div>

      {tab !== "face" && <MeetTwin />}
      {tab !== "face" && <Learned onRefine={refine} />}

      <div className="tabs" role="tablist" ref={tabs}>
        <button role="tab" aria-label="Quick questions" aria-selected={tab === "questions"} className={tab === "questions" ? "on" : ""} onClick={() => setTab("questions")}>
          <HelpCircle size={16} /> <span className="wide-only">Quick questions</span><span className="phone-only">Questions</span>
        </button>
        <button role="tab" aria-label={`Things my twin knows, ${approved.length}`} aria-selected={tab === "traits"} className={tab === "traits" ? "on" : ""} onClick={() => setTab("traits")}>
          <ListChecks size={16} /> <span className="wide-only">Things my twin knows</span><span className="phone-only">Twin knows</span> <b>{approved.length}</b>
        </button>
        {proposals.length > 0 && (
          <button role="tab" aria-selected={tab === "review"} className={tab === "review" ? "on" : ""} onClick={() => setTab("review")}>
            <Inbox size={16} /> Review before sharing <b className="hot">{proposals.length}</b>
          </button>
        )}
        <button role="tab" aria-selected={tab === "face"} className={tab === "face" ? "on" : ""} onClick={() => setTab("face")}>
          <Smile size={16} /> Face
        </button>
      </div>

      {tab === "questions" && (
        <>
          <QuickQuestions key={ask} first={ask} />
          <CoachCard trigger="pre_introduction agent" />
          <VoiceChoice key={user?.studio?.voice_adjustment || "original"} />
        </>
      )}
      {tab === "traits" &&
        (groups.length ? (
          groups.map((g) => (
            <section key={g.id} className="trait-group">
              <h4 aria-level={3}>
                {g.icon} {g.label}
              </h4>
              <div className="trait-grid">
                {g.items.map((m) => (
                  <TraitCard key={m.id + m.version + (refining === m.id ? "-edit" : "")} m={m} startEditing={refining === m.id} />
                ))}
              </div>
            </section>
          ))
        ) : (
          <Empty icon="✦" title="Your twin doesn't know much yet">
            <p>Answer a few quick questions. Each answer shows up here, and you can change or forget it any time.</p>
            <button className="btn primary" onClick={() => setTab("questions")}>Answer a question</button>
          </Empty>
        ))}
      {tab === "face" && <FaceStudio />}
      {tab === "review" &&
        (proposals.length ? (
          <>
            <p className="fine">
              Your twin noticed these. Nothing is used until you approve it, and approved things stay private unless you
              make them shareable.
            </p>
            <div className="trait-grid">
              {proposals.map((m) => (
                <TraitCard key={m.id + m.version} m={m} />
              ))}
            </div>
          </>
        ) : (
          <Empty icon={<Check />} title="All caught up">
            <p>Nothing waiting for your review.</p>
          </Empty>
        ))}
    </Panel>
  );
}
