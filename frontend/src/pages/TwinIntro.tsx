import { useState } from "react";
import { useStore } from "../store";

const HELLO: Record<string, string> = {
  warm: "I'll keep things warm and easy, like you do.",
  direct: "I'll say things plainly, like you do.",
  playful: "I'll bring some banter, like you do.",
};

/** Your twin introduces itself at the end of setup, from saved answers only. No model is called and nothing is guessed:
 *  what it may mention is quoted exactly as you approved it. */
export function TwinIntro({ style, line, onTone, onTopics }: { style: string; line: string; onTone: () => void; onTopics: () => void }) {
  const { user, memories } = useStore();
  const [agreed, setAgreed] = useState(false);
  if (!user) return null;
  const known = memories.filter((m) => m.status === "approved");
  const open = known.filter((m) => m.visibility === "shareable" && !m.held);
  const kept = known.length - open.length;
  // one from each part of life before a second from any
  const seen = new Set<string>();
  const first = open.filter((m) => !seen.has(m.category) && seen.add(m.category));
  const say = [...first, ...open.filter((m) => !first.includes(m))].slice(0, 3);
  return (
    <section className="ts-intro" aria-label="Your twin introduces itself">
      <div>
        <p className="ts-intro-hi">Hi {user.name}, I'm your twin.</p>
        <p>{HELLO[style] ?? "I'll follow the tone you set."} On a date I might open with:</p>
        <blockquote>“{line}”</blockquote>
        {say.length ? (
          <>
            <p>If it fits, I can mention:</p>
            <ul>{say.map((m) => <li key={m.id}>{m.content}</li>)}</ul>
          </>
        ) : (
          <p>You haven't given me anything to mention yet, so I'll stay friendly and talk about them.</p>
        )}
        {kept > 0 && <p className="ts-intro-kept">I'll keep {kept === 1 ? "your other answer" : `your other ${kept} answers`} to myself.</p>}
        <p className="ts-intro-ask">{agreed ? "Good. Then I'm ready to speak for you." : "Does that sound like you?"}</p>
        <div className="ts-intro-acts">
          {!agreed && <button type="button" onClick={() => setAgreed(true)}>That's me</button>}
          <button type="button" onClick={onTone}>Change how I sound</button>
          <button type="button" onClick={onTopics}>Choose what I mention</button>
        </div>
        <small>An example from your answers. Only you see this.</small>
      </div>
    </section>
  );
}
