import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { api } from "../api";
import { useStore } from "../store";
import { QUICK_QUESTIONS, sentence } from "../quickQuestions";
import { toMeet } from "../met";

const day = () => Math.floor((Date.now() - new Date().getTimezoneOffset() * 60000) / 86400000);
const KEY = "soulplex-asked-on";
const askedOn = () => { try { return Number(localStorage.getItem(KEY)); } catch { return 0; } };

/** One thing worth opening today, and one small question. Built from what is already there: no model is called. */
export function Today() {
  const { user, scenes, memories, go, perform, load, busy } = useStore();
  const [done, setDone] = useState(askedOn() === day());
  const finished = scenes.filter((s) => s.status === "completed" && !s.stale);
  const turn = finished.find((s) => s.can_connect && s.mine.decision === "pending");
  const chat = finished.find((s) => s.chat === "open");
  const said = finished.find((s) => s.moment != null);
  const asked = scenes.find((s) => s.status === "invited" && s.incoming);
  const out = scenes.find((s) => s.status === "running" || s.status === "queued");
  const known = memories.filter((m) => m.status === "approved");
  const answered = new Set(known.filter((m) => m.source_id.startsWith("quick:")).map((m) => m.source_id.slice(6)));
  const open = QUICK_QUESTIONS.filter((q) => !answered.has(q.id));
  const q = open.length ? open[day() % open.length] : null;

  const meet = finished.find(toMeet);
  const asks = finished.find((s) => s.chat === "ready" && !!s.other.chat && !s.mine.chat);

  const top = meet
    ? { title: "You both said yes", text: "Someone is waiting to meet you.", cta: "See who it is", act: () => go("dates", meet.id) }
    : asks
      ? { title: `${asks.partner.name} would like to talk`, text: "The chat opens if you'd like that too.", cta: "Have a look", act: () => go("dates", asks.id) }
    : turn
    ? { title: `Your twin is back from meeting ${turn.partner.name}`, text: "Watch the conversation, then decide what happens next.", cta: "Watch it", act: () => go("dates", turn.id) }
    : asked
      ? { title: "Someone's twin would like to meet yours", text: "Have a look, then say yes or no. Nothing is shared either way.", cta: "See the invitation", act: () => go("dates", asked.id) }
    : out
      ? { title: "Your twin is out right now", text: out.progress ? `${out.progress} of 8 messages so far with ${out.partner.name}.` : `On the way to meet ${out.partner.name}.`, cta: "Look in", act: () => go("dates", out.id) }
    : chat
      ? { title: `You and ${chat.partner.name} are talking`, text: "Your private chat is open.", cta: "Open the chat", act: () => go("dates", chat.id) }
      : said
        ? { title: "From your twin's last date", text: `“${said.output.dialogue![said.moment!].text}”`, cta: "Replay it", act: () => go("dates", said.id) }
        : null;
  if (!user || (!top && !q)) return null;
  return (
    <div className="glass card today-card">
      <span className="eyebrow">Today</span>
      {top && (
        <div className="today-top">
          <h3 aria-level={2}>{top.title}</h3>
          <p>{top.text}</p>
          <button className={"btn sm " + (meet || asks || turn || asked ? "primary" : "ghost")} onClick={top.act}>{top.cta} <ChevronRight size={14} /></button>
        </div>
      )}
      {done ? (
        <p className="fine" role="status">Your twin has today's answer. It knows {known.length} thing{known.length === 1 ? "" : "s"} about you and may mention {known.filter((m) => m.visibility === "shareable" && !m.held).length} on dates. <button className="link" onClick={() => go("agent")}>Tell it more</button></p>
      ) : q && (
        <div className="today-ask">
          <h3 aria-level={2}>{q.ask}</h3>
          <div className="w-chips">
            {q.options.filter((o) => o !== "Other").map((o) => (
              <button key={o} type="button" disabled={busy} onClick={() => perform(async () => {
                await api("/memories", "POST", { category: q.category, content: sentence(q, o), visibility: "private", question_id: q.id });
                try { localStorage.setItem(KEY, String(day())); } catch { /* it just asks again */ }
                setDone(true);
                await load();
              }, "Your twin will remember. It stays private unless you change that.")}>{o}</button>
            ))}
            <button type="button" onClick={() => go("agent")}>Something else</button>
          </div>
        </div>
      )}
    </div>
  );
}
