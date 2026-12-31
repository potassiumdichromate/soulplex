import { Mail } from "lucide-react";
import { api, STATIC } from "../api";
import { useStore } from "../store";

/** Offered wherever someone starts to wait, because they may close the site. Off until they say yes. */
export function EmailMe({ label = "Email me when it's back" }: { label?: string }) {
  const { user, perform, setUser, busy } = useStore();
  if (STATIC || !user || user.studio?.email_updates) return null;
  return (
    <button type="button" className="btn ghost sm email-me" disabled={busy} onClick={() => perform(
      async () => setUser(await api("/settings", "PUT", { email_updates: true })),
      "We'll email you when something happens. Turn it off in Settings.",
    )}>
      <Mail size={14} /> {label}
    </button>
  );
}
