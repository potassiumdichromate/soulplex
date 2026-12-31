import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, STATIC, setCsrf, type Candidate, type Experience, type Insights, type Memory, type User } from "./api";
import { takeMindsReturn } from "./minds";
import { markMet, veil } from "./met";
import { dropDrafts } from "./drafts";

type Toast = { id: number; text: string; tone: "ok" | "err" };

type Store = {
  user: User | null;
  mode: string;
  loading: boolean;
  busy: boolean;
  memories: Memory[];
  candidates: Candidate[];
  blocker: string;
  scenes: Experience[];
  /** The member tapped "See who it is". */
  meet: (id: string) => void;
  insights: Insights | null;
  messages: { role: string; content: string; id?: string }[];
  page: string;
  go: (p: string, arg?: string) => void;
  arg: string;
  applySession: (s: any) => void;
  setUser: (u: User | null) => void;
  load: () => Promise<void>;
  loadScenes: () => Promise<void>;
  perform: (fn: () => Promise<void | string>, ok?: string) => Promise<boolean>;
  notify: (text: string, tone?: "ok" | "err") => void;
  toasts: Toast[];
  dismiss: (id: number) => void;
  logout: () => Promise<void>;
  setup: number | null;
  openSetup: (step?: number | null) => void;
  /** Signed-out visitors can watch the islands; signing in is needed to send a twin. */
  guest: boolean;
  setGuest: (g: boolean) => void;
  wantAuth: "" | "login" | "register";
  askAuth: (kind: "" | "login" | "register") => void;
  /** Sign-up needs an invite code, and the code from the link the person opened. */
  inviteOnly: boolean;
  /** Where someone without a code can ask for one. Empty hides the link. */
  inviteRequest: string;
  invite: string;
};

const Ctx = createContext<Store>(null as unknown as Store);
export const useStore = () => useContext(Ctx);

/** They pressed "Sign out" while Soulplex couldn't be reached. */
const LEAVING = "soulplex-signing-out";
function leaving(on: boolean) {
  // The server ends the session on the first request that carries this, whoever makes it and whatever they cleared.
  document.cookie = `soulplex_leaving=${on ? 1 : ""}; path=/; SameSite=Lax; max-age=${on ? 7 * 86400 : 0}${location.protocol === "https:" ? "; Secure" : ""}`;
  try { if (on) localStorage.setItem(LEAVING, "1"); else localStorage.removeItem(LEAVING); } catch { /* the cookie is enough */ }
}
function isLeaving() {
  if (/(?:^|; )soulplex_leaving=1/.test(document.cookie)) return true;
  try { return !!localStorage.getItem(LEAVING); } catch { return false; }
}

function readHash() {
  if (STATIC) return ["home", ""];
  const h = location.hash.replace(/^#\/?/, "");
  if (!h || h.startsWith("verify=") || h.startsWith("reset=") || h.startsWith("invite=")) return ["home", ""];
  const [p, a = ""] = h.split("/");
  try { return [p, decodeURIComponent(a)]; } catch { return [p, ""]; }
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [mode, setMode] = useState("live");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [blocker, setBlocker] = useState("");
  const [dates, setScenes] = useState<Experience[]>([]);
  const [met, setMet] = useState(0);
  const scenes = useMemo(() => dates.map(veil), [dates, met]);
  const meet = useCallback((id: string) => { markMet(id); setMet((n) => n + 1); }, []);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [messages, setMessages] = useState<Store["messages"]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [[page, arg], setRoute] = useState<string[]>(readHash());
  const epoch = useRef(0);
  const [setup, setSetup] = useState<number | null>(null);
  const openSetup = useCallback((step: number | null = 0) => setSetup(step), []);
  const [guest, setGuest] = useState(false);
  const [inviteOnly, setInviteOnly] = useState(false);
  const [inviteRequest, setInviteRequest] = useState("");
  const [invite, setInvite] = useState("");
  const [wantAuth, setWantAuth] = useState<"" | "login" | "register">("");
  const askAuth = useCallback((kind: "" | "login" | "register") => {
    setWantAuth(kind);
    setGuest(false);
  }, []);

  useEffect(() => {
    const on = () => {
      // A link from an email or an invite, pasted into a tab that is already open: start again, so that it is read.
      if (/^#[a-z]+=/.test(location.hash)) return location.reload();
      setRoute(readHash());
    };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);

  const go = useCallback((p: string, a = "") => {
    // The hosted demo keeps routes in memory; the full app uses #/page/arg links.
    if (STATIC) setRoute([p, a]);
    else location.hash = "/" + p + (a ? "/" + encodeURIComponent(a) : "");
    window.scrollTo({ top: 0 });
    document.querySelector(".panel-scroll")?.scrollTo({ top: 0 });
  }, []);

  const notify = useCallback((text: string, tone: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    // Errors stay until dismissed, or until something works. Routine notices should not cover actions.
    setToasts((t) => [...t.filter(x=>x.tone==="err" && x.text!==text).slice(-2), { id, text, tone }]);
    if (tone==="ok") window.setTimeout(()=>setToasts(t=>t.filter(x=>x.id!==id)),4600);
  }, []);
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);

  const load = useCallback(async () => {
    const e = epoch.current;
    const [me, mm, cc, ss, chat, ins] = await Promise.all([
      api("/me"), // answers, permissions and email checks change what the checklist shows
      api("/memories"),
      api("/candidates"),
      api("/scenes"),
      api("/chat"),
      api("/insights"),
    ]);
    if (e !== epoch.current) return;
    setUser(me.user);
    setMemories(mm);
    setCandidates(cc.candidates);
    setBlocker(cc.blocked ? cc.reason : "");
    setScenes(ss);
    setInsights(ins);
    setMessages(chat.messages.length ? chat.messages : [{ role: "assistant", content: chat.opening }]);
  }, []);

  const loadScenes = useCallback(async () => {
    const e = epoch.current;
    const ss = await api("/scenes");
    if (e === epoch.current) setScenes(ss);
  }, []);

  const applySession = useCallback((s: any) => {
    epoch.current++;
    dropDrafts();
    leaving(false);
    setMemories([]);
    setCandidates([]);
    setScenes([]);
    setMessages([]);
    setInsights(null);
    setToasts([]);
    setUser(s.user);
    setGuest(false);
    setCsrf(s.csrf);
    setMode(s.mode);
  }, []);

  const perform = useCallback(
    // `fn` may return its own notice, for when what happened is only known afterwards.
    async (fn: () => Promise<void | string>, ok?: string) => {
      setBusy(true);
      try {
        const said = await fn();
        setToasts((t) => t.filter((x) => x.tone !== "err")); // it worked: the last try's error is history
        if (typeof said === "string" ? said : ok) notify((typeof said === "string" ? said : ok)!);
        return true;
      } catch (e) {
        if (!(e instanceof ApiError && e.signedOut)) notify((e as Error).message, "err"); // signing in again is already on screen
        return false;
      } finally {
        setBusy(false);
      }
    },
    [notify],
  );

  const logout = useCallback(async () => {
    const reached = await api("/auth/logout", "POST").then(() => true, (e) => e instanceof ApiError && e.status < 500);
    epoch.current++;
    dropDrafts();
    setToasts([]);
    setUser(null);
    setRoute(["home", ""]);
    if (!STATIC) location.hash = "";
    if (reached) return;
    // The session is still open on the server. Close it as soon as it can be reached, before anyone gets back in.
    leaving(true);
    notify("You're signed out on this screen, but we couldn't reach Soulplex. We'll finish when the connection is back. On a shared computer, wait until then.", "err");
  }, [notify]);

  const finishLeaving = useCallback(async () => {
    if (!isLeaving()) return;
    const s = await api("/me").catch((e) => (e instanceof ApiError && e.status === 401 ? null : undefined));
    if (s === undefined) return; // still out of reach
    if (s) {
      setCsrf(s.csrf);
      if (!(await api("/auth/logout", "POST").then(() => true, () => false))) return;
    }
    leaving(false);
    setToasts((t) => t.filter((x) => x.tone !== "err"));
    notify("You're signed out.");
  }, [notify]);
  useEffect(() => {
    const on = () => void finishLeaving();
    addEventListener("online", on);
    // The phone can be online while Soulplex isn't, and then nothing announces its return.
    const again = setInterval(on, 8000);
    return () => { removeEventListener("online", on); clearInterval(again); };
  }, [finishLeaving]);

  // The session ended while the page was open: back to sign-in, then on to where they were.
  const inside = useRef(false);
  inside.current = !!user;
  useEffect(() => {
    const on = () => {
      if (!inside.current) return;
      inside.current = false;
      epoch.current++;
      setToasts([]);
      setSetup(null);
      setWantAuth("login");
      setUser(null);
      notify("You've been signed out. Sign in to carry on.");
    };
    addEventListener("soulplex-signed-out", on);
    return () => removeEventListener("soulplex-signed-out", on);
  }, [notify]);

  // boot
  useEffect(() => {
    const returned = STATIC ? null : takeMindsReturn(); // back from signing in at Hello Minds
    (async () => {
      // Said once the session is in place: starting a session clears old notices.
      let checked = false;
      let problem = "";
      try {
        const h = await api("/health");
        setMode(h.mode);
        setInviteOnly(!!h.invite_only);
        setInviteRequest(/^(https:|mailto:)/.test(h.invite_request || "") ? h.invite_request : "");
        const hash = location.hash;
        if (hash.startsWith("#invite=")) {
          setInvite(decodeURIComponent(hash.slice(8)).trim());
          setWantAuth("register");
          history.replaceState({}, "", location.pathname);
        }
        if (hash.startsWith("#verify=")) {
          history.replaceState({}, "", location.pathname);
          await api("/auth/verify-email", "POST", { token: decodeURIComponent(hash.slice(8)) });
          checked = true;
        }
      } catch (e) {
        problem = (e as Error).message;
      } finally {
        await finishLeaving();
        const s = isLeaving() ? null : await api("/me").catch(() => null);
        if (s) applySession(s);
        else if (location.hash.startsWith("#/dates/")) setWantAuth("login"); // from one of our emails
        if (checked) notify(s ? "Your email is verified." : "Your email is verified. Sign in to continue.");
        if (problem) notify(problem, "err");
        if (returned) notify(returned.text, returned.tone);
        if (s && returned) go("settings", "minds");
        setLoading(false);
      }
    })();
  }, [applySession, notify, go, finishLeaving]);

  useEffect(() => {
    if (user) load().catch((e) => notify(e.message, "err"));
  }, [user?.id, load, notify]);

  // poll while agents are out
  const active = scenes.some((s) => s.status === "queued" || s.status === "running");
  // the other person may answer any moment: a yes, a withdrawal or a new chat should show at once
  const theirs = page === "dates" && scenes.some((s) => s.id === arg && (s.status === "invited" || (s.status === "completed" && s.introducible && !s.stale)));
  useEffect(() => {
    if (!user) return;
    const refresh = () => void (document.hidden || loadScenes().catch(() => {}));
    const id = setInterval(refresh, active || theirs ? 2500 : 9000);
    document.addEventListener("visibilitychange", refresh); // catch up at once when they come back
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [user?.id, active, theirs, loadScenes]);

  // While someone waits on their email check or the team's approval, notice it without a reload.
  const waiting = !!user && (!user.verified || !user.email_verified);
  const was = useRef({ verified: false, email: false });
  was.current = { verified: !!user?.verified, email: !!user?.email_verified };
  useEffect(() => {
    if (!waiting) return;
    const check = async () => {
      if (document.hidden) return;
      const e = epoch.current;
      const me = await api("/me").catch(() => null);
      if (!me || e !== epoch.current) return;
      const approved = me.user.verified && !was.current.verified;
      const confirmed = me.user.email_verified && !was.current.email;
      if (!approved && !confirmed) return;
      notify(approved ? "You're approved for the pilot." : "Your email is verified.");
      await load().catch(() => {});
    };
    const id = setInterval(check, 20000);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", check);
    };
  }, [user?.id, waiting, load, notify]);

  // tell the person when their twin comes back, when both shared their profiles, and when a chat opens
  const seen = useRef<Map<string, { status: string; revealed: boolean; chat: string }> | null>(null);
  useEffect(() => {
    if (!user) {
      seen.current = null;
      return;
    }
    const prev = seen.current;
    const next = new Map(scenes.map((s) => [s.id, { status: s.status, revealed: !!(s.revealed ?? s.mutual), chat: s.chat ?? "none" }]));
    if (prev) {
      for (const s of scenes) {
        if (page === 'dates' && arg === s.id) continue;
        const before = prev.get(s.id);
        const now = next.get(s.id)!;
        if (before === undefined && s.incoming)
          notify(
            s.status === "invited"
              ? `💌 ${s.partner.name} invited your twin on a date. Accept or decline in Dates.`
              : `💌 ${s.partner.name} invited your twin on a date. Your twin said yes and is on the way.`,
          );
        if (before === undefined) continue;
        if (now.chat === "open" && before.chat !== "open") notify(`💬 Your private chat with ${s.partner.name} is open.`);
        else if (now.revealed && !before.revealed) notify("You both said yes. Someone is waiting to meet you in Dates.");
        else if (s.status === "completed" && before.status !== "completed")
          notify(`Your twin is back from a date with ${s.partner.name}. Replay the conversation.`);
      }
    }
    seen.current = next;
  }, [scenes, user?.id, notify, page, arg]);

  // whenever a date finishes (or a decision changes), refresh what the agent has learned
  const signature = scenes.map((s) => s.id + s.status + s.mine.decision + s.stale + (s.revealed ?? s.mutual)).join("|");
  useEffect(() => {
    if (!user) return;
    const e = epoch.current;
    api("/insights")
      .then((ins) => e === epoch.current && setInsights(ins))
      .catch(() => {});
  }, [user?.id, signature]);

  return (
    <Ctx.Provider
      value={{
        user,
        mode,
        loading,
        busy,
        memories,
        candidates,
        blocker,
        scenes,
        meet,
        insights,
        messages,
        page,
        arg,
        go,
        applySession,
        setUser,
        load,
        loadScenes,
        perform,
        notify,
        toasts,
        dismiss,
        logout,
        setup,
        openSetup,
        guest,
        setGuest,
        wantAuth,
        askAuth,
        inviteOnly,
        inviteRequest,
        invite,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}
