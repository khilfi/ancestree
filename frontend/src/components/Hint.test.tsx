// @vitest-environment jsdom
/** Hints beside controls, and on a touch screen none. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Hint } from "./Hint";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | undefined;

/** A button with a hint, the focus on it, with a mouse or a finger to point. */
function focused(pointer: "fine" | "coarse") {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === `(pointer: ${pointer})`,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() =>
    root?.render(
      <Hint label="Choose which person you are">
        <button type="button">Me</button>
      </Hint>,
    ),
  );
  act(() => host.querySelector("button")?.focus());
  return document.querySelector('[role="tooltip"]')?.textContent;
}

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

describe("Hint", () => {
  it("shows beside a control the keyboard has brought the focus to", () => {
    expect(focused("fine")).toBe("Choose which person you are");
  });

  it("never shows on a touch screen, where it would lie over what's below", () => {
    expect(focused("coarse")).toBeUndefined();
  });
});
