/**
 * Back closes what's open, in a copy. On a phone, Back is how a window is closed; the
 * browser knows only of addresses, so with a life story, a menu, Me or Family facts open, it
 * would step off the page underneath, and from the first page it would leave the copy.
 *
 * Each window open over the page has a step of its own in the browser's history, with the page's
 * own address. Back takes the step off, and the window on top is closed as Esc closes it.
 * Closed any other way, its step is taken off after it.
 */
import { NARROW } from "@/lib/media";

/** Everything open over the page: dialogs, and menus and lists while they're open. */
const OPEN = [
  '[role="dialog"]:not([data-state="closed"])',
  '[role="alertdialog"]:not([data-state="closed"])',
  '[role="menu"][data-state="open"]',
  '[role="listbox"][data-state="open"]',
].join(",");
/** On a phone, Family facts covers the page too; in a wider window it stands beside it. */
const FACTS = 'aside[aria-label="Family facts"]';

type Step = { over?: number } | null;

/** How long the browser has to take a step back, in ms: it needs a few. */
const WAIT = 1000;

/** How many windows the step the browser is at stands for. */
const steps = (): number => (window.history.state as Step)?.over ?? 0;
const windows = (): number =>
  document.querySelectorAll(OPEN).length +
  (window.matchMedia?.(NARROW).matches ? document.querySelectorAll(FACTS).length : 0);

/** From now on Back closes what's open first. Before the router is made, so that this hears of
 *  each step first: the router isn't told of steps that change no address. Returns what undoes
 *  it, for tests. */
export function backCloses(): () => void {
  const { pushState, replaceState } = window.history;
  let ours = false; // a step taken here, not by the viewer: it's taken a moment later
  let waiting: number | undefined; // for that step, though not for ever
  let from = ""; // where it was asked for
  let here = window.location.href; // the page the router was last on
  const after: (() => void)[] = []; // what the router asked for meanwhile

  /** The step is over: what the router asked for meanwhile, now. */
  const letGo = () => {
    window.clearTimeout(waiting);
    ours = false;
    for (const each of after.splice(0)) each();
  };

  // Going somewhere from a window, such as someone found by Search, takes the window's step.
  window.history.pushState = (...step: Parameters<History["pushState"]>) => {
    if (ours) return void after.push(() => window.history.pushState(...step));
    (steps() > 0 ? replaceState : pushState).apply(window.history, step);
    here = window.location.href;
  };
  window.history.replaceState = (...step: Parameters<History["replaceState"]>) => {
    if (ours) return void after.push(() => window.history.replaceState(...step));
    replaceState.apply(window.history, step);
    here = window.location.href;
  };

  const look = () => {
    if (ours) return;
    const open = windows();
    for (let next = steps() + 1; next <= open; next++) {
      pushState.call(window.history, { ...window.history.state, over: next }, "");
    }
    if (open < steps()) {
      ours = true;
      from = window.location.href;
      waiting = window.setTimeout(giveUp, WAIT);
      window.history.go(open - steps());
    }
  };

  // The browser never took the step: it's left behind, no window's now, so that it isn't asked
  // for again. Back from it stays on the page once; every link still works.
  const giveUp = () => {
    letGo();
    if (steps() > windows()) {
      replaceState.call(window.history, { ...window.history.state, over: windows() }, "");
    }
    look();
  };

  const onStep = (event: PopStateEvent) => {
    const moved = window.location.href !== here;
    here = window.location.href;
    if (ours) {
      // Back at that very moment may have been taken with it: the router hears where that led.
      if (window.location.href === from) event.stopImmediatePropagation();
      letGo();
      look();
      return;
    }
    // Another page, where a window was carried to this one with no step yet: the router hears.
    // Or a step left behind by a window long closed.
    if (moved || windows() <= steps()) return look();
    event.stopImmediatePropagation();
    (document.activeElement ?? document.body).dispatchEvent(
      new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }),
    );
  };

  window.addEventListener("popstate", onStep);
  const watching = new MutationObserver(look);
  watching.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["data-state"],
  });
  return () => {
    watching.disconnect();
    window.clearTimeout(waiting);
    window.removeEventListener("popstate", onStep);
    Object.assign(window.history, { pushState, replaceState });
  };
}
