import { useState } from "react";
import { Eye, HelpCircle, MessageCircle, UserRound } from "lucide-react";
import { useStore } from "../store";
import { ProfileSheet } from "./Discover";

/** The team approves each person by hand, so someone who is ready may wait a while. This is what is worth doing meanwhile. */
export function WhileWaiting({ onExample }: { onExample: () => void }) {
  const { user, memories, go } = useStore();
  const [open, setOpen] = useState(false);
  if (!user) return null;
  const says = memories.filter((m) => m.status === "approved" && m.visibility === "shareable" && !m.held).map((m) => m.content);
  const rows = [
    [<MessageCircle size={16} />, "Meet your own twin", "Ask it what it would say about you.", () => go("agent", "talk")],
    [<HelpCircle size={16} />, "Give it more to talk about", says.length ? `It can mention ${says.length} thing${says.length === 1 ? "" : "s"} so far.` : "It has nothing to mention yet.", () => go("agent", "questions")],
    [<UserRound size={16} />, "See what others will see", "Your twin, before anyone knows it's yours.", () => setOpen(true)],
    [<Eye size={16} />, "Watch an example date", "Two fictional twins, eight messages.", onExample],
  ] as const;
  return (
    <div className="glass card while-waiting">
      <h3 aria-level={2}>While you wait</h3>
      <ul>
        {rows.map(([icon, title, text, act]) => (
          <li key={title}><button type="button" onClick={act}>{icon}<span><b>{title}</b><small>{text}</small></span></button></li>
        ))}
      </ul>
      {open && (
        <ProfileSheet onClose={() => setOpen(false)} c={{ id: user.id, anonymous: true, name: user.alias || "Your twin", alias: user.alias, hue: user.hue, face: user.twin_face ?? user.face,
          city: user.city, intent: user.intent, synthetic: false, preview: says.slice(0, 2) } as Parameters<typeof ProfileSheet>[0]["c"]} />
      )}
    </div>
  );
}
