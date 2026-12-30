// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NARROW } from "@/lib/media";
import { backCloses } from "./back";

let undo = () => {};
let router: ReturnType<typeof vi.fn<() => void>>;

/** A window over the page, as Radix opens one: Esc closes it. */
function open(role = "dialog"): HTMLElement {
  const shown = document.createElement("div");
  shown.setAttribute("role", role);
  shown.setAttribute("data-state", "open");
  document.body.append(shown);
  const onKey = (event: Event) => {
    if ((event as KeyboardEvent).key !== "Escape" || event.defaultPrevented) return;
    if (shown !== [...document.querySelectorAll('[data-state="open"]')].at(-1)) return;
    event.preventDefault();
    close(shown);
  };
  document.addEventListener("keydown", onKey);
  return shown;
}

/** Closed: it says so at once, and goes when it has faded out. */
function close(shown: HTMLElement) {
  shown.setAttribute("data-state", "closed");
  setTimeout(() => shown.remove(), 5);
}

const isOpen = () => document.querySelector('[data-state="open"]') !== null;
/** Time for the browser's steps, one after another. In turns, not one wait: on a busy computer
 *  a single one can end before the step it waited for has begun. */
async function settled() {
  for (let turn = 0; turn < 12; turn++) await new Promise((done) => setTimeout(done, 5));
}

async function back() {
  window.history.back();
  await settled();
}

/** Going somewhere, as the router does. */
const go = (hash: string) => window.history.pushState({ idx: 1 }, "", hash);

describe("Back in a view-only copy", () => {
  beforeEach(() => {
    window.history.pushState({ idx: 0 }, "", "#/tree");
    undo = backCloses();
    router = vi.fn<() => void>();
    window.addEventListener("popstate", router);
  });

  afterEach(async () => {
    window.removeEventListener("popstate", router);
    undo();
    document.body.replaceChildren();
    await settled();
  });

  it("closes the window that's open, and stays on the page", async () => {
    go("#/tree?person=gran");
    open();
    await settled();

    await back();

    expect(isOpen()).toBe(false);
    expect(window.location.hash).toBe("#/tree?person=gran");
    expect(router).not.toHaveBeenCalled();
    await back();
    expect(window.location.hash).toBe("#/tree");
  });

  it("closes a menu over a window first, then the window", async () => {
    open();
    await settled();
    open("menu");
    await settled();

    await back();
    expect(document.querySelectorAll('[data-state="open"]')).toHaveLength(1);
    await back();
    expect(isOpen()).toBe(false);
    expect(window.location.hash).toBe("#/tree");
  });

  it("leaves no step behind for a window closed with its own button", async () => {
    go("#/tree?person=gran");
    const shown = open();
    await settled();
    close(shown);
    await settled();

    await back();

    expect(window.location.hash).toBe("#/tree");
  });

  it("keeps where a menu led, opened a moment after it closed", async () => {
    const menu = open("menu");
    await settled();
    close(menu);
    await Promise.resolve(); // seen closed, its step not yet off
    go("#/dictionary");
    await settled();
    expect(window.location.hash).toBe("#/dictionary");

    await back();

    expect(window.location.hash).toBe("#/tree");
  });

  it("keeps what the router writes over the page's address a moment after a window closed", async () => {
    go("#/tree?person=gran&draw=fan");
    const shown = open();
    await settled();
    close(shown);
    await Promise.resolve();
    window.history.replaceState({ idx: 1 }, "", "#/tree?person=gran");
    await settled();
    expect(window.location.hash).toBe("#/tree?person=gran");

    await back();

    expect(window.location.hash).toBe("#/tree");
  });

  it("closes nothing, and presses no Esc on the page, at a closed window's step come Forward to", async () => {
    open();
    await settled();
    await back();
    expect(isOpen()).toBe(false);
    const pressed = vi.fn();
    document.addEventListener("keydown", pressed);

    window.history.forward();
    await settled();

    document.removeEventListener("keydown", pressed);
    expect(pressed).not.toHaveBeenCalled(); // it would close the person panel
    expect(window.location.hash).toBe("#/tree");
    expect(window.history.state).toEqual({ idx: 0 });
  });

  it("closes Family facts where it covers the page, on a phone", async () => {
    const onPhone = (phone: boolean) =>
      vi.stubGlobal("matchMedia", (query: string) => ({ matches: phone && query === NARROW }));
    const facts = document.createElement("aside");
    facts.setAttribute("aria-label", "Family facts");
    const onKey = (event: Event) => (event as KeyboardEvent).key === "Escape" && facts.remove();
    document.addEventListener("keydown", onKey);
    onPhone(false);
    document.body.append(facts);
    await settled();
    expect(window.history.state).toEqual({ idx: 0 }); // beside the page: Back is the page's own
    facts.remove();

    onPhone(true);
    document.body.append(facts);
    await settled();
    await back();

    document.removeEventListener("keydown", onKey);
    vi.unstubAllGlobals();
    expect(facts.isConnected).toBe(false);
    expect(window.location.hash).toBe("#/tree");
    expect(router).not.toHaveBeenCalled();
  });

  it("tells the router when Back is pressed at the moment a window closes", async () => {
    go("#/tree?person=gran");
    const shown = open();
    await settled();
    const took = window.history.go.bind(window.history);
    // The browser takes the window's step and Back's as one.
    const merged = vi.spyOn(window.history, "go").mockImplementation(() => took(-2));
    close(shown);
    await settled();
    merged.mockRestore();

    expect(window.location.hash).toBe("#/tree");
    expect(router).toHaveBeenCalled();
  });

  it("tells the router when Back leaves the page a window was carried to", async () => {
    // Family facts stays open as Tree is chosen beneath it, and Back comes before it has a step.
    open();
    await settled();
    go("#/timeline");

    window.history.back();
    await settled();

    expect(window.location.hash).toBe("#/tree");
    expect(router).toHaveBeenCalledOnce();
    await back(); // it has a step here now: Back closes it
    expect(isOpen()).toBe(false);
    expect(window.location.hash).toBe("#/tree");
    expect(router).toHaveBeenCalledOnce();
  });

  it("lets the viewer go on when the browser never takes the step back", async () => {
    const shown = open();
    await settled();
    const never = vi.spyOn(window.history, "go").mockImplementation(() => {});
    close(shown);
    await settled();
    go("#/dictionary");
    expect(window.location.hash).toBe("#/tree"); // waiting for the step

    await vi.waitFor(() => expect(window.location.hash).toBe("#/dictionary"), { timeout: 2000 });

    go("#/map");
    expect(window.location.hash).toBe("#/map");
    expect(never).toHaveBeenCalledOnce();
    never.mockRestore();
  });

  it("doesn't ask again for a step the browser never took, and still closes what's next", async () => {
    const shown = open();
    await settled();
    const never = vi.spyOn(window.history, "go").mockImplementation(() => {});
    close(shown);
    await new Promise((done) => setTimeout(done, 1100));
    open("menu");
    await settled();
    expect(never).toHaveBeenCalledOnce();
    never.mockRestore();

    await back();

    expect(isOpen()).toBe(false);
    expect(window.location.hash).toBe("#/tree");
  });

  it("goes back past a window that led somewhere, such as Search", async () => {
    const search = open();
    await settled();
    const long = window.history.length;
    close(search);
    go("#/tree?person=gran");
    await settled();
    expect(window.history.length).toBe(long); // in the window's own step, not one after it
    expect(window.location.hash).toBe("#/tree?person=gran");

    await back();

    expect(window.location.hash).toBe("#/tree");
    expect(isOpen()).toBe(false);
  });
});
