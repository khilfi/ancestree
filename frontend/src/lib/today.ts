import { useSyncExternalStore } from "react";

/*
 * The day it is here, which ages and the timeline's "today" are told from. AncesTree runs
 * for weeks, its window only hidden, and a view-only copy may stay open on a phone as long: read
 * once, the day would stay the one the page opened on. It's looked at each minute, and as the
 * window comes back, since no timer runs while a computer sleeps.
 */

let day = new Date();
const listeners = new Set<() => void>();
let timer: ReturnType<typeof setInterval> | undefined;

function today(): Date {
  const now = new Date();
  if (now.toDateString() !== day.toDateString()) day = now;
  return day;
}

function look(): void {
  const before = day;
  if (today() !== before) for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  if (listeners.size === 0) {
    timer = setInterval(look, 60_000);
    window.addEventListener("focus", look);
    document.addEventListener("visibilitychange", look);
  }
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    clearInterval(timer);
    window.removeEventListener("focus", look);
    document.removeEventListener("visibilitychange", look);
  };
}

/** The day it is, to tell an age from: the next one from midnight on. */
export function useToday(): Date {
  return useSyncExternalStore(subscribe, today);
}
