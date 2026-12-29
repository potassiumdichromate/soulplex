import { useEffect } from "react";
import { Lightbulb, Eye, Sparkles, Compass, TrendingUp, Plus, Heart, ShieldCheck, MessageCircle } from "lucide-react";
import { CATEGORIES, DIM_LABEL, VENUES } from "../api";
import { useStore } from "../store";
import { Panel, Head } from "./Shell";
import { Meter, Wisp, Empty, timeAgo } from "../ui";
import { ExploreButton } from "./Home";

export function Insights() {
  const { insights: d, go, load, scenes } = useStore();
  /** As the rest of the app shows them: a twin until this member has met the person. */
  const them = (id?: string) => scenes.find((s) => s.id === id)?.partner;
  useEffect(() => {
    load().catch(() => {});
  }, [load]);
  if (!d) return <Panel wide><p className="fine">Loading…</p></Panel>;
  const hasDates = d.dates.length > 0;
  return (
    <Panel wide>
      <Head eyebrow="Insights" title={<>What your twin is <em>learning.</em></>} />

      <div className="kpis">
        <div className="glass kpi">
          <span className="big">{d.traits.approved}</span>
          <div>
            <strong>Things your twin knows</strong>
            <small>{d.traits.shareable} you allow it to share · <button className="link" onClick={() => go("agent")}>review or correct</button></small>
          </div>
        </div>
        <div className="glass kpi">
          <span className="big">{d.dates.length}</span>
          <div>
            <strong>Dates your twin went on</strong>
            <small>{d.discussed.length ? `covering ${d.discussed.length} part${d.discussed.length === 1 ? "" : "s"} of life` : "nothing covered yet"}</small>
          </div>
        </div>
        <div className="glass kpi">
          <span className="big">{d.funnel.mutual}</span>
          <div>
            <strong>Profiles you both shared</strong>
            <small>you chose to share on {d.funnel.accepted}</small>
          </div>
        </div>
      </div>

      {!hasDates ? (
        <Empty icon={<TrendingUp />} title="Insights start after your twin's first date">
          <p>After each date you'll see where you may connect, what your twin learned about the other person, and one gentle thing to try.</p>
          <p className="fine"><span className="demo-badge">Illustrative</span> “You both mentioned slow Sundays and family time.”</p>
          <p className="fine">Spotted something your twin got wrong? You can correct or forget anything it knows.</p>
          <div className="btn-row">
            <ExploreButton />
            <button className="btn ghost" onClick={() => go("agent")}>Review what my twin knows</button>
          </div>
        </Empty>
      ) : (
        <div className="ins-grid">
          <section className="glass card">
            <h3 aria-level={2}>
              <MessageCircle size={16} /> What your twin talked about
            </h3>
            {d.discussed.length ? (
              <div className="chips">
                {d.discussed.map((x) => (
                  <span key={x} className={"chip" + (d.strengths.includes(x) ? " mint" : "")}>
                    {d.strengths.includes(x) && "✓ "}
                    {DIM_LABEL[x] ?? x}
                  </span>
                ))}
              </div>
            ) : (
              <p className="fine">Not enough shared yet to cover a part of life. Teach your twin a little more.</p>
            )}
            {d.strengths.length > 0 && (
              <p className="fine">
                The most common ground so far: <b>{d.strengths.map((x) => DIM_LABEL[x] ?? x).join(" & ")}</b>. A pointer for
                conversations, not a verdict.
              </p>
            )}
          </section>

          <section className="glass card">
            <h3 aria-level={2}>
              <Lightbulb size={16} /> How to show up better
            </h3>
            <ol className="tips">
              {d.growth.map((g) => (
                <li key={g}>{g}</li>
              ))}
            </ol>
            <button className="btn ghost sm" onClick={() => go("agent")}>
              <Plus size={14} /> Teach my twin
            </button>
          </section>

          <section className="glass card">
            <h3 aria-level={2}>
              <Eye size={16} /> What your twin learned on its dates
            </h3>
            <ul className="learned-list">
              {d.learned.map((l, i) => (
                <li key={i}>
                  <b>{them(l.id)?.name ?? l.partner}</b> {l.text}
                </li>
              ))}
            </ul>
          </section>

          <section className="glass card">
            <h3 aria-level={2}>
              <Sparkles size={16} /> Themes you keep sharing
            </h3>
            <div className="chips">
              {d.shared_themes.length ? (
                d.shared_themes.map(([t, n]) => (
                  <span key={t} className="chip">
                    {t} <b>×{n}</b>
                  </span>
                ))
              ) : (
                <p className="fine">No shared themes yet. Try adding interests and values.</p>
              )}
            </div>
            {d.explore.length > 0 && (
              <>
                <h4 aria-level={3}>
                  <Compass size={14} /> Often worth exploring
                </h4>
                <ul className="small-list">
                  {d.explore.map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
              </>
            )}
          </section>

          <section className="glass card span2">
            <h3 aria-level={2}>
              <Heart size={16} /> Every date, at a glance
            </h3>
            <ul className="learned-list">
              {d.dates.map((x) => (
                <li key={x.id}>
                  <button className="link" onClick={() => go("dates", x.id)}>
                    <Wisp hue={x.hue} size={22} face={them(x.id)?.face ?? x.face} seed={x.partner_id ?? x.partner} /> {VENUES[x.venue]?.icon}{" "}
                    {VENUES[x.venue]?.name ?? x.venue} with {them(x.id)?.name ?? x.partner}
                  </button>{" "}
                  <small className="fine">
                    {timeAgo(x.created)}
                    {x.stale && " · out of date"}
                  </small>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      <section className="glass card coverage-card">
        <h3 aria-level={2}>
          <ShieldCheck size={16} /> How completely your twin can represent you
        </h3>
        <div className="cov-bars">
          {CATEGORIES.map((c) => {
            const n = d.coverage[c.id] ?? 0;
            return (
              <label key={c.id}>
                <span>
                  {c.icon} {c.label}
                </span>
                <Meter value={Math.min(100, n * 34)} tone={n ? "mint" : "gold"} />
                <b>{n || "add"}</b>
              </label>
            );
          })}
        </div>
        {d.feedback.responses > 0 && (
          <p className="fine">
            After real meetings, {d.feedback.represented_accurately} of {d.feedback.responses} said your twin
            represented you accurately.
          </p>
        )}
      </section>
    </Panel>
  );
}
