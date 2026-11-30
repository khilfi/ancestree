// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { toast } from "sonner";
import { afterEach, expect, it } from "vitest";
import { holdPanel } from "@/lib/notesBeside";
import { Notes } from "./Root";

/*
 * The notes in the corner (D103): where they were, 24 pixels in from the window's right, with no
 * panel open; with someone's panel open, 24 pixels clear of it, narrowed to the view beside it
 * where that's narrower than a note; and back where they were once it closes.
 */

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Someone's panel, its left edge `left` pixels into a window `width` across. */
function openPanel(width: number, left: number): HTMLElement {
  Object.defineProperty(document.documentElement, "clientWidth", {
    configurable: true,
    get: () => width,
  });
  const group = document.createElement("div");
  const panel = document.createElement("div");
  group.append(panel);
  document.body.append(group);
  group.getBoundingClientRect = () => ({ left: 0, right: width, x: 0 }) as DOMRect;
  panel.getBoundingClientRect = () => ({ left, right: width, x: left }) as DOMRect;
  return panel;
}

/** Where sonner puts its notes: their right edge, a note's width, and its colour, the app's own,
 *  which a width given must join, not replace. */
function notesNow(): { right: string; width: string; colour: string } {
  const list = document.querySelector<HTMLElement>("[data-sonner-toaster]");
  const now = (name: string) => list?.style.getPropertyValue(name) ?? "no notes";
  return { right: now("--offset-right"), width: now("--width"), colour: now("--normal-bg") };
}

const COLOUR = "var(--popover)";

afterEach(() => {
  holdPanel(null);
  toast.dismiss();
  document.body.replaceChildren();
});

it("puts the notes beside someone's open panel, and back in the corner once it closes", async () => {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<Notes />));
  // Sonner takes in a note a moment after it's raised.
  await act(async () => {
    toast.success("Saved.");
    await new Promise((done) => setTimeout(done, 20));
  });
  expect(notesNow()).toEqual({ right: "24px", width: "356px", colour: COLOUR });

  // 800 pixels across, the panel 440 wide: the view beside it 360, a note 312.
  const panel = openPanel(800, 360);
  act(() => holdPanel(panel));
  expect(notesNow()).toEqual({ right: "464px", width: "312px", colour: COLOUR });

  act(() => holdPanel(null));
  expect(notesNow()).toEqual({ right: "24px", width: "356px", colour: COLOUR });
  act(() => root.unmount());
});
