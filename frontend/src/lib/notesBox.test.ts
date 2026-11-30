// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { notesBox, onNotes, watchNotes } from "./notesBox";

/*
 * Where the notes are on screen (D103), read from sonner's list as it stacks them: told as they
 * come, stack and grow; but not as they go, nor as they're spread out, pointed at.
 */

let section: HTMLElement;
let stop: (() => void) | undefined;

/** Sonner's list at the foot of the window, 312 wide, its notes there by their heights, the
 *  front first. */
function notes(...heights: number[]): void {
  section.replaceChildren();
  if (!heights.length) return;
  const list = document.createElement("ol");
  list.dataset.sonnerToaster = "true";
  list.style.setProperty("--front-toast-height", `${heights[0]}px`);
  list.getBoundingClientRect = () => ({ left: 24, right: 336, top: 576, bottom: 576 }) as DOMRect;
  for (const [index] of heights.entries()) {
    const note = document.createElement("li");
    note.dataset.sonnerToast = "";
    note.dataset.front = String(index === 0);
    note.dataset.removed = "false";
    note.dataset.expanded = "false";
    list.append(note);
  }
  section.append(list);
}

const spread = (on: boolean) => {
  for (const note of section.querySelectorAll<HTMLElement>("[data-sonner-toast]")) {
    note.dataset.expanded = String(on);
  }
};

/** The change told, a moment later. */
const told = () => new Promise((done) => setTimeout(done, 0));

beforeEach(() => {
  section = document.createElement("section");
  document.body.append(section);
  stop = watchNotes(section);
});
afterEach(() => {
  stop?.();
  document.body.replaceChildren();
});

it("is the front note's box, and those behind it peeking above; a whole stack's top beside it", async () => {
  expect(notesBox()).toBeNull();
  notes(58);
  await told();
  expect(notesBox()).toEqual({ left: 24, right: 336, bottom: 576, top: 518, stackTop: 490 });
  notes(58, 58);
  await told();
  expect(notesBox()?.top).toBe(504);
  notes(58, 58, 58, 58, 58); // three shown, however many
  await told();
  expect(notesBox()).toMatchObject({ top: 490, stackTop: 490 });
});

it("is told as they come, grow and stack, but not as they go", async () => {
  const heard = vi.fn();
  const quiet = onNotes(heard);
  notes(58);
  await told();
  notes(124, 58); // a taller one in front
  await told();
  notes(58, 124, 58); // a stack of three would be higher, but this one is lower
  await told();
  expect(heard).toHaveBeenCalledTimes(2);
  notes(58, 58, 58);
  await told();
  notes(58, 58); // the last of them gone
  await told();
  notes(58);
  await told();
  expect(notesBox()).toMatchObject({ top: 518, stackTop: 490 });
  expect(heard).toHaveBeenCalledTimes(2);
  notes();
  await told();
  expect(notesBox()).toBeNull();
  expect(heard).toHaveBeenCalledTimes(2);
  notes(58);
  await told();
  expect(heard).toHaveBeenCalledTimes(3);
  quiet();
  notes(58, 58);
  await told();
  expect(heard).toHaveBeenCalledTimes(3);
});

it("says nothing as they're spread out, pointed at, or back; but a note come meanwhile, it does", async () => {
  notes(58, 58, 58);
  await told();
  const before = notesBox();
  const heard = vi.fn();
  const quiet = onNotes(heard);
  spread(true);
  await told();
  spread(false);
  await told();
  expect(notesBox()).toEqual(before);
  expect(heard).not.toHaveBeenCalled();
  spread(true);
  section.querySelector("ol")?.style.setProperty("--front-toast-height", "124px");
  await told();
  expect(heard).toHaveBeenCalledOnce();
  expect(notesBox()?.top).toBe(576 - 124 - 28);
  quiet();
});

it("counts none being taken away, and waits for a height not yet known", async () => {
  notes(58, 58);
  for (const note of section.querySelectorAll<HTMLElement>("[data-sonner-toast]")) {
    note.dataset.removed = "true";
  }
  await told();
  expect(notesBox()).toBeNull();
  notes(0);
  await told();
  expect(notesBox()).toBeNull();
});
