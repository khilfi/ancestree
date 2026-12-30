// @vitest-environment jsdom
/**
 * A hint: shown as the keyboard brings the focus to its control, and not as the app puts the
 * focus back, a dialog closed with Enter or Esc.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Hint } from "./Hint";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | undefined;

beforeEach(() => {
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
      <Hint label="Search people (Ctrl+K)">
        <button type="button">Search</button>
      </Hint>,
    ),
  );
});

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

/** The focus on the button after a key, as a browser has it: focus that shows. */
async function focusAfter(key: string): Promise<string | undefined> {
  const button = document.querySelector("button");
  if (!button) throw new Error("No button");
  const matches = button.matches.bind(button);
  button.matches = (asked: string) =>
    asked === ":focus-visible" ? document.activeElement === button : matches(asked);
  await act(async () => {
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
    button.focus();
    await new Promise((done) => setTimeout(done, 20));
  });
  return document.querySelector('[role="tooltip"]')?.textContent ?? undefined;
}

it("shows as Tab brings the focus to its control", async () => {
  expect(await focusAfter("Tab")).toBe("Search people (Ctrl+K)");
});

it.each(["Enter", "Escape"])(
  "shows nothing as %s closes a dialog, the focus put back",
  async (key) => {
    expect(await focusAfter(key)).toBeUndefined();
  },
);
