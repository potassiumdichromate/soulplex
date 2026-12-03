import { useCallback, useEffect, useRef, useState } from "react";
import { Link2, LogIn, Unplug, Cloud, ArrowUp, Loader2 } from "lucide-react";
import { api } from "../api";
import { useStore } from "../store";
import { CONNECTED_MESSAGE, MINDS_PERMISSION, PARTNER_PERMISSION, PROBLEMS, type MindsStatus } from "../minds";

/** The member's Minds Connect status. `null` until it is known, and it stays null when the server can't say. */
export function useMinds(userId?: string) {
  const [minds, setMinds] = useState<MindsStatus | null>(null);
  const turn = useRef(0);
  const refresh = useCallback(async () => {
    const mine = ++turn.current;
    const next = await api<MindsStatus>("/minds/connect").catch(() => null);
    // a slow older answer must not undo a newer one, and a failed check keeps what is on screen
    if (next && mine === turn.current) setMinds(next);
  }, []);
  useEffect(() => {
    setMinds(null);
    if (userId) refresh();
  }, [userId, refresh]);
  // setting up and letting go both happen in the worker: look every few seconds, less often if it takes long
  const moving = minds?.state === "connecting" || minds?.state === "disconnecting";
  useEffect(() => {
    if (!moving) return;
    let n = 0;
    let timer = 0;
    let stopped = false;
    const next = () => {
      timer = window.setTimeout(async () => {
        if (!document.hidden) await refresh();
        if (!stopped) next();
      }, n++ < 20 ? 3000 : 15000);
    };
    next();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [moving, refresh]);
  return { minds, refresh };
}

/** One line for where things stand, read out when it changes. */
function standing(m: MindsStatus): { tag: string; tone: string; text: string } {
  const model = "Soulplex's AI model speaks on your twin's dates";
  switch (m.state) {
    case "connecting":
      return {
        tag: "Setting up",
        tone: "warn",
        text:
          "Setting up your Mind… " +
          (m.home === "soulplex"
            ? "The Mind Soulplex hosts for you still speaks until yours is ready."
            : `Until it is ready, ${model}.`),
      };
    case "connected":
      return {
        tag: "Connected",
        tone: "ok",
        text: "Your twin's Mind lives on your own Hello Minds account.",
      };
    case "reconnect":
      return {
        tag: "Signed out",
        tone: "warn",
        text:
          "Your Hello Minds sign-in ended. " +
          (m.home === "soulplex"
            ? "The Mind Soulplex hosts for you still speaks."
            : m.home === "member"
              ? `Your Mind is kept, but ${model} until you sign in again.`
              : `Until you sign in again, ${model}.`),
      };
    case "disconnecting":
      return {
        tag: "Disconnecting",
        tone: "warn",
        text:
          "Disconnecting… Your account is already out of use here. Soulplex is now closing the connection. " +
          (m.home === "soulplex" ? "The Mind Soulplex hosts for you still speaks." : `For now, ${model}.`),
      };
  }
  if (m.needs_permission)
    return {
      tag: "Off",
      tone: "",
      text: `The Hello Minds permission is off, so ${model}. Your own account is not connected.`,
    };
  if (m.home === "none")
    return { tag: "Not connected", tone: "", text: `Your twin has no Mind, so ${model}.` };
  return {
    tag: "Hosted by Soulplex",
    tone: "",
    text: "Your own account is not connected. Soulplex hosts your twin's Mind on its Hello Minds account.",
  };
}

/**
 * During the free pilot the server reports `available: false` (Minds Connect would spend the member's own Cognition).
 * The section below stays in the code for when an operator turns it on; until then members see this.
 */
export const PILOT_UNAVAILABLE =
  "Connecting your own Hello Minds account isn't available in the free pilot. Your twin's dates run on Soulplex, at no cost to you.";

export function MindsPilotNote() {
  return (
    <section className="glass card" id="hello-minds">
      <h3>Hello Minds</h3>
      <p className="fine">{PILOT_UNAVAILABLE}</p>
    </section>
  );
}

export function HelloMinds({
  minds: m,
  refresh,
  onPermission,
}: {
  minds: MindsStatus;
  refresh: () => Promise<void>;
  /** Shows the member a switch in the Permission Center. It never changes one. */
  onPermission: (id: string) => void;
}) {
  const { perform, busy, user, toasts, dismiss } = useStore();
  const [asking, setAsking] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const confirmBox = useRef<HTMLDivElement>(null);
  const disconnectButton = useRef<HTMLButtonElement>(null);
  const now = standing(m);

  useEffect(() => {
    if (asking) confirmBox.current?.focus();
  }, [asking]);
  useEffect(() => {
    if (!m.can_disconnect) setAsking(false);
  }, [m.can_disconnect]);
  // coming back with the browser's Back button can restore this page exactly as it was left
  useEffect(() => {
    const back = (e: PageTransitionEvent) => {
      if (!e.persisted) return;
      setLeaving(false);
      refresh();
    };
    addEventListener("pageshow", back);
    return () => removeEventListener("pageshow", back);
  }, [refresh]);

  const start = async () => {
    const ok = await perform(async () => {
      const { url } = await api<{ url: string }>("/minds/connect/start", "POST", { return_to: "web" });
      setLeaving(true);
      location.assign(url); // the same tab, always: the sign-in comes back to this session
    });
    if (!ok) await refresh();
  };
  const stopAsking = () => {
    setAsking(false);
    requestAnimationFrame(() => disconnectButton.current?.focus());
  };
  const disconnect = async () => {
    await perform(async () => void (await api("/minds/connect/disconnect", "POST")));
    setAsking(false);
    // messages stay up until dismissed: "Connected" must not sit next to "Disconnecting"
    toasts.filter((t) => t.text === CONNECTED_MESSAGE).forEach((t) => dismiss(t.id));
    await refresh();
    heading.current?.focus(); // the button that had the focus is gone
  };
  const host = async () => {
    await perform(
      async () => void (await api("/minds/connect/host", "POST")),
      "Soulplex will host your twin's Mind again.",
    );
    await refresh();
    heading.current?.focus();
  };

  const elsewhere = !!m.site && location.origin !== m.site;
  const fresh = m.can_connect && m.state === "none";
  const again = m.can_connect && m.state === "reconnect";
  const problem = m.problem && m.state !== "reconnect" ? PROBLEMS[m.problem] : "";
  const signIn = (label: string, Icon: typeof LogIn, describedBy: string) =>
    elsewhere ? (
      <a className="btn primary sm" href={m.site + "/#/settings/minds"}>
        Open {m.site.replace(/^https?:\/\//, "")} to connect
      </a>
    ) : (
      <button
        type="button"
        className="btn primary sm"
        disabled={busy || leaving || !user?.email_verified}
        aria-describedby={describedBy}
        onClick={start}
      >
        <Icon size={14} aria-hidden="true" /> {leaving ? "Opening Hello Minds…" : label}
      </button>
    );
  const verify = !user?.email_verified && !elsewhere && (
    <p className="fine">Verify your email first. You can resend the link under Account, below.</p>
  );

  return (
    <section className="glass card minds-card" id="hello-minds" aria-labelledby="minds-title">
      <h3 id="minds-title" ref={heading} tabIndex={-1}>
        Hello Minds <span className={"tag " + now.tone}>{now.tag}</span>
      </h3>
      <div role="status">
        <p>
          {(m.state === "connecting" || m.state === "disconnecting") && (
            <Loader2 size={15} className="minds-spin" aria-hidden="true" />
          )}
          {now.text}
        </p>
        {problem && <p className="minds-problem">{problem}</p>}
      </div>
      {m.state === "connected" && (
        <p className="fine">
          It speaks on a date when the other person also has a Mind and allows Minds on other members' accounts.
          Otherwise Soulplex's AI model speaks for both of you.
        </p>
      )}

      {m.needs_permission && m.state === "none" && (
        <>
          <p>
            You can connect your own Hello Minds account. <b>It is optional.</b> First turn on the permission for the
            external Minds provider yourself, then save it.
          </p>
          <div className="btn-row">
            <button type="button" className="btn ghost sm" onClick={() => onPermission(MINDS_PERMISSION)}>
              <ArrowUp size={14} aria-hidden="true" /> Show me the permission
            </button>
          </div>
        </>
      )}

      {fresh && (
        <>
          <div id="minds-before">
            <p>
              <b>Connecting your own Hello Minds account is optional.</b>{" "}
              {m.home === "soulplex"
                ? "If you don't, nothing changes and your twin keeps working as it does now."
                : "If you don't, your twin still goes on dates, spoken by Soulplex's AI model."}{" "}
              If you connect:
            </p>
            <ul className="minds-list">
              <li>
                Soulplex makes <b>one new Mind on your account</b>, used only as your twin. If it made one there before,
                it switches that one on again. Your other Minds and chats are not listed, read or used.
              </li>
              {m.home === "soulplex" && (
                <li>
                  That Mind takes over from the one Soulplex hosts. If there is one now, it is told to forget and
                  switched off. It is not moved to your account.
                </li>
              )}
              <li>
                It receives the name on your profile, your city, the kind of relationship and age range you want, your personality
                style, and the facts you approved as shareable.
              </li>
              <li>
                Your private chat with your twin and your calibrations also use that Mind.{" "}
                <b>What it is told and what it hears on dates stays in your Hello Minds account.</b> Soulplex can't
                delete it there.
              </li>
              <li>
                Minds spend Cognition when they think. <b>This Mind uses the Cognition on your Hello Minds account</b>,
                so you pay for it, not Soulplex.
              </li>
              <li>
                It speaks on a date only when the other person also has a Mind and allows Minds on other members'
                accounts. That switch is off for everyone until they turn it on. Otherwise Soulplex's AI model speaks
                for both of you.
              </li>
              <li>
                You can disconnect at any time. Soulplex won't make a Mind for you on its own account afterwards unless
                you ask.
              </li>
            </ul>
            <p className="fine">You sign in at Hello Minds in this tab, then come back here.</p>
          </div>
          {verify}
          <div className="btn-row">{signIn("Connect my Hello Minds", Link2, "minds-before")}</div>
        </>
      )}

      {again && (
        <>
          <p className="fine" id="minds-again">
            Sign in with the same Hello Minds account to keep the same Mind. With a different account, a new Mind is
            made there, and the earlier one is left as it is in the account it belongs to.
          </p>
          {verify}
        </>
      )}

      {m.can_host && (
        <p className="fine" id="minds-host">
          Or let Soulplex host it: a new Mind is made on Soulplex's Hello Minds account and given the same details about
          you. Nothing is sent to your own account.
        </p>
      )}

      {(again || m.can_host || (m.can_disconnect && !asking)) && (
        <div className="btn-row">
          {again && signIn("Sign in to Hello Minds again", LogIn, "minds-again")}
          {m.can_host && (
            <button type="button" className="btn ghost sm" disabled={busy} aria-describedby="minds-host" onClick={host}>
              <Cloud size={14} aria-hidden="true" /> Let Soulplex host my Mind
            </button>
          )}
          {m.can_disconnect && !asking && (
            <button
              type="button"
              className="btn ghost sm"
              ref={disconnectButton}
              disabled={busy || leaving}
              aria-label="Disconnect Hello Minds"
              onClick={() => setAsking(true)}
            >
              <Unplug size={14} aria-hidden="true" /> Disconnect
            </button>
          )}
        </div>
      )}

      {asking && m.can_disconnect && (
        <div
          className="minds-confirm"
          role="group"
          aria-labelledby="minds-ask"
          aria-describedby="minds-ask-what"
          tabIndex={-1}
          ref={confirmBox}
          onKeyDown={(e) => e.key === "Escape" && stopAsking()}
        >
          <h4 id="minds-ask">Disconnect your Hello Minds account?</h4>
          <ul className="minds-list" id="minds-ask-what">
            {m.state === "reconnect" ? (
              <li>
                Your sign-in has ended, so Soulplex may not be able to reach your Mind. If so, you will need to switch
                it off or delete it yourself at Hello Minds.
              </li>
            ) : (
              <li>
                {m.state === "connecting" ? "If your Mind has been made, it" : "Your Mind"} is told to forget and switched
                off. <b>It is not deleted</b>: it and what it heard stay in your Hello Minds account, where you can
                delete it yourself.
              </li>
            )}
            <li>Soulplex's access to your account is ended and its sign-in is erased here.</li>
            <li>
              {m.home === "soulplex"
                ? "The Mind Soulplex hosts for you keeps speaking for your twin."
                : "Soulplex does not make another Mind by itself. Its AI model speaks on your twin's dates until you connect again or choose to let Soulplex host a Mind."}
            </li>
          </ul>
          <div className="btn-row">
            <button type="button" className="btn danger sm" disabled={busy} onClick={disconnect}>
              <Unplug size={14} aria-hidden="true" /> Yes, disconnect
            </button>
            <button type="button" className="btn ghost sm" onClick={stopAsking}>
              Keep it connected
            </button>
          </div>
        </div>
      )}

      <p className="fine minds-partner">
        A separate choice: Minds on other members' own accounts{" "}
        <b>{m.partner_minds_allowed ? "may hear" : "may not hear"}</b> what your twin says.{" "}
        <button type="button" className="link" onClick={() => onPermission(PARTNER_PERMISSION)}>
          Show me that switch
        </button>
      </p>

      <details className="minds-privacy">
        <summary>Privacy notice: Hello Minds</summary>
        <ul className="minds-list">
          <li>
            Hello Minds is a separate company. If you connect, your twin's Mind lives there, on your own account. If you
            don't and you allow Hello Minds, it lives there on Soulplex's account.
          </li>
          <li>
            Soulplex never lists, reads or uses your other Minds, and does not ask for your Hello Minds email, wallet or
            chat list.
          </li>
          <li>
            When a Mind on a member's own account speaks on a date, the other person's lines stay in that account.
            Soulplex can't delete them there. So this happens only if the other person turned on a separate switch,
            which is off until chosen. That Mind is told "the other person" instead of their name.
          </li>
          <li>
            The switch is read when a date starts. Turning it off during a date doesn't stop that date. Without it,
            Soulplex's AI model speaks for both, and the date doesn't say whose choice that was.
          </li>
          <li>A Mind on a member's own account never joins a circle with other Minds.</li>
          <li>You can change your own Mind outside Soulplex. Soulplex still screens every line it says on a date.</li>
          <li>
            Disconnecting, turning off the Hello Minds permission, withdrawing consent or deleting your Soulplex account
            all end the connection. Erasure at Hello Minds means your Mind is told to forget and switched off. It is not
            deleted, and Hello Minds gives Soulplex no way to delete what it remembers.
          </li>
          <li>
            Soulplex keeps your sign-in encrypted while you are connected and erases it within a day of disconnecting,
            even if Hello Minds can't be reached. Until you delete your account, Soulplex remembers which Mind was
            yours, so connecting the same account uses it again.
          </li>
        </ul>
      </details>
    </section>
  );
}
