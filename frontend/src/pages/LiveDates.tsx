import { DEMO_TALK } from "../demoTalk";
import { useMemo } from "react";
import { ArrowLeft, ChevronRight, Eye, Lock, MapPin, RotateCcw, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { VENUES, MODE_LABEL, type IslandActivity, type LiveDate } from "../api";
import { useStore } from "../store";
import { Wisp } from "../ui";
import { placeOf, stepTitle, pairName } from "../islandFeed";

const ago = (t: number) => {
  const s = Math.max(0, Date.now() / 1000 - t);
  return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)}m` : `${Math.floor(s / 3600)}h`;
};

function Steps({ l }: { l: LiveDate }) {
  return (
    <span className="steps-mini" aria-label={stepTitle(l)}>
      {[0, 1, 2, 3].map((i) => (
        <i key={i} className={l.status === "queued" ? "" : i < l.step ? "done" : i === l.step ? "now" : ""} />
      ))}
      <b>{stepTitle(l)}</b>
    </span>
  );
}


/** Island tiles: which islands are busy, how many of their 2-3 spots are taken. */
export function IslandGrid({ d, island, onIsland }: { d: IslandActivity | null; island: string | null; onIsland: (id: string | null) => void }) {
  return (
    <div className="isle-grid">
      {Object.entries(VENUES).map(([id, t]) => {
        const busy = new Set((d?.live ?? []).filter((l) => l.type === id && l.spot != null).map((l) => l.spot)).size;
        return (
          <button key={id} className={island === id ? "on" : ""} onClick={() => onIsland(island === id ? null : id)} style={{ "--c": t.color } as React.CSSProperties}>
            <span className="isle-icon">{t.icon}</span>
            <small>{t.island}</small>
            <span className="isle-dots" aria-label={`${busy} of ${t.spots.length} spots busy`}>
              {t.spots.map((_, i) => (
                <i key={i} className={i < busy ? "on" : ""} />
              ))}
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** One island up close: its date, and who is at each of its spots. */
export function IslandCard({ id, d, selected, onSelect, onClose }: { id: string; d: IslandActivity | null; selected: string | null; onSelect: (id: string | null) => void; onClose: () => void }) {
  const { go, user, askAuth } = useStore();
  const t = VENUES[id];
  const here = (d?.live ?? []).filter((l) => l.type === id);
  const waiting = here.filter((l) => l.spot == null).length;
  return (
    <div className="glass card isle-card" style={{ "--c": t.color } as React.CSSProperties}>
      <div className="feed-head">
        <span className="eyebrow">
          {t.icon} {t.name} · {MODE_LABEL[t.mode]}
        </span>
        <button className="link" onClick={onClose}>
          <ArrowLeft size={14} /> All islands
        </button>
      </div>
      <h3>{t.island}</h3>
      <p>{t.blurb}</p>
      <ul className="spot-list">
        {t.spots.map((name, i) => {
          const l = here.find((x) => x.spot === i);
          return (
            <li key={name}>
              <button className={(l && selected === l.id ? "on " : "") + (l ? "" : "free")} disabled={!l} onClick={() => l && onSelect(selected === l.id ? null : l.id)}>
                <MapPin size={13} />
                <span>
                  <b>{name}</b>
                  <small>{l ? `${pairName(l)} · ${stepTitle(l)}` : "Free right now"}</small>
                </span>
                {l && <Eye size={14} />}
              </button>
            </li>
          );
        })}
      </ul>
      {waiting > 0 && <p className="fine">{waiting} more {waiting === 1 ? "date is" : "dates are"} waiting for a free spot.</p>}
      {user ? (
        <button className="btn ghost sm" onClick={() => go("discover", id)}>
          Send my twin to {t.island} <ChevronRight size={14} />
        </button>
      ) : (
        <button className="btn ghost sm" onClick={() => askAuth("register")}>
          <Lock size={13} /> Sign up to send your twin here
        </button>
      )}
    </div>
  );
}

/** Every date happening right now; tap one to fly there and watch just that couple. */
export function LiveDates({
  d,
  island,
  selected,
  onSelect,
  onIsland,
  max = 60,
}: {
  d: IslandActivity | null;
  island: string | null;
  selected: string | null;
  onSelect: (id: string | null) => void;
  onIsland?: (id: string | null) => void;
  max?: number;
}) {
  const { go } = useStore();
  const list = useMemo(() => {
    const rows = (d?.live ?? []).filter((l) => !island || l.type === island);
    return [...rows.filter((l) => !l.ambient), ...rows.filter((l) => l.ambient)];
  }, [d, island]);
  if (!d) return null;
  const sel = list.find((l) => l.id === selected);
  return (
    <div className="glass card live-dates">
      <div className="feed-head">
        <h3>
          {d.simulated ? "Watch demo dates" : "Dates on the islands"}
        </h3>
        <span className="tag" title={d.simulated ? "Fictional twins in a staged demo. No real member is shown." : "Two illustrated twins and where they are up to. Never a name, a photo or a word they say."}>
          {d.simulated ? "Fictional demo" : "Always anonymous"}
        </span>
      </div>
      {!d.simulated && <div className="island-kpis">
        <div>
          <b>{d.active.toLocaleString()}</b>
          <small>dates right now</small>
        </div>
        <div>
          <b>{d.agents.toLocaleString()}</b>
          <small>twins around</small>
        </div>
        <div>
          <b>{d.today.toLocaleString()}</b>
          <small>dates today</small>
        </div>
      </div>}
      {island && onIsland && (
        <button className="filter-chip" onClick={() => onIsland(null)}>
          {VENUES[island].icon} {VENUES[island].island} <span aria-hidden>×</span>
        </button>
      )}
      {!list.length && <p className="fine">{island ? "No dates on this island right now. Its spots are free." : "No dates to watch right now. Example dates appear here as soon as one starts."}</p>}
      <div className="live-list">
        {list.slice(0, max).map((l) => {
          const t = VENUES[l.type];
          const on = l.id === selected;
          return (
            <div key={l.id} className={"live-row" + (on ? " on" : "") + (l.mine ? " mine" : "")} style={{ "--c": t.color } as React.CSSProperties}>
              <button className="live-main" onClick={() => onSelect(on ? null : l.id)} disabled={l.spot == null}>
                <span className="pair">
                  <Wisp hue={l.a.hue} size={30} face={l.a.face} seed={l.id + ":a"} />
                  <Wisp hue={l.b.hue} size={30} face={l.b.face} seed={l.id + ":b"} />
                </span>
                <span className="live-text">
                  <strong>
                    {pairName(l)}
                    {l.mine ? <em className="you"> · your twin</em> : l.ambient || d.simulated ? <em className="demo-badge">Demo</em> : l.public ? <em className="public-badge">Public</em> : null}
                  </strong>
                  <small>
                    {t.icon} {l.spot == null ? `${t.island} · waiting for a free spot` : placeOf(l.type, l.spot)}
                  </small>
                  <Steps l={l} />
                </span>
                <span className="live-end">
                  <small>{ago(l.started)}</small>
                  {l.spot != null && (l.ambient ? <Eye size={14} aria-label="Read the example" /> : <Lock size={13} aria-label="Conversation private" />)}
                </span>
              </button>
              {on && sel && (
                <div className="watching">
                  <ol className="steps compact">
                    {t.stages.map((st, i) => (
                      <li key={st.title} className={i < l.step ? "done" : i === l.step ? "now" : ""}>
                        <i>{st.icon}</i>
                        <span>{st.title}</span>
                      </li>
                    ))}
                  </ol>
                  {l.ambient && DEMO_TALK[l.type] ? (
                    <div className="demo-talk" aria-label="Example conversation">
                      {DEMO_TALK[l.type].map((text, i) => <p key={text} className={i % 2 ? "b" : "a"}>{text}</p>)}
                      <small>A written example with fictional twins. On a real date, only the two owners can read this.</small>
                    </div>
                  ) : <p className="fine">
                    <Lock size={12} />{" "}
                    {l.mine
                      ? "Everyone else on the island steps aside so you can watch your twin. Open the full review to read the conversation."
                      : `${l.status === "queued" ? "On the way to" : "On"} ${t.island}: ${stepTitle(l)}. What the twins say stays with their owners.`}
                  </p>}
                  <div className="btn-row">
                    {l.mine && (
                      <button className="btn primary sm" onClick={() => go("dates", l.id)}>
                        Open the full review <ChevronRight size={14} />
                      </button>
                    )}
                    <button className="btn ghost sm" onClick={() => onSelect(null)}>
                      Show everyone
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="fine">{list.some((l) => l.ambient) ? "Tap a demo date to fly there and read an example. On real dates, what the twins say stays with their owners." : "Tap a date to fly to its spot and watch the twins. What they say stays with their owners."}</p>
    </div>
  );
}

/** Reset the camera and hide the panels to just watch (theatre mode). */
export function SceneControls({ theatre, onTheatre, onReset }: { theatre: boolean; onTheatre: (v: boolean) => void; onReset: () => void }) {
  return (
    <div className="scene-controls" role="toolbar" aria-label="Scene controls">
      <button className="btn ghost sm" onClick={onReset} title="Back to the whole archipelago">
        <RotateCcw size={14} /> Reset view
      </button>
      <button className="btn ghost sm" onClick={() => onTheatre(!theatre)} aria-pressed={theatre}>
        {theatre ? <PanelLeftOpen size={14} /> : <PanelLeftClose size={14} />} {theatre ? "Show panels" : "Hide panels"}
      </button>
    </div>
  );
}
