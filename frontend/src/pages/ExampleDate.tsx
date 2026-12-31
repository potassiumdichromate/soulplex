import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FastForward, RotateCcw, Sparkles } from "lucide-react";
import { DEMO_END, DEMO_TALK } from "../demoTalk";
import { useStore } from "../store";
import { VENUES, type LiveDate } from "../api";
import { placeOf } from "../islandFeed";
import { DateScene, readingTime, type Actor } from "../scene";

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A written example, shown the way a real date is: where they are, who is talking, then what came of it, then what you make of it. */
export function ExampleDate({ l }: { l: LiveDate }) {
  const { user, askAuth } = useStore();
  const lines = DEMO_TALK[l.type];
  const end = DEMO_END[l.type];
  const [shown, setShown] = useState(1);
  const [paused, setPaused] = useState(still());
  const [vote, setVote] = useState("");
  const top = useRef<HTMLDivElement>(null);
  const fin = useRef<HTMLDivElement>(null);
  const seen = useRef(false);
  const done = shown > lines.length;
  const now = Math.min(shown, lines.length) - 1;
  useEffect(() => {
    if (done || paused) return;
    const t = setTimeout(() => setShown((n) => n + 1), readingTime(lines[now]));
    return () => clearTimeout(t);
  }, [shown, paused, done, lines, now]);
  useEffect(() => {
    if (done && seen.current) fin.current?.scrollIntoView({ block: "center", behavior: still() ? "auto" : "smooth" });
    else top.current?.scrollIntoView({ block: "nearest", behavior: still() ? "auto" : "smooth" });
    seen.current = true;
  }, [done]);
  const step = (n: number) => { setPaused(true); setShown((x) => Math.max(1, x + n)); };
  const stages = VENUES[l.type]?.stages.length ?? 4;
  const two: [Actor, Actor] = [
    { name: "Twin one", face: l.a.face, seed: l.id + ":a", hue: l.a.hue },
    { name: "Twin two", face: l.b.face, seed: l.id + ":b", hue: l.b.hue },
  ];
  return (
    <div className="demo-talk" aria-label="Example conversation" ref={top}>
      <DateScene type={l.type} place={placeOf(l.type, l.spot ?? 0)} two={two} longest={lines.reduce((m, x) => (x.length > m.length ? x : m), "")}
        phase={done ? "done" : paused ? "paused" : "talking"}
        line={{ who: (now % 2) as 0 | 1, text: lines[now], stage: Math.min(stages - 1, Math.floor((now * stages) / lines.length)) }}>
        {done && <div className="sc-card"><h3>{end.both}</h3><p>{end.differ}</p></div>}
      </DateScene>
      <div className="sr" role="log" aria-live="polite">{lines.slice(0, shown).map((text, i) => <p key={text} className="demo-line">{i % 2 ? "Twin two" : "Twin one"}: {text}</p>)}</div>
      {!done ? (
        <div className="demo-controls sc-controls">
          <div>
            <button className="btn ghost sm icon" aria-label="Previous message" disabled={shown < 2} onClick={() => step(-1)}><ChevronLeft size={18} /></button>
            <button className="btn ghost sm" onClick={() => setPaused(!paused)}>{paused ? "Play" : "Pause"}</button>
            <button className="btn ghost sm icon" aria-label="Next message" onClick={() => step(1)}><ChevronRight size={18} /></button>
            <span role="status">{shown} of {lines.length}</span>
          </div>
          <button className="link skip" onClick={() => setShown(lines.length + 1)}><FastForward size={14} /> Skip to the end</button>
        </div>
      ) : (
        <div className="demo-end reveal" ref={fin}>
          <b>Would you give them a second date?</b>
          <div className="btn-row" role="group" aria-label="Would you give them a second date?">
            {["Yes", "Maybe", "Probably not"].map((x) => (
              <button key={x} className={"btn sm " + (vote === x ? "primary" : "ghost")} aria-pressed={vote === x} onClick={() => setVote(x)}>{x}</button>
            ))}
          </div>
          {vote && (
            <div className="demo-next reveal">
              <p>{vote === "Yes" ? "So would we." : vote === "Maybe" ? "That's what a second coffee is for." : "Fair. That's worth knowing before the first coffee."} On a real date, only the two of them decide.</p>
              {!user && <button className="btn primary" onClick={() => askAuth("register")}><Sparkles size={15} /> See what your twin would say</button>}
            </div>
          )}
          <button className="link" onClick={() => (setVote(""), setPaused(still()), setShown(1))}><RotateCcw size={13} /> Play it again</button>
        </div>
      )}
      <small>A written example with fictional twins. On a real date, only the two owners can read this.</small>
    </div>
  );
}
