import { useEffect, useRef, useState } from "react";
import type { SoulWorld } from "./engine";

let unavailable = false;
let instance: SoulWorld | null = null;
const waiters: ((w: SoulWorld) => void)[] = [];

/** Run fn against the world once it exists (it loads lazily). */
export function withWorld(fn: (w: SoulWorld) => void) {
  if (instance) fn(instance);
  else if (!unavailable) waiters.push(fn);
}

/** The islands are about 860 kB of script. Skip them where they would cost more than they give. */
function lightDevice() {
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean; effectiveType?: string } };
  if (nav.connection?.saveData || /(^|-)2g$/.test(nav.connection?.effectiveType ?? "")) return true;
  if (nav.deviceMemory && nav.deviceMemory <= 2) return true;
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return !gl;
  } catch {
    return true;
  }
}

export function WorldCanvas() {
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let disposed = false;
    let world: SoulWorld | null = null;
    unavailable = false;
    const fail = () => {
      if (disposed) return;
      instance = null;
      unavailable = true;
      waiters.splice(0);
      setFailed(true);
      document.documentElement.classList.add("flat-world");
    };
    const element = host.current;
    element?.addEventListener("webglcontextlost", fail, true);
    if (lightDevice()) fail();
    else import("./engine")
      .then(({ SoulWorld }) => {
        if (disposed || !host.current) return;
        try {
          world = new SoulWorld(host.current);
        } catch {
          fail();
          return;
        }
        instance = world;
        (window as any).__soulplexWorld = world; // handy for debugging and visual tests
        waiters.splice(0).forEach((fn) => fn(world!));
        requestAnimationFrame(() => setReady(true));
      })
      .catch(fail);
    return () => {
      disposed = true;
      element?.removeEventListener("webglcontextlost", fail, true);
      document.documentElement.classList.remove("flat-world");
      unavailable = false;
      world?.dispose();
      instance = null;
    };
  }, []);
  return (
    <div className={"world-layer" + (ready ? " ready" : "") + (failed ? " failed" : "")} aria-hidden="true">
      <div ref={host} className="world-host" />
      <div className="world-vignette" />
    </div>
  );
}
