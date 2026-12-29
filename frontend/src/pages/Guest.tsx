import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Eye, Lock, MousePointerClick, Map as MapIcon, Sparkles } from "lucide-react";
import { useStore } from "../store";
import { Brand } from "../ui";
import { withWorld } from "../world/WorldCanvas";
import { startIslandFeed, stopIslandFeed, useIslandActivity } from "../islandFeed";
import { IslandGrid, IslandCard, LiveDates, SceneControls } from "./LiveDates";
import { SheetTabs, useSheetInsets } from "./SheetTabs";

/**
 * Visitors can watch anonymous twins on the islands without an account. What the twins say stays private.
 * Sending your own twin needs one.
 */
export function Guest() {
  const { setGuest, askAuth } = useStore();
  const d = useIslandActivity();
  const [island, setIsland] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [tab, setTab] = useState("live"); // phone / tablet bottom-sheet tab. They came to see a date, so that is what opens
  const [folded, setFolded] = useState(false);
  const [theatre, setTheatre] = useState(false);
  const sheet = useRef<HTMLDivElement>(null);
  useSheetInsets(sheet);
  const openTab = (t: string) => {
    setTab(t);
    setFolded(false);
  };

  useEffect(() => {
    startIslandFeed("/public/island");
    withWorld((w) => {
      w.setDate(null);
      w.setMode("home");
      w.onIsland = (id) => {
        setSel(null);
        setIsland(id);
        openTab("islands");
      };
      w.onCouple = (id) => {
        setSel(id);
        openTab("live");
      };
    });
    return () => {
      stopIslandFeed();
      withWorld((w) => {
        w.onIsland = undefined;
        w.onCouple = undefined;
        w.focusCouple(null);
      });
    };
  }, []);

  useEffect(() => {
    withWorld((w) => {
      if (sel && w.focusCouple(sel, 0)) return;
      w.focusCouple(null);
      w.focusIsland(island, 0);
    });
  }, [sel, island]);

  useEffect(() => {
    if (sel && d && !d.live.some((l) => l.id === sel)) setSel(null);
  }, [d, sel]);

  const pick = (id: string | null) => {
    setSel(id);
    if (id) openTab("live");
    const l = d?.live.find((x) => x.id === id);
    if (l) setIsland(l.type);
  };

  const opened = useRef(false);
  useEffect(() => {
    if (opened.current || !d?.live.some((l) => l.id === "ambient-cafe")) return;
    opened.current = true;
    pick("ambient-cafe");
  }, [d]);

  return (
    <div ref={sheet} className={"home guest tab-" + tab + (folded ? " folded" : "") + (theatre ? " theatre" : "")}>
      <SheetTabs
        tab={tab}
        onTab={openTab}
        collapsed={folded}
        onToggle={() => setFolded((f) => !f)}
        tabs={[
          ["about", "Welcome"],
          ["islands", "Islands"],
          ["live", "Example dates"],
        ]}
      />
      <SceneControls theatre={theatre} onTheatre={setTheatre} onReset={() => (setSel(null), setIsland(null))} />
      <div className="home-left">
        <div className="glass card guest-card">
          <div className="guest-top">
            <button className="link" onClick={() => setGuest(false)} aria-label="Back to the start page">
              <ArrowLeft size={15} />
            </button>
            <Brand small />
            <span className="tag">
              <Eye size={12} /> Visitor
            </span>
          </div>
          <h2>Watch an example date</h2>
          <p>
            These twins are fictional and their conversations are written examples. Pick a date to see where they are and
            read it. What real members' twins say is only ever shown to the two of them.
          </p>
          <div className="guest-lock">
            <Lock size={14} />
            <span>To send your own twin on a date, create your twin first.</span>
          </div>
          <div className="btn-row">
            <button className="btn primary" onClick={() => askAuth("register")}>
              <Sparkles size={15} /> Create my twin
            </button>
            <button className="btn ghost" onClick={() => askAuth("login")}>
              Sign in
            </button>
          </div>
        </div>
        {island ? (
          <IslandCard id={island} d={d} selected={sel} onSelect={pick} onClose={() => (setSel(null), setIsland(null))} />
        ) : (
          <div className="glass card ideas">
            <h3>
              <MapIcon size={15} /> 10 date islands
            </h3>
            <IslandGrid d={d} island={island} onIsland={(id) => (setSel(null), setIsland(id))} />
            <p className="fine">Each island hosts one kind of date at 2-3 spots. Tap one to fly there.</p>
          </div>
        )}
      </div>
      <div className="home-right">
        <LiveDates d={d} island={island} selected={sel} onSelect={pick} onIsland={(id) => (setSel(null), setIsland(id))} max={40} />
        <p className="hint">
          <MousePointerClick size={14} /> Drag to look around · click an island or a couple · keyboard: use the lists
        </p>
      </div>
    </div>
  );
}
