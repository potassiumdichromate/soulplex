import { TwinReview } from "./TwinReview";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  FastForward,
  Sparkles,
  Heart,
  RefreshCw,
  Flag,
  Ban,
  Coffee,
  Check,
  Lightbulb,
  Eye,
  Compass,
  UserRound,
  Search,
  MessageCircle,
  Lock,
  Send,
  Mail,
} from "lucide-react";
import { api, ApiError, VENUES, DIM_LABEL, MODE_LABEL, type Experience, type DirectMessage } from "../api";
import { useStore } from "../store";
import { Panel, Head } from "./Shell";
import { Wisp, Empty, Typing, timeAgo } from "../ui";
import { ExploreButton } from "./Home";
import { withWorld } from "../world/WorldCanvas";
import { useIslandActivity, placeOf } from "../islandFeed";
import { LiveDates } from "./LiveDates";
import { ProfileSheet } from "./Discover";
import { seeking, vitals, PROMPTS } from "../about";
import { headUrl, bodyColors } from "../faces";
import { DateScene, readingTime, type Actor } from "../scene";
import { isRevealed, toMeet, veil } from "../met";
import { useDraft } from "../drafts";
import { EmailMe } from "./EmailMe";
import { CoachCard } from "./Studio";

const replayed = new Set<string>();

const MOOD_ICON: Record<string, string> = {
  relaxed: "😌", "warming up": "🙂", "opening up": "💗", hopeful: "✨", curious: "🧐", playful: "😄", thoughtful: "🤔",
  content: "😊", animated: "🤩", engaged: "🎓", warm: "🥰", cheerful: "😀", surprised: "😮", connected: "🤝",
  excited: "🤗", focused: "🧑‍🍳", laughing: "😂", proud: "😎", nostalgic: "🥲", sweet: "🍨", intrigued: "👀",
  spirited: "😤", moved: "🥹", calm: "🌅", dreamy: "💭", tender: "🫶", wonder: "🤩", reflective: "🌌",
  vulnerable: "🕯️", competitive: "🏆", "good-humoured": "😅", cheeky: "😏",
};

const STATUS_TABS: [string, string][] = [
  ["", "All"],
  ["invited", "Invitations"],
  ["running", "Live now"],
  ["waiting", "Your turn"],
  ["mutual", "Profiles shared"],
  ["chat", "Chats"],
  ["completed", "Finished"],
];

/** The words every consent step repeats. */
const UNSEEN = "A profile the other person has seen can't be unseen, even if you withdraw later.";

/** Before both share, the other twin goes by its alias. After, it is "Sara's twin". */
const twinName = (s: Experience) => (s.partner.anonymous === false ? s.partner.name + "'s twin" : s.partner.name);
/** The person behind the other twin: unnamed until both share. */
const personName = (s: Experience) => (s.partner.anonymous === false ? s.partner.name : "the other person");
/** Step one is waiting for this member's choice. */
const yourTurn = (s: Experience) => s.status === "completed" && !s.stale && !!s.can_connect && s.mine.decision === "pending";

type Page = { items: Experience[]; total: number; offset: number; limit: number };

function stageNow(s: Experience) {
  if (s.status === "queued") return { label: "On the way", idx: -1 };
  if (s.status === "running") {
    // What the server says has really been spoken, never a guess from the clock.
    const said = s.progress ?? 0;
    const idx = Math.min(3, Math.floor(said / 2));
    return { label: said ? `${said} of 8 messages · ${VENUES[s.venue]?.stages[idx]?.title}` : "Settling in", idx };
  }
  if (s.status === "completed") return { label: "All 4 steps done", idx: 4 };
  return { label: "", idx: -1 };
}

function DateRow({ s }: { s: Experience }) {
  const { user, go } = useStore();
  const t = VENUES[s.venue];
  const a = s.output?.assessment;
  const st = stageNow(s);
  return (
    <button className="drow" onClick={() => go("dates", s.id)}>
      <span className="pair">
        <Wisp hue={user!.hue} size={36} self face={user!.face} seed={user!.id} />
        <Wisp hue={s.partner.hue} size={36} face={s.partner.face} seed={s.partner.id} gender={s.partner.gender} />
      </span>
      <span className="drow-main">
        <strong>
          {s.partner.name}
          {s.incoming && <em className="from"> · invited you</em>}
        </strong>
        <small>
          <span className="type-chip">
            {t?.icon} {t?.name}
          </span>{" "}
          · 📍 {placeOf(s.venue, s.spot)} · {timeAgo(s.created)}
        </small>
        {(s.status === "running" || s.status === "queued" || s.status === "completed") && !s.stale && (
          <span className="steps-mini" aria-label={st.label}>
            {[0, 1, 2, 3].map((i) => (
              <i key={i} className={i < st.idx || st.idx === 4 ? "done" : i === st.idx ? "now" : ""} />
            ))}
            <b>{st.label}</b>
          </span>
        )}
      </span>
      <span className="drow-end">
        {s.status === "invited" ? (
          <span className="tag love">{s.incoming ? "Respond" : "Awaiting"}</span>
        ) : s.status === "declined" ? (
          <span className="tag">Declined</span>
        ) : s.status === "queued" || s.status === "running" ? (
          <span className="tag live-tag">
            <span className="live on" /> Live
          </span>
        ) : s.status === "failed" ? (
          <span className="tag warn">Didn't happen</span>
        ) : s.chat === "open" ? (
          <span className="tag love">
            <MessageCircle size={12} /> Chat open
          </span>
        ) : s.stale ? (
          <span className="tag">Outdated</span>
        ) : isRevealed(s) ? (
          <span className="tag love">
            <Heart size={12} /> Profiles shared
          </span>
        ) : s.chat === "closed" ? (
          <span className="tag">Closed</span>
        ) : a?.shared?.length ? (
          <span className="tag">✓ {a.shared[0]}</span>
        ) : null}
        {yourTurn(s) && <small className="your-turn-dot">Your turn</small>}
      </span>
    </button>
  );
}

/** Live dates across all islands; tapping one flies the camera there, beside the panel. */
function LiveIslands() {
  const d = useIslandActivity();
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => {
    withWorld((w) => {
      if (sel) {
        w.setMode("date");
        if (w.focusCouple(sel, 2.4)) return;
      }
      w.focusCouple(null);
      w.setMode("calm");
    });
  }, [sel]);
  useEffect(() => () => withWorld((w) => w.focusCouple(null)), []);
  useEffect(() => {
    if (sel && d && !d.live.some((l) => l.id === sel)) setSel(null);
  }, [d, sel]);
  return <LiveDates d={d} island={null} selected={sel} onSelect={setSel} />;
}

function DateList() {
  const { scenes, go } = useStore();
  const [view, setView] = useState<"mine" | "live">("mine");
  const island = useIslandActivity();
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState<Page | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [items, setItems] = useState<Experience[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const PAGE = 20;

  const fetchPage = (offset: number) =>
    api<Page>("/dates?" + new URLSearchParams({ q, status, type, offset: String(offset), limit: String(PAGE) }).toString());

  // first page: refresh when filters change or when any date changes state
  const signature = scenes.map((s) => s.id + s.status + s.mine.decision + isRevealed(s) + s.chat).join("|");
  useEffect(() => {
    const t = setTimeout(() => {
      fetchPage(0)
        .then((p) => {
          setPage(p);
          setItems(p.items);
          setFailed(false);
        })
        .catch(() => setFailed(true));
    }, 200);
    return () => clearTimeout(t);
  }, [q, status, type, signature, retry]);

  const counts = {
    live: scenes.filter((s) => s.status === "running" || s.status === "queued").length,
    turn: scenes.filter(yourTurn).length,
    invites: scenes.filter((s) => s.incoming && s.status === "invited").length,
    revealed: scenes.filter(isRevealed).length,
    chats: scenes.filter((s) => s.chat === "open").length,
  };

  // Nothing has happened yet: explain what will, instead of six zeros and an empty filter bar.
  const fresh = !!page && page.total === 0 && !status && !type && !q;
  const tiles: [string, number, string][] = [
    ["waiting", counts.turn, "waiting for your words"],
    ["invited", counts.invites, "invitations"],
    ["running", counts.live, "live right now"],
    ["mutual", counts.revealed, "profiles shared"],
    ["chat", counts.chats, "open chats"],
  ];

  return (
    <Panel wide>
      <Head eyebrow="Twin dates" title={<>Where your twin <em>has been.</em></>}>
        {!fresh && <ExploreButton />}
      </Head>
      <div className="seg dview">
        <button className={view === "mine" ? "on" : ""} onClick={() => setView("mine")}>
          My twin's dates
        </button>
        <button className={view === "live" ? "on" : ""} onClick={() => setView("live")}>
          {!island || island.simulated ? "Watch demo dates" : `Dates on the islands · ${island.active}`}
        </button>
      </div>
      {view === "live" ? (
        <LiveIslands />
      ) : (
      <>
      {!fresh && <>
      {tiles.some(([, n]) => n > 0) && (
      <div className="dstats">
        {tiles.filter(([, n]) => n > 0).map(([k, n, label]) => (
          <button key={k} className={status === k ? "on" : ""} onClick={() => setStatus(status === k ? "" : k)}>
            <b>{n}</b>
            <span>{label}</span>
          </button>
        ))}
      </div>
      )}

      <div className="dtools">
        <div className="searchbar">
          <Search size={17} />
          <input id="dates-q" aria-label="Search by twin or name" placeholder="Search by twin or name…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select id="dates-type" aria-label="Date type" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">All date types</option>
          {Object.entries(VENUES).map(([id, t]) => (
            <option key={id} value={id}>
              {t.icon} {t.name}
            </option>
          ))}
        </select>
      </div>
      <div className="tabs scroll">
        {STATUS_TABS.map(([k, l]) => (
          <button key={k} className={status === k ? "on" : ""} onClick={() => setStatus(k)}>
            {l}
          </button>
        ))}
      </div>
      </>}

      {failed && !page ? (
        <Empty icon={<Coffee />} title="Couldn't load your dates">
          <p>Check your connection and try again. Nothing was lost.</p>
          <button className="btn primary" onClick={() => setRetry((n) => n + 1)}>Try again</button>
        </Empty>
      ) : !page ? (
        <div className="skeleton-list" role="status" aria-label="Loading your dates">
          <i /><i /><i />
        </div>
      ) : fresh ? (
        <section className="first-date">
          <Coffee />
          <h3 aria-level={2}>Your twin's first coffee is waiting</h3>
          <ol>
            <li><b>It asks someone out.</b> Their owner says yes first.</li>
            <li><b>They have coffee.</b> A short chat, using only what you each marked for dates.</li>
            <li><b>You watch it back.</b> Then you both decide whether to share your profiles.</li>
          </ol>
          <ExploreButton big />
          <button className="link" onClick={() => go("discover")}>Or choose someone yourself</button>
        </section>
      ) : !items.length ? (
        <Empty icon={<Coffee />} title={status === "invited" ? "No invitations right now" : "No dates match"}>
          <p>
            {status || type || q
              ? "Try another filter, or clear the search."
              : "Your twin hasn't been on a date yet. When you let it explore, it picks people who fit both ways and comes back with a conversation you can replay."}
          </p>
          {status || type || q ? (
            <button className="btn ghost" onClick={() => { setStatus(""); setType(""); setQ(""); }}>Clear filters</button>
          ) : (
            <ExploreButton />
          )}
        </Empty>
      ) : (
        <>
          <div className="dlist">
            {items.map((s) => (
              <DateRow key={s.id} s={veil(s)} />
            ))}
          </div>
          <CoachCard trigger="pre_introduction pre_date" />
          <div className="dmore">
            <span className="fine">
              Showing {items.length} of {page.total}
            </span>
            {items.length < page.total && (
              <button
                className="btn ghost sm"
                disabled={loadingMore}
                onClick={async () => {
                  setLoadingMore(true);
                  try {
                    const p = await fetchPage(items.length);
                    setItems((x) => [...x, ...p.items]);
                    setPage(p);
                  } finally {
                    setLoadingMore(false);
                  }
                }}
              >
                Load {Math.min(PAGE, page.total - items.length)} more
              </button>
            )}
          </div>
        </>
      )}
      </>
      )}
    </Panel>
  );
}

/** Ask the same twin again. The server repeats every check, so this can also explain why it isn't possible any more. */
function Retry({ s }: { s: Experience }) {
  const { perform, busy, loadScenes, go } = useStore();
  if (s.incoming)
    return (
      <button className="btn ghost" onClick={() => go("discover")}>
        Find another date
      </button>
    );
  return (
    <button
      className="btn primary"
      disabled={busy}
      onClick={() =>
        perform(async () => {
          const next = await api("/scenes", "POST", { partner_id: s.partner.id, venue: s.venue, waive: !!s.waived });
          await loadScenes();
          go("dates", next.id);
        })
      }
    >
      <RefreshCw size={16} /> {busy ? "One moment…" : "Try this date again"}
    </button>
  );
}

/** What to expect while the twins talk. If it drags on, say whether dates are running at all. */
function WaitNote({ s }: { s: Experience }) {
  const [late, setLate] = useState<"" | "slow" | "paused">("");
  useEffect(() => {
    let live = true;
    const since = Date.now();
    const check = async () => {
      if (document.hidden || Date.now() - since < 60000) return;
      const health = await api("/health").catch(() => null);
      if (live && health) setLate(health.worker === "ok" ? "slow" : "paused");
    };
    const id = setInterval(check, 15000);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [s.id, s.status]);
  return (
    <p className="fine" role="status">
      {late === "paused"
        ? s.status === "queued"
          ? "Dates are paused for the moment. Yours is saved and will start when they're running again."
          : "Dates are paused for the moment. If yours was interrupted, you can start it again from here."
        : late === "slow"
          ? "This one is taking a while. It's still in progress, and you don't need to wait here."
          : "You can leave this page. We'll tell you here when your twin is back."}
    </p>
  );
}

function Process({ s, stage }: { s: Experience; stage: number }) {
  const t = VENUES[s.venue];
  return (
    <section className="process">
      <div className="process-type">
        <span className="pt-icon">{t.icon}</span>
        <div>
          <strong>{t.name}</strong>
          <small>
            📍 {placeOf(s.venue, s.spot)} · {MODE_LABEL[t.mode]} · {t.tag}
          </small>
        </div>
      </div>
      <ol className="steps">
        {t.stages.map((st, i) => (
          <li key={st.title} className={i < stage ? "done" : i === stage ? "now" : ""}>
            <i>{i < stage ? <Check size={12} /> : st.icon}</i>
            <span>{st.title}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

const COVERED: Record<string, string> = {
  high: "Your twins had plenty to go on.",
  medium: "Your twins had some things to go on.",
  low: "Your twins had little to go on yet, so read this lightly.",
};

const unstop = (text: string) => text.replace(/[.\s]+$/, "");

/** Both said yes. The profile waits behind one tap, so meeting someone feels like it, and isn't open on a shared screen. */
function Meet({ s }: { s: Experience }) {
  const { user, meet } = useStore();
  return (
    <div className="meet reveal">
      <span className="arrival-pair" aria-hidden="true">
        <Wisp hue={user!.hue} size={66} self face={user!.face} seed={user!.id} />
        <i><Heart size={20} /></i>
        <Wisp hue={s.partner.hue} size={66} face={s.partner.face} seed={s.partner.id} />
      </span>
      <h3>You both said yes.</h3>
      <p>Behind {s.partner.alias || "that twin"} is a real person who chose to share with you too.{s.other.noted ? " They left you a note." : ""}</p>
      <button className="btn primary" onClick={() => {
        meet(s.id);
        // the profile is taller than this card: keep it, not what follows it, in view
        requestAnimationFrame(() => document.querySelector(".revealed-profile")?.scrollIntoView({ block: "center" }));
      }}>
        See who it is
      </button>
    </div>
  );
}

/** What matters before deciding, short enough to read in one look. Everything else is in the full recap. */
function RecapTop({ s }: { s: Experience }) {
  const { user } = useStore();
  const a = s.output.assessment!;
  const both = s.click?.shared?.[0];
  const ask = a.explore?.[0];
  const differ = a.differ?.[0]; // only what the conversation really showed, so often there is none
  const line = s.moment != null ? s.output.dialogue?.[s.moment] : undefined;
  const cafe = VENUES[s.venue]?.venue === "cafe";
  return (
    <section className="recap-top reveal">
      <span className="eyebrow">{cafe ? "The first coffee" : VENUES[s.venue]?.name}</span>
      <h3>{a.shared.length ? <>They found <em>something to talk about.</em></> : <>Not much in common <em>came up this time.</em></>}</h3>
      {!a.shared.length && <p>That's a fair result. You can pass, or meet anyway if something they said stayed with you.</p>}
      {line && (
        <figure className="moment">
          <figcaption>The moment that stood out</figcaption>
          <blockquote>{line.text}</blockquote>
          <small>{line.speaker_id === user!.id ? "Your twin" : twinName(s)}</small>
        </figure>
      )}
      {a.shared.length > 0 && (
        <>
          <h4>What brought you together</h4>
          <div className="chips">
            {a.shared.map((x) => <span key={x} className="chip mint">✓ {x}</span>)}
          </div>
        </>
      )}
      {both && (
        <dl aria-label="On the same subject">
          <div><dt>You</dt><dd>{both.yours}</dd></div>
          <div><dt>Them</dt><dd>{both.theirs}</dd></div>
        </dl>
      )}
      {differ && <div className="to-differ"><h4>Where you might differ</h4><p>{differ}</p></div>}
      {ask && <div className="to-explore"><h4>What to ask next</h4><p>{ask}</p></div>}
      <p className="fine">Based only on what you both chose to share. A conversation aid, not a verdict.</p>
    </section>
  );
}

/** The recap, in words only: what came up, what to explore, and your own twin's view. */
function Recap({ s }: { s: Experience }) {
  const a = s.output.assessment!;
  const click = s.click;
  const dims = a.dimensions ?? [];
  const explore = a.explore ?? [];
  const summary = a.summary || s.output.summary;
  return (
    <section className="resonance reveal">
      {click && (
        <div className="why-click">
          <h3>{click.title}</h3>
          <p className="fine">{click.note}</p>
          {click.shared.map((item) => (
            <p key={item.yours}><b>In common:</b> {item.yours} <span className="fine">They said: {item.theirs}</span></p>
          ))}
          {!click.shared.length && <p>No approved fact in common yet. That is unknown, not a poor match.</p>}
          {click.differences.map((item) => (
            <p key={item.yours}><b>A difference, not a flaw:</b> you shared “{unstop(item.yours)}”.</p>
          ))}
        </div>
      )}
      <div className="res-top">
        <div>
          <h3>How the conversation went</h3>
          {summary && <p>{summary}</p>}
          <p className="fine">
            Based only on what you both chose to share. {a.confidence && COVERED[a.confidence]} A conversation aid, not a verdict.
          </p>
          {a.shared.length > 0 && (
            <div className="chips">
              {a.shared.map((x) => (
                <span key={x} className="chip mint">
                  ✓ {x}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
      {dims.length > 0 && (
        <div className="dims">
          {dims.map((d, i) => (
            <div key={d.name} className={"dim" + (d.known ? "" : " unknown")} style={{ animationDelay: i * 90 + "ms" }}>
              <div className="dim-head">
                <span>{DIM_LABEL[d.name] ?? d.name}</span>
                {!d.known && <small>not covered yet</small>}
              </div>
              <small>{d.note}</small>
            </div>
          ))}
        </div>
      )}
      {a.perspective && (
        <div className="learned">
          <div className="learn-card">
            <h4>
              <Eye size={15} /> What your twin learned about {twinName(s)}
            </h4>
            <ul>
              {a.perspective.learned_about_partner.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          </div>
          <div className="learn-card">
            <h4>
              <Sparkles size={15} /> What it noticed about you
            </h4>
            <ul>
              {a.perspective.noticed_about_you.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          </div>
          <div className="learn-card growth">
            <h4>
              <Lightbulb size={15} /> One thing to grow
            </h4>
            <p>{a.perspective.growth}</p>
          </div>
        </div>
      )}
      {explore.length > 0 && (
        <div className="explore">
          <h4>
            <Compass size={15} /> Worth talking about in person
          </h4>
          <ul>
            {explore.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </div>
      )}
      <p className="private-note">
        🔒 This recap is private to you. The other person sees their own twin's view.
      </p>
    </section>
  );
}

/** The limited profile, shown only after both chose to share. */
function RevealedProfile({ s }: { s: Experience }) {
  const [open, setOpen] = useState(false);
  const p = s.partner;
  const v = vitals(p.about).slice(0, 5);
  const prompt = p.about?.prompts?.[0];
  return (
    <div className="revealed-profile reveal">
      <div className="person-top" style={{ "--h": p.hue } as React.CSSProperties}>
        <Wisp hue={p.hue} size={76} name={p.name} face={p.face} seed={p.id} gender={p.gender} />
        <div>
          <h3>
            {p.name}
            {p.age ? `, ${p.age}` : ""}
          </h3>
          <span>
            {p.city} · looking for {seeking(p.intent)}
          </span>
        </div>
      </div>
      {s.other.contribution && (
        <blockquote className="their-note"><small>{p.name} left you a note</small>{s.other.contribution}</blockquote>
      )}
      {v.length > 0 && (
        <div className="vitals">
          {v.map((x) => (
            <span key={x.text}>
              {x.icon} {x.text}
            </span>
          ))}
        </div>
      )}
      {prompt && (
        <div className="prompt-card small">
          <small>{PROMPTS[prompt.id]}</small>
          <p>{prompt.answer}</p>
        </div>
      )}
      <button className="link" onClick={() => setOpen(true)}>
        <UserRound size={13} /> View {p.name}'s profile
      </button>
      {open && <ProfileSheet c={p} onClose={() => setOpen(false)} />}
    </div>
  );
}

/** First lines to edit and send, from what both twins brought up. Tapping one only fills the box. */
function openers(s: Experience) {
  const themes = (s.output?.assessment?.shared ?? []).slice(0, 2).map((t) => t.toLowerCase());
  return [
    ...themes.map((t) => `Our twins both brought up ${t}. What's your version?`),
    "How close did your twin get to the real you?",
  ];
}

/** The private chat. It works only while `chat` is "open". */
function ChatBox({ s }: { s: Experience }) {
  const { perform, busy, loadScenes } = useStore();
  const [list, setList] = useState<DirectMessage[] | null>(null);
  const [text, setText] = useDraft("chat:" + s.id);
  const [lost, setLost] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    let alive = true;
    const load = () =>
      api<DirectMessage[]>("/scenes/" + s.id + "/messages")
        .then((x) => alive && (setList(x), setLost(false)))
        .catch((e) => {
          if (!alive) return;
          // Closed or gone on the other side: show that at once. Anything else is the connection.
          if (e instanceof ApiError && e.status >= 400 && e.status < 500) void loadScenes().catch(() => {});
          else setLost(true);
        });
    load();
    const id = setInterval(() => void (document.hidden || load()), 2500);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [s.id, loadScenes]);
  const n = list?.length ?? 0;
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight, behavior: "smooth" });
  }, [n]);
  const send = () =>
    perform(async () => {
      const m = await api<DirectMessage>("/scenes/" + s.id + "/messages", "POST", { text: text.trim() });
      setList((l) => [...(l ?? []), m]);
      setText("");
    });
  return (
    <div className="private-chat">
      <h4>
        <MessageCircle size={15} /> Private chat with {s.partner.name}
      </h4>
      <div className="chat" ref={box} aria-live="polite">
        {!list ? (
          <p className="fine">{lost ? "Can't reach the chat right now. Trying again…" : "Opening the chat…"}</p>
        ) : !list.length ? (
          <div className="openers">
            <p className="fine">You both said yes. Start with something your twins found:</p>
            {openers(s).map((line) => (
              <button key={line} type="button" onClick={() => { setText(line); field.current?.focus(); }}>{line}</button>
            ))}
          </div>
        ) : (
          list.map((m) => (
            <div key={m.id} className={"bubble " + (m.mine ? "user" : "assistant")}>
              {m.text}
            </div>
          ))
        )}
      </div>
      <div className="composer">
        <textarea
          ref={field}
          aria-label={"Message to " + s.partner.name}
          placeholder="Write a message…"
          maxLength={2000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && text.trim() && !busy) {
              e.preventDefault();
              send();
            }
          }}
        />
        <div className="composer-row">
          <small className="fine" role={lost ? "status" : undefined}>{lost && list ? "Connection lost. Your words are kept here, and we're trying again." : "Messages are moderated. Meet somewhere public the first time."}</small>
          <button className="btn primary sm" disabled={busy || !text.trim()} onClick={send}>
            <Send size={14} /> Send
          </button>
        </div>
      </div>
    </div>
  );
}

/** "Withdraw", with a confirm that repeats what can't be undone. */
function Withdraw({ s, label = "Withdraw" }: { s: Experience; label?: string }) {
  const { perform, busy, loadScenes } = useStore();
  const [ask, setAsk] = useState(false);
  return ask ? (
    <div className="confirm-box" role="alertdialog" aria-label="Withdraw from this introduction">
      <p>
        <b>Withdraw?</b> {isRevealed(s) ? "Your profiles stop showing to each other and any chat closes for good." : "Your choice to share is cancelled."}{" "}
        {UNSEEN}
      </p>
      <div className="decide">
        <button
          className="btn danger sm"
          disabled={busy}
          onClick={() =>
            perform(async () => {
              await api("/scenes/" + s.id + "/withdraw", "POST");
              await loadScenes();
              setAsk(false);
            }, "Withdrawn. Nothing more is shared from this date.")
          }
        >
          Withdraw
        </button>
        <button className="btn ghost sm" onClick={() => setAsk(false)}>
          Keep it
        </button>
      </div>
    </div>
  ) : (
    <button className="link" onClick={() => setAsk(true)}>
      {label}
    </button>
  );
}

function AfterMeeting({ s }: { s: Experience }) {
  const { perform, busy, loadScenes } = useStore();
  const fb = s.mine.feedback || {};
  const [met, setMet] = useState(Boolean(fb.met));
  const [accurate, setAccurate] = useState(Boolean(fb.represented_accurately));
  const [again, setAgain] = useState(fb.wants_second_date === true ? "yes" : fb.wants_second_date === false ? "no" : "unknown");
  return (
    <details className="feedback">
      <summary>After you meet · Private feedback</summary>
      <label className="check">
        <input type="checkbox" checked={met} onChange={(e) => setMet(e.target.checked)} /> We met
      </label>
      <label className="check">
        <input type="checkbox" checked={accurate} onChange={(e) => setAccurate(e.target.checked)} /> My twin represented me accurately
      </label>
      <label>
        Would you like another date?
        <select value={again} onChange={(e) => setAgain(e.target.value)}>
          <option value="unknown">Not sure / prefer not to say</option>
          <option value="yes">Yes</option>
          <option value="no">No</option>
        </select>
      </label>
      <button
        className="btn ghost sm"
        disabled={busy}
        onClick={() =>
          perform(async () => {
            await api("/scenes/" + s.id + "/feedback", "POST", {
              met,
              represented_accurately: accurate,
              wants_second_date: again === "unknown" ? null : again === "yes",
            });
            await loadScenes();
          }, "Private meeting feedback saved.")
        }
      >
        Save feedback
      </button>
    </details>
  );
}

/** Step two: after seeing each other's profiles, each chooses "Start a private chat". */
function ChatStep({ s }: { s: Experience }) {
  const { perform, busy, loadScenes } = useStore();
  const choose = (start: boolean) =>
    perform(
      async () => {
        await api("/scenes/" + s.id + "/chat", "POST", { start });
        await loadScenes();
      },
      // If they've already chosen it, the store announces the open chat instead.
      start ? (s.other.chat ? "" : "Saved. The chat opens if they choose it too.") : "Taken back. Nothing was opened.",
    );
  if (s.chat === "open") return <ChatBox s={s} />;
  if (s.stale) return <p className="fine">Something shared on this date changed, so a chat can't start from it.</p>;
  return (
    <div className="chat-step">
      {s.mine.chat ? (
        <>
          <p>
            <Check size={14} /> You chose to start a private chat. <b>Waiting for them to choose too.</b>
          </p>
          <div className="decide">
            <EmailMe label="Email me when the chat opens" />
            <button className="btn ghost sm" disabled={busy} onClick={() => choose(false)}>
              Take it back
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="fine">
            {s.other.chat ? `${s.partner.name} chose to start a private chat. ` : ""}
            The chat opens only when you both choose it.
          </p>
          <div className="decide">
            <button className="btn primary" disabled={busy} onClick={() => choose(true)}>
              <MessageCircle size={16} /> Start a private chat
            </button>
          </div>
        </>
      )}
    </div>
  );
}

/** Step one: share the limited profile if they agree too, or pass. */
function ShareStep({ s }: { s: Experience }) {
  const { user, perform, busy, loadScenes } = useStore();
  const [words, setWords] = useDraft("note:" + s.id, s.mine.contribution);
  const decide = (decision: "accept" | "pass" | "pending") =>
    perform(
      async () => {
        const now = await api<Experience>("/scenes/" + s.id + "/participation", "PUT", {
          reviewed: true,
          contribution: words.trim(),
          decision,
          next_step: s.mine.next_step === "public_cafe" ? "public_cafe" : "video",
        });
        await loadScenes();
        if (decision === "accept" && isRevealed(now)) return "You both said yes.";
      },
      decision === "accept"
        ? "Saved. Your profile shows only if they choose to share too."
        : decision === "pass"
          ? "Got it. Nothing was shared."
          : "Your note is saved.",
    );
  if (s.mine.decision === "accept")
    return (
      <div className="share-step">
        <p>
          <Check size={14} /> You chose to share your limited profile.{" "}
          {s.other.decision === "pass" ? <b>They chose not to share this time.</b> : <b>Waiting for them to choose too.</b>}
        </p>
        {s.other.decision !== "pass" && <EmailMe label="Email me if they say yes too" />}
        <p className="fine">{UNSEEN}</p>
        <Withdraw s={s} label="Cancel my choice" />
      </div>
    );
  if (s.mine.decision === "pass")
    return <p className="fine">You passed on this one. Nothing about you was shared.</p>;
  if (!s.can_connect) return null;
  return (
    <div className="share-step">
      <h3>Your twins have met. Would you like to?</h3>
      <p className="fine">
        If you both choose to share, each of you sees the other's {user?.photo_uploads ? "photo, " : ""}first name, age, city, intention and public
        About details. Nothing else, and never contact details.
      </p>
      <p className="note-ask"><b>Leave a note, if you like.</b> {s.output.question}</p>
      <textarea
        aria-label="A note for them (optional)"
        placeholder="They'll read it only if you both say yes. No contact details."
        value={words}
        maxLength={800}
        onChange={(e) => setWords(e.target.value)}
      />
      <div className="decide">
        <button className="btn primary" disabled={busy} onClick={() => decide("accept")}>
          <Heart size={16} /> Share my limited profile if they agree too
        </button>
        <button className="btn ghost" disabled={busy} onClick={() => decide("pass")}>
          Not for me
        </button>
        {words.trim() !== s.mine.contribution.trim() && (
          <button className="btn ghost" disabled={busy} onClick={() => decide("pending")}>
            Save note
          </button>
        )}
      </div>
      <p className="unseen-note">
        <Lock size={13} /> {UNSEEN}
      </p>
    </div>
  );
}

/** Everything after the conversation: consent steps (café dates only), feedback and safety. */
function NextSteps({ s }: { s: Experience }) {
  const { perform, busy, loadScenes, go } = useStore();
  const [reportOpen, setReportOpen] = useState(false);
  const [blockAsk, setBlockAsk] = useState(false);
  const [report, setReport] = useDraft("report:" + s.id);
  const revealed = isRevealed(s);
  return (
    <section className="your-turn">
      {s.chat === "closed" ? (
        <div className="closed-note">
          <h3>This chat is closed</h3>
          <p className="fine">
            Someone withdrew, blocked or stopped sharing, so the profiles no longer show and the chat can't reopen.
          </p>
        </div>
      ) : toMeet(s) ? (
        <Meet s={s} />
      ) : revealed || s.chat === "open" ? (
        <>
          <h3>{s.chat === "open" ? "You're talking" : "You both shared your profiles"}</h3>
          {revealed && <RevealedProfile s={s} />}
          <ChatStep s={s} />
          <AfterMeeting s={s} />
          <div className="withdraw-row">
            <Withdraw s={s} />
            <small className="fine">Withdraw at any time: the profiles stop showing and the chat closes.</small>
          </div>
        </>
      ) : s.stale ? null : !s.introducible ? (
        <div className="twins-only">
          <h3>This date stays between the twins</h3>
          <p className="fine">
            Only café dates (Coffee Date and Board Game Café) can lead to an introduction. Nobody's profile is shared
            from this one.
          </p>
        </div>
      ) : (
        <ShareStep s={s} />
      )}
      {!s.stale && (
        <>
          <TwinReview key={s.id} s={s} />
          <CoachCard trigger="post_date cafe_bill" />
        </>
      )}
      <div className="safety">
        <button className="link" onClick={() => setReportOpen(!reportOpen)}>
          <Flag size={13} /> Report
        </button>
        {blockAsk ? (
          <span className="confirm-inline">
            Block {s.partner.name}? Any chat between you closes and your twins won't meet. You can undo this in Settings.
            <button
              className="btn danger sm"
              onClick={() =>
                perform(async () => {
                  await api("/blocks/" + s.partner.id, "POST");
                  await loadScenes();
                  go("dates");
                }, "Blocked.")
              }
            >
              Block
            </button>
            <button className="link" onClick={() => setBlockAsk(false)}>
              Cancel
            </button>
          </span>
        ) : (
          <button className="link" onClick={() => setBlockAsk(true)}>
            <Ban size={13} /> Block
          </button>
        )}
      </div>
      {reportOpen && (
        <div className="report">
          <p className="fine">A person on the Soulplex team reads every report. {s.partner.anonymous === false ? s.partner.name : "The other person"} isn't told. If anyone is in danger now, call your local emergency number first.</p>
          <textarea
            aria-label="Report concern"
            placeholder="What happened? Say as much or as little as you like."
            maxLength={1000}
            value={report}
            onChange={(e) => setReport(e.target.value)}
          />
          <button
            className="btn ghost sm"
            disabled={busy || report.length < 5}
            onClick={() =>
              perform(async () => {
                await api("/reports", "POST", { target_id: s.partner.id, reason: report });
                setReport("");
                setReportOpen(false);
              }, "Thank you. The team has your report. You can also block them here.")
            }
          >
            Send report
          </button>
        </div>
      )}
    </section>
  );
}

function Invitation({ s }: { s: Experience }) {
  const { perform, busy, loadScenes } = useStore();
  const v = VENUES[s.venue];
  const respond = (accept: boolean) =>
    perform(
      async () => {
        await api("/scenes/" + s.id + "/respond", "POST", { accept });
        await loadScenes();
      },
      accept ? "Accepted. Your twin is on its way." : "Declined. Nothing was shared.",
    );
  return (
    <section className="invite reveal">
      <div className="invite-card">
        <span className="invite-stamp">💌 Invitation</span>
        <h3>
          {s.partner.name} has invited your twin: {v.icon} {v.name}
        </h3>
        <p className="fine">{v.blurb}</p>
        <p className="fine">
          {s.partner.city} · looking for {seeking(s.partner.intent)}
        </p>
        <div className="decide">
          <button className="btn primary" disabled={busy} onClick={() => respond(true)}>
            <Check size={16} /> Accept, let my twin go
          </button>
          <button className="btn ghost" disabled={busy} onClick={() => respond(false)}>
            No thanks
          </button>
        </div>
        <p className="fine">
          Your twin only shares what you marked shareable. Your name, age and profile stay private unless you both choose
          to share after a café date.
        </p>
      </div>
    </section>
  );
}

/** An optional, in-memory reflection. No API, storage or analytics receives this draft.
 * The complete replay has already been supplied to this authenticated client.
 * This is an owner exercise, never a blinded research result. */
function FirstReply({prompt, reply, play, skip}:{
  prompt:string; reply:string; play:()=>void; skip:()=>void;
}){
  const [draft,write]=useState("");
  const [step,move]=useState<"choose"|"answer"|"compare">("choose");
  const title=useRef<HTMLHeadingElement>(null);
  useEffect(()=>{
    if(step==="choose") return;
    title.current?.focus({preventScroll:true});
    title.current?.scrollIntoView({block:"nearest"});
  },[step]);
  return <section className="first-reply">
    <span className="eyebrow">Private replay</span>
    <h3 tabIndex={-1} ref={title}>{step==="choose"?"Your twin is back":step==="answer"?"What would you say?":"How close was that?"}</h3>
    {step==="choose"?<>
      <p>Watch the conversation or try answering one message before seeing your twin’s reply.</p>
      <button className="btn primary" onClick={play}>Play the date</button>
      <button className="btn ghost" onClick={()=>move("answer")}>Try a reply first</button>
    </>:<>
      <div className="reply-note"><b>From the other twin</b><p>{prompt}</p></div>
      {step==="answer"?<>
        <label>Your reply
          <textarea value={draft} maxLength={360} rows={3} onChange={e=>write(e.target.value)}
            placeholder="Say it your way…" autoComplete="off" spellCheck={false}/>
        </label>
        <small>Only on this screen. Soulplex won’t send or save what you type.</small>
        <button className="btn primary" disabled={!draft.trim()} onClick={()=>move("compare")}>Show my twin’s reply</button>
      </>:<>
        <div className="reply-note"><b>You</b><p>{draft}</p></div>
        <div className="reply-note twin"><b>Your twin</b><p>{reply}</p></div>
        <p>Did it match your tone and respect your limits? You can adjust its voice after the replay.</p>
      </>}
      <button className="btn ghost" onClick={play}>Clear and play the date</button>
    </>}
    <button className="link" onClick={skip}>Skip to the recap</button>
  </section>;
}

function DateDetail({ s }: { s: Experience }) {
  const { user, go } = useStore();
  const lines = s.output.dialogue ?? [];
  // The replay is for deciding. Once they have chosen, or are talking, it doesn't stand between them and the person.
  const animate = s.status === "completed" && !s.stale && s.mine.decision === "pending" && !isRevealed(s) && !replayed.has(s.id);
  const [started, start] = useState(false);
  const [reduced] = useState(()=>window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [paused, pause] = useState(reduced);
  useEffect(()=>{
    const stop=()=>{if(document.hidden)pause(true)};
    document.addEventListener("visibilitychange",stop);
    return ()=>document.removeEventListener("visibilitychange",stop);
  },[]);
  const firstReply = lines.findIndex((l,i)=>i>0 && l.speaker_id===user?.id && lines[i-1].speaker_id!==user?.id);
  const choosing = animate && !started && !s.mine.reviewed && !s.mine.feedback?.review_version && firstReply > 0;
  const [shown, setShown] = useState(animate ? (reduced ? 1 : 0) : lines.length);
  const stage = useRef<HTMLDivElement>(null);
  const talking = useRef(s.chat === "open");
  useEffect(() => {
    // Coming back to a chat opens at the chat, not at the top of a date they have already read.
    if (talking.current) requestAnimationFrame(() => document.querySelector(".private-chat")?.scrollIntoView({ block: "center" }));
  }, []);
  const arriving = s.status === "completed" && !s.stale && !choosing && !reduced && shown === 0 && lines.length > 0;
  const done = s.status === "completed" && shown >= lines.length;

  const saying = lines[shown - 1]?.text ?? "";
  useEffect(() => {
    if (choosing || s.stale || s.status!=="completed") return;
    if (shown >= lines.length) {
      if (s.status === "completed") replayed.add(s.id);
      return;
    }
    if (paused || document.hidden) return;
    const t = setTimeout(() => setShown((n) => n + 1), shown === 0 ? 4200 : readingTime(saying));
    return () => clearTimeout(t);
  }, [shown, lines.length, saying, s.status, s.id, choosing, s.stale, paused]);

  // The scene is what they came for: bring it into view when it starts, and the recap when it ends.
  const watching = s.status === "completed" && !s.stale && !choosing && !done;
  const watched = useRef(false);
  useEffect(() => {
    if (watching) watched.current = true;
    if (!watched.current) return;
    requestAnimationFrame(() => stage.current?.scrollIntoView({ behavior: reduced ? "instant" : "smooth", block: "nearest" }));
  }, [watching, reduced]);

  // drive the 3D scene (only once both sides have said yes to the date)
  const going = s.status !== "invited" && s.status !== "declined";
  useEffect(() => {
    if (!going)
      return withWorld((w) => {
        w.setMode("date");
        w.setDate(null);
        w.focusSpot(s.venue, s.spot ?? 0, 1);
      });
    withWorld((w) => {
      w.setMode("date");
      w.setDate({
        id: s.id,
        type: s.venue,
        spot: s.spot ?? 0,
        mode: VENUES[s.venue]?.mode,
        a: { id: user!.id, name: user!.name, hue: user!.hue, self: true, face: headUrl(user!.face, user!.id, user!.hue, user!.gender), ...bodyColors(user!.face, user!.id, user!.hue, user!.gender) },
        b: { id: s.partner.id, name: s.partner.name, hue: s.partner.hue, face: headUrl(s.partner.face, s.partner.id, s.partner.hue, s.partner.gender), ...bodyColors(s.partner.face, s.partner.id, s.partner.hue, s.partner.gender) },
        phase: "walking",
      });
    });
    return () => withWorld((w) => w.setDate(null));
  }, [s.id, s.venue, s.spot, going]);
  // the line just revealed also appears as a speech bubble over its speaker on the island
  useEffect(() => {
    if (shown < 1 || shown > lines.length || !going) return;
    const l = lines[shown - 1];
    withWorld((w) => w.say(s.id, l.speaker_id === user!.id ? "a" : "b", l.text));
  }, [shown, s.id, going]);
  useEffect(() => {
    const phase = s.status === "queued" ? "walking" : done ? "done" : "talking";
    withWorld((w) => w.updateDatePhase(phase));
  }, [s.status, done]);

  const v = VENUES[s.venue];
  const two: [Actor, Actor] = [
    { name: "Your twin", face: user!.face, seed: user!.id, hue: user!.hue, gender: user!.gender },
    { name: twinName(s), face: s.partner.face, seed: s.partner.id, hue: s.partner.hue, gender: s.partner.gender },
  ];
  const at = lines[Math.min(shown, lines.length) - 1];
  const longest = useMemo(() => lines.reduce((m, l) => (l.text.length > m.length ? l.text : m), ""), [lines]);
  const step = (n: number) => { pause(true); setShown((x) => Math.max(1, Math.min(lines.length, x + n))); };
  return (
    <Panel className={"date-panel" + (watching ? " watching-date" : "")}>
      <button className="back link" onClick={() => go("dates")}>
        <ArrowLeft size={15} /> All dates
      </button>
      <header className="date-head">
        {!watching && <div className="pair big">
          <Wisp hue={user!.hue} size={56} self name={user!.name} face={user!.face} seed={user!.id} />
          <span className="thread" style={{ "--a": user!.hue, "--b": s.partner.hue } as React.CSSProperties} />
          <Wisp hue={s.partner.hue} size={56} name={s.partner.name} face={s.partner.face} seed={s.partner.id} gender={s.partner.gender} />
        </div>}
        <div>
          <span className="eyebrow">
            {v.icon} {v.name}
            {s.incoming && " · they invited you"}
            {s.waived && !s.incoming && " · outside your usual filters"}
          </span>
          <h2>
            Your twin &amp; {twinName(s)}
          </h2>
          <small>
            {s.partner.anonymous === false && s.partner.age ? `${s.partner.age} · ` : ""}
            {s.partner.city} · <span className="intent">{s.partner.intent}</span>
            {s.partner.anonymous !== false && " · an anonymous twin"}
          </small>
        </div>
      </header>
      {going && !watching && s.partner.anonymous !== false && user!.alias && (
        <p className="fine code-names">Twins use code names until you both share. Yours is <b>{user!.alias.replace(/^Twin /, "")}</b>.</p>
      )}

      {choosing && <FirstReply prompt={lines[firstReply-1].text} reply={lines[firstReply].text}
        play={()=>{start(true);pause(reduced);if(reduced)setShown(1)}} skip={()=>{start(true);setShown(lines.length)}}/>}
      {going && s.status !== "completed" && s.status !== "failed" && (
        <Process
          s={s}
          stage={s.status === "running" ? stageNow(s).idx : -1}
        />
      )}
      {choosing ? null : s.status === "invited" && s.incoming ? (
        <Invitation s={s} />
      ) : s.status === "invited" ? (
        <div className="waiting">
          <div className="orbit">
            <Wisp hue={user!.hue} size={30} self face={user!.face} seed={user!.id} />
            <Wisp hue={s.partner.hue} size={30} face={s.partner.face} seed={s.partner.id} gender={s.partner.gender} />
          </div>
          <h3>Invitation sent to {twinName(s)}</h3>
          <p className="fine">Their owner reviews invitations personally. Your twins meet as soon as they accept.</p>
          <EmailMe />
        </div>
      ) : s.status === "declined" ? (
        <Empty icon={<Coffee />} title={s.incoming ? "You declined this invitation" : "They declined this time"}>
          <p>{s.incoming ? "Nothing was shared, and your twin didn't go." : "That's okay. Your twin will keep exploring."}</p>
          <button className="btn ghost" onClick={() => go("discover")}>
            Find someone else
          </button>
        </Empty>
      ) : s.stale ? (
        <>
          <Empty icon={<RefreshCw />} title="This recap is out of date">
            <p>
              Something shared on this date changed or was made private, so the conversation and recap are hidden. Any step
              that wasn't finished is cancelled.{s.chat === "open" ? " Your open chat still works." : ""}
            </p>
            <button className="btn ghost" onClick={() => go("discover")}>
              Start a fresh date
            </button>
          </Empty>
          {(s.chat === "open" || isRevealed(s) || s.chat === "closed") && <NextSteps s={s} />}
        </>
      ) : s.status === "failed" ? (
        <Empty icon={<RefreshCw />} title="This date didn't happen">
          <p>{s.error || "Something went wrong."}</p>
          <Retry s={s} />
        </Empty>
      ) : s.status !== "completed" ? (
        <div className="waiting">
          {s.status === "running" && <DateScene type={s.venue} place={placeOf(s.venue, s.spot)} two={two} phase="waiting" step={stageNow(s).idx} />}
          <h3>{s.status === "queued" ? "Your twins are walking over…" : "They're deep in conversation…"}</h3>
          <p className="fine">{v.blurb}</p>
          {s.status === "running" && (s.progress ?? 0) > 0 ? (
            <div className="date-progress" role="progressbar" aria-label="Conversation progress" aria-valuemin={0} aria-valuemax={8} aria-valuenow={s.progress}>
              <i style={{ width: `${((s.progress ?? 0) / 8) * 100}%` }} />
              <span>{s.progress === 8 ? "Writing up the recap" : `${s.progress} of 8 messages`}</span>
            </div>
          ) : <Typing />}
          <WaitNote s={s} />
          <EmailMe />
        </div>
      ) : (
        <>
          {watching && (
            <div ref={stage} className="watch">
              <DateScene type={s.venue} place={placeOf(s.venue, s.spot)} two={two} longest={longest}
                phase={arriving ? "arriving" : paused ? "paused" : "talking"}
                line={at && { who: at.speaker_id === user!.id ? 0 : 1, text: at.text, mood: at.mood, stage: at.stage ?? Math.floor((shown - 1) / 2) }}>
                <div className="sc-card">
                  <h3>{s.partner.anonymous === false ? "Two twins, saying hello" : "Two twins, two code names"}</h3>
                  {s.partner.anonymous !== false && <p>Neither knows who the other belongs to.</p>}
                  <button className="btn primary sm" onClick={() => setShown(1)}>Tap to begin</button>
                </div>
              </DateScene>
              <div className="sr" role="log" aria-live="polite" aria-label="Date conversation">
                {lines.slice(0, shown).map((l, i) => <p key={i}>{l.speaker_id === user!.id ? "Your twin" : l.speaker || twinName(s)}: {l.text}</p>)}
              </div>
              <section className="replay-actions sc-controls" aria-label="Replay controls">
                  {shown > 0 && <div>
                    <button className="btn ghost sm icon" aria-label="Previous message" disabled={shown < 2} onClick={() => step(-1)}><ChevronLeft size={18} /></button>
                    <button className="btn ghost sm" onClick={() => pause(!paused)}>{paused ? "Resume" : "Pause"}</button>
                    <button className="btn ghost sm icon" aria-label="Next message" onClick={() => step(1)}><ChevronRight size={18} /></button>
                    <span role="status">{shown} of {lines.length}</span>
                  </div>}
                  <button className="link skip" onClick={() => setShown(lines.length)}><FastForward size={14} /> Skip to the recap</button>
              </section>
            </div>
          )}
          {done && <div ref={stage} />}
          {done && s.output.assessment && <RecapTop s={s} />}
          {done && (
            <details className="transcript">
              <summary>Read the conversation · {lines.length} messages</summary>
              <button className="btn ghost sm" onClick={() => { start(true); pause(reduced); setShown(reduced ? 1 : 0); }}><RotateCcw size={14} /> Watch it again</button>
              <div className="dialogue" aria-label="Date conversation">
                {lines.map((l, i) => {
                  const mine = l.speaker_id === user!.id;
                  const st = l.stage ?? Math.floor(i / 2);
                  const header = i === 0 || (lines[i - 1].stage ?? Math.floor((i - 1) / 2)) !== st;
                  return (
                    <Fragment key={i}>
                      {header && v.stages[st] && (
                        <div className="stage-head">
                          <span>{v.stages[st].icon}</span> Step {st + 1} · {v.stages[st].title}
                        </div>
                      )}
                      <div className={"line " + (mine ? "mine" : "theirs")}>
                        <Wisp hue={mine ? user!.hue : s.partner.hue} size={30} self={mine} face={mine ? user!.face : s.partner.face} seed={mine ? user!.id : s.partner.id} gender={mine ? user!.gender : s.partner.gender} />
                        <div>
                          <small>
                            {mine ? "Your twin" : l.speaker || twinName(s)}
                            {l.mood && <em className="mood"> · {MOOD_ICON[l.mood] ?? ""} {l.mood}</em>}
                          </small>
                          <p>{l.text}</p>
                        </div>
                      </div>
                    </Fragment>
                  );
                })}
              </div>
            </details>
          )}
          {done && <NextSteps s={s} />}
          {done && s.output.assessment && (
            <details className="full-recap">
              <summary>Read the full recap</summary>
              <Recap s={s} />
            </details>
          )}
          {done && s.output.evidence && (
            <details className="evidence">
              <summary>
                <Check size={13} /> Approved details used for this date
              </summary>
              <ul>
                {s.output.evidence.map((e) => (
                  <li key={e.id}>
                    <b>{e.owner_id === user!.id ? "You" : twinName(s)}:</b> {e.content}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </Panel>
  );
}

export function Dates() {
  const { scenes, arg, go } = useStore();
  const fromStore = useMemo(() => scenes.find((x) => x.id === arg), [scenes, arg]);
  const [fetched, setFetched] = useState<Experience | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => {
    setFetched(null);
    setGone(false);
    if (!arg || fromStore) return;
    let alive = true;
    const load = () => api<Experience>("/scenes/" + arg).then((x) => alive && (setFetched(x), setGone(false)), (e) => alive && e instanceof ApiError && e.status === 404 && setGone(true));
    load();
    const id = setInterval(load, 3000); // older dates aren't in the live feed; poll them directly
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [arg, fromStore?.id]);
  const s = fromStore ?? (fetched?.id === arg ? veil(fetched) : null);
  useEffect(() => {
    if (!arg)
      withWorld((w) => {
        w.setDate(null);
        w.setMode("calm");
      });
  }, [arg]);
  if (arg && s) return <DateDetail key={s.id} s={s} />;
  if (arg && gone)
    return (
      <Panel className="date-panel">
        <Empty icon={<Coffee />} title="This date isn't here any more">
          <p>A date closes for both people when either of them leaves or ends it. Nothing from it is shown to anyone.</p>
          <button className="btn ghost" onClick={() => go("dates")}>See my dates</button>
        </Empty>
      </Panel>
    );
  if (arg) return <Panel className="date-panel"><p className="fine">Opening the date…</p></Panel>;
  return <DateList />;
}
