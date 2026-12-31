import { api } from "../api";
import { useStore } from "../store";

/** Marking an answer isn't enough while the account's own sharing switch is off. Say so where it matters, with the switch. */
export function SharingOff() {
  const { user, perform, load, busy } = useStore();
  if (user?.sharing_allowed !== false) return null;
  return (
    <div className="sharing-off" role="note">
      <p>
        <b>Your twin can't mention anything yet.</b> Turn on sharing, and eligible members can find the answers you mark in
        search and hear them on dates. Answers you don't mark stay private.
      </p>
      <button type="button" className="btn primary sm" disabled={busy} onClick={() => perform(async () => {
        await api("/privacy/permissions", "PUT", { grants: { allow_shareable_facts: true } });
        await load();
      }, "Sharing is on, only for what you mark.")}>
        Turn on sharing
      </button>
    </div>
  );
}
