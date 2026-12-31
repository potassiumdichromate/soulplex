import { useState } from "react";
import { MessageCircle, Send } from "lucide-react";
import { api, STATIC } from "../api";
import { useStore } from "../store";
import { Typing, Wisp } from "../ui";
import { useDraft } from "../drafts";

const ASK = [
  ["about", "What would you tell someone about me?"],
  ["open", "How would you start a first date for me?"],
  ["gaps", "What don't you know about me yet?"],
] as const;
type Said = { ask: string; text: string; used: string[]; empty?: boolean; right?: boolean };

/** Ask your own twin before anyone else meets it. It answers from what you let it share, and you can put it right. */
export function MeetTwin() {
  const { user, go, load, notify } = useStore();
  const [talk, setTalk] = useState<Said[]>([]);
  const [asking, setAsking] = useState("");
  const [problem, setProblem] = useState("");
  const [own, setOwn] = useDraft("ask-twin");
  const [fixing, setFixing] = useState(-1);
  const [fix, setFix] = useDraft("fix-twin");
  if (STATIC || !user) return null;
  const ask = async (question: string, words: string) => {
    if (asking) return;
    setAsking(words);
    setProblem("");
    try {
      const r = await api("/twin/ask", "POST", question ? { question } : { text: words });
      setTalk((t) => [...t, { ask: words, ...r }]);
      if (!question) setOwn("");
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setAsking("");
    }
  };
  const save = async () => {
    setProblem("");
    try {
      await api("/memories", "POST", { category: "values", content: fix.trim(), visibility: "private" });
      setFix("");
      setFixing(-1);
      await load();
      notify("Your twin will remember that. It stays private until you mark it.");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  const left = ASK.filter(([, words]) => !talk.some((t) => t.ask === words));
  return (
    <section className="glass card meet-twin" aria-label="Talk to your twin">
      <div className="meet-twin-head">
        <Wisp hue={user.hue} size={52} self face={user.face} seed={user.id} />
        <div>
          <h3 aria-level={2}>Meet your own twin</h3>
          <p className="fine">Ask it before anyone else does. It uses only what you let it share, and nobody else sees this.</p>
        </div>
      </div>
      <div className="meet-twin-talk" role="log" aria-live="polite">
        {talk.map((t, i) => (
          <div key={i} className="meet-twin-turn">
            <p className="bubble user">{t.ask}</p>
            <p className="bubble assistant">{t.text}</p>
            {t.empty ? (
              <button className="btn primary sm" onClick={() => go("agent", "questions")}>Give it something to say</button>
            ) : t.used.length > 0 && (t.right ? <small className="fine">That's you, then.</small> : fixing === i ? (
              <form onSubmit={(e) => { e.preventDefault(); if (fix.trim().length >= 3) void save(); }}>
                <textarea rows={2} autoFocus maxLength={400} aria-label="What would you say instead?" placeholder="What would you say instead?" value={fix} onChange={(e) => setFix(e.target.value)} />
                <span className="btn-row">
                  <button className="btn primary sm" disabled={fix.trim().length < 3}>Teach my twin</button>
                  <button type="button" className="link" onClick={() => setFixing(-1)}>Never mind</button>
                </span>
              </form>
            ) : (
              <span className="btn-row">
                <button className="btn ghost sm" onClick={() => setTalk((all) => all.map((x, n) => (n === i ? { ...x, right: true } : x)))}>That's me</button>
                <button className="btn ghost sm" onClick={() => setFixing(i)}>Let me correct you</button>
              </span>
            ))}
          </div>
        ))}
        {asking && (
          <div className="meet-twin-turn">
            <p className="bubble user">{asking}</p>
            <p className="bubble assistant" aria-label="Your twin is thinking"><Typing /></p>
          </div>
        )}
      </div>
      {problem && <p className="fine" role="alert">{problem}</p>}
      {left.length > 0 && (
        <div className="w-chips">
          {left.map(([id, words]) => <button key={id} type="button" disabled={!!asking} onClick={() => void ask(id, words)}><MessageCircle size={14} /> {words}</button>)}
        </div>
      )}
      {talk.length > 0 && (
        <form className="meet-twin-own" onSubmit={(e) => { e.preventDefault(); if (own.trim().length >= 3) void ask("", own.trim()); }}>
          <input aria-label="Ask your twin something else" placeholder="Or ask it something else…" maxLength={200} value={own} onChange={(e) => setOwn(e.target.value)} />
          <button className="btn primary sm" aria-label="Ask" disabled={!!asking || own.trim().length < 3}><Send size={14} /></button>
        </form>
      )}
    </section>
  );
}
