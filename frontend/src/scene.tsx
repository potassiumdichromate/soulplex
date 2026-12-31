/** Where a date happens, drawn: the place, the two of them, and what is being said. The conversation is the event; the
 *  written transcript comes after it. Plain SVG and CSS, so it looks the same on a phone without 3D. */
import { useEffect, useMemo, useState } from "react";
import { avatarSVG, figureOf, OUTFIT, SKIN, svgUrl, type FaceView } from "./faces";
import { VENUES } from "./api";
import { backdrop, foreground } from "./scenery";
import "./scene.css";

export type Actor = { name: string; face?: FaceView | null; seed: string; hue: number; gender?: string };
export type Line = { who: 0 | 1; text: string; mood?: string; stage?: number };

/** Long enough to read a line out loud in your head, however short or long it is. */
export const readingTime = (text = "") => Math.min(9500, Math.max(2800, 1500 + text.length * 50));

function usePerson(a: Actor, turn: 1 | -1, other?: Actor) {
  const key = JSON.stringify([a.face, a.seed, a.gender, a.hue, other?.face, other?.seed]);
  return useMemo(() => {
    const spec = figureOf(a.face, a.seed, a.gender);
    // Two people in the same jacket are hard to tell apart, so one of them changed before coming out.
    if (other && figureOf(other.face, other.seed, other.gender).outfit === spec.outfit) spec.outfit = (spec.outfit + 3) % OUTFIT.length;
    const draw = (more: object) => svgUrl(avatarSVG(spec, a.hue, a.seed, false, { turn, ...more }));
    return { still: draw({}), talk: draw({ talk: true }), blink: draw({ blink: true }), sleeve: OUTFIT[spec.outfit] ?? OUTFIT[0], skin: SKIN[spec.skin] ?? SKIN[0] };
  }, [key, turn]);
}

type Look = ReturnType<typeof usePerson>;

function Person({ look, side, talking, busy }: { look: Look; side: 0 | 1; talking: boolean; busy: boolean }) {
  const at = { x: side ? 198 : 6, y: 18, width: 196, height: 278 };
  return (
    <g className={"sc-person p" + side + (talking ? " talking" : busy ? " listening" : "")}>
      <image href={look.still} {...at} />
      <image className="sc-blink" href={look.blink} {...at} />
      {talking && <image className="sc-talk" href={look.talk} {...at} />}
    </g>
  );
}

/** The arm nearest the other person, resting on whatever is in front of them. */
function Arm({ look, side, talking }: { look: Look; side: 0 | 1; talking: boolean }) {
  return (
    <g transform={side ? "translate(400 0) scale(-1 1)" : undefined}>
      <g className={"sc-arm" + (talking ? " talking" : "")}>
        <path d="M42 208 C32 246 58 264 108 262" fill="none" stroke={look.sleeve} strokeWidth="27" strokeLinecap="round" />
        <path d="M42 208 C32 246 58 264 108 262" fill="none" stroke="#1d1430" strokeOpacity=".1" strokeWidth="27" strokeLinecap="round" />
        <path d="M110 262 L122 261" stroke={look.skin} strokeWidth="17" strokeLinecap="round" />
        <path d="M124 256 q9 -3 12 2 M126 263 q9 -1 11 3" fill="none" stroke={look.skin} strokeWidth="6.5" strokeLinecap="round" />
      </g>
    </g>
  );
}

export function DateScene({ type, place, two, line, longest, phase, step = 0, children }: {
  type: string;
  place: string;
  two: [Actor, Actor];
  line?: Line;
  /** The longest thing anyone will say, so the picture keeps its size while they talk. */
  longest?: string;
  phase: "arriving" | "talking" | "paused" | "waiting" | "done";
  /** How far a date in progress has got; a line knows its own. */
  step?: number;
  children?: React.ReactNode;
}) {
  const v = VENUES[type] ?? VENUES.cafe;
  const looks = [usePerson(two[0], 1), usePerson(two[1], -1, two[0])] as const;
  // While nobody's words are known yet (a date in progress), they still take turns.
  const [turn, setTurn] = useState<0 | 1>(0);
  useEffect(() => {
    if (phase !== "waiting") return;
    const t = setInterval(() => setTurn((x) => (x ? 0 : 1)), 2600);
    return () => clearInterval(t);
  }, [phase]);
  const speaker = phase === "waiting" ? turn : phase === "talking" ? line?.who : undefined;
  const now = line?.stage ?? step;
  const st = line || phase === "waiting" ? v.stages[now] : undefined;
  return (
    <div className={`sc sc-${phase} sc-mode-${v.mode}`} data-venue={type} role="group" aria-label={`${v.name}, ${place}`}>
      <svg className="sc-back" viewBox="0 0 400 480" preserveAspectRatio="xMidYMax slice" aria-hidden="true">{backdrop(type)}</svg>
      <div className="sc-top" aria-hidden="true">
        <span className="sc-place">{v.icon} {place.split(" · ").pop()}</span>
        {st && phase !== "done" && <span className="sc-step">{st.title}<span>{v.stages.map((x, i) => <i key={x.title} className={i <= now ? "on" : ""} />)}</span></span>}
      </div>
      <div className="sc-words">
        {line && phase !== "done" ? (
          <>
            {longest && <p className="sc-size" aria-hidden="true"><b>{two[0].name}</b>{longest}</p>}
            <p key={line.text} className={"sc-bubble s" + line.who}>
              <b>{two[line.who].name}{line.mood && <em> · {line.mood}</em>}</b>
              {line.text}
            </p>
          </>
        ) : phase === "waiting" ? (
          <p key={turn} className={"sc-bubble dots s" + turn} aria-hidden="true"><i /><i /><i /></p>
        ) : children}
      </div>
      <svg className="sc-front" viewBox="0 0 400 324" aria-hidden="true">
        <Person look={looks[0]} side={0} talking={speaker === 0} busy={speaker === 1} />
        <Person look={looks[1]} side={1} talking={speaker === 1} busy={speaker === 0} />
        {foreground(type)}
        {v.mode === "sit" && <><Arm look={looks[0]} side={0} talking={speaker === 0} /><Arm look={looks[1]} side={1} talking={speaker === 1} /></>}
        {v.mode === "sit" && foreground(type, true)}
      </svg>
      <div className="sc-names" aria-hidden="true">
        {two.map((a, i) => <span key={i} className={speaker === i ? "on" : ""}>{a.name}</span>)}
      </div>
    </div>
  );
}
