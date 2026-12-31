import { useState } from "react";
import { useStore } from "./store";

/** Half-written words survive a trip to another page. Kept in this tab's memory only, and dropped at sign-out, so nothing
 *  is left behind on a shared computer. */
const kept = new Map<string, string>();
export const dropDrafts = () => kept.clear();

export function useDraft(name: string, start = ""): [string, (text: string) => void] {
  const { user } = useStore();
  const [, redraw] = useState(0);
  const key = (user?.id ?? "") + "|" + name;
  const write = (next: string) => {
    if (next === start) kept.delete(key);
    else kept.set(key, next);
    redraw((n) => n + 1);
  };
  return [kept.get(key) ?? start, write];
}
