import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, STATIC, setCsrf, type Candidate, type Experience, type Insights, type Memory, type User } from "./api";
import { takeMindsReturn } from "./minds";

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
  insights: Insights | null;
  messages: { role: string; content: string; id?: string }[];
  page: string;
  go: (p: string, arg?: string) => void;
  arg: string;
  applySession: (s: any) => void;
  setUser: (u: User | null) => void;
  load: () => Promise<void>;
  loadScenes: () => Promise<void>;
  perform: (fn: () => Promise<void>, ok?: string) => Promise<boolean>;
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
  invite: string;
};

const Ctx = createContext<Store>(null as unknown as Store);
export const useStore = () => useContext(Ctx);

function readHash() {
  if (STATIC) return ["home", ""];
  const h = location.hash.replace(/^#\/?/, "");
  if (!h || h.startsWith("verify=") || h.startsWith("reset=") || h.startsWith("invite=")) return ["home", ""];
  const [p, a = ""] = h.split("/");
  return [p, decodeURIComponent(a)];
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [mode, setMode] = useState("live");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [blocker, setBlocker] = useState("");
  const [scenes, setScenes] = useState<Experience[]>([]);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [messages, setMessages] = useState<Store["messages"]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [[page, arg], setRoute] = useState<string[]>(readHash());
  const epoch = useRef(0);
  const [setup, setSetup] = useState<number | null>(null);
  const openSetup = useCallback((step: number | null = 0) => setSetup(step), []);
  const [guest, setGuest] = useState(false);
  const [inviteOnly, setInviteOnly] = useState(false);
  const [invite, setInvite] = useState("");
  const [wantAuth, setWantAuth] = useState<"" | "login" | "register">("");
  const askAuth = useCallback((kind: "" | "login" | "register") => {
    setWantAuth(kind);
    setGuest(false);
  }, []);

  useEffect(() => {
    const on = () => setRoute(readHash());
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
    // Keep errors available for dismissal. Routine notices should not cover actions.
    setToasts((t) => [...t.filter(x=>x.tone==="err").slice(-2), { id, text, tone }]);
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
    async (fn: () => Promise<void>, ok?: string) => {
      setBusy(true);
      try {
        await fn();
        if (ok) notify(ok);
        return true;
      } catch (e) {
        notify((e as Error).message, "err");
        return false;
      } finally {
        setBusy(false);
      }
    },
    [notify],
  );

  const logout = useCallback(async () => {
    await api("/auth/logout", "POST").catch(() => {});
    epoch.current++;
    setToasts([]);
    setUser(null);
    setRoute(["home", ""]);
    if (!STATIC) location.hash = "";
  }, []);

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
        const s = await api("/me").catch(() => null);
        if (s) applySession(s);
        if (checked) notify(s ? "Your email is verified." : "Your email is verified. Sign in to continue.");
        if (problem) notify(problem, "err");
        if (returned) notify(returned.text, returned.tone);
        if (s && returned) go("settings", "minds");
        setLoading(false);
      }
    })();
  }, [applySession, notify, go]);

  useEffect(() => {
    if (user) load().catch((e) => notify(e.message, "err"));
  }, [user?.id, load, notify]);

  // poll while agents are out
  const active = scenes.some((s) => s.status === "queued" || s.status === "running");
  useEffect(() => {
    if (!user) return;
    const refresh = () => void (document.hidden || loadScenes().catch(() => {}));
    const id = setInterval(refresh, active ? 2500 : 9000);
    document.addEventListener("visibilitychange", refresh); // catch up at once when they come back
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [user?.id, active, loadScenes]);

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
        else if (now.revealed && !before.revealed) notify(`You both shared your profiles. Meet ${s.partner.name} in Dates.`);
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
        invite,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}
