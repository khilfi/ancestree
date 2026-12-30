// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UndoRedo } from "./UndoRedo";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Callbacks = { onSettled?: () => void };

type Steps = Record<"undo" | "redo", { id: string; label: string; at: string } | null>;
const now = vi.hoisted(() => ({ steps: {} as Steps, busy: false }));
const both: Steps = {
  undo: { id: "add-hassan", label: "Add Hassan", at: "2026-01-01T00:00:00Z" },
  redo: { id: "edit-aminah", label: "Edit Aminah", at: "2026-01-01T00:00:00Z" },
};

const moves = vi.hoisted(() => ({
  undo: vi.fn<(step: string, callbacks: Callbacks) => void>(),
  redo: vi.fn<(step: string, callbacks: Callbacks) => void>(),
}));

vi.mock("@/api/queries", () => ({
  useHistory: () => ({ data: now.steps }),
  useHistoryMove: (direction: "undo" | "redo") => ({
    mutate: moves[direction],
    isPending: direction === "undo" && now.busy,
  }),
}));

/** The server has answered the latest undo or redo. */
function answer(move: typeof moves.undo) {
  move.mock.lastCall?.[1].onSettled?.();
}

function press(key: string, options: KeyboardEventInit = {}, target: EventTarget = window) {
  const event = new KeyboardEvent("keydown", {
    key,
    ctrlKey: true,
    bubbles: true,
    cancelable: true,
    ...options,
  });
  act(() => {
    target.dispatchEvent(event);
  });
  return event;
}

describe("Ctrl+Z and Ctrl+Y", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    moves.undo.mockReset();
    moves.redo.mockReset();
    now.steps = both;
    now.busy = false;
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root.render(<UndoRedo />));
  });

  afterEach(() => {
    act(() => root.unmount());
    vi.unstubAllGlobals();
    document.body.replaceChildren();
  });

  it("undo and redo the latest change, naming the step they expect", () => {
    expect(press("z").defaultPrevented).toBe(true);
    expect(moves.undo).toHaveBeenCalledWith("add-hassan", expect.anything());
    answer(moves.undo);

    press("y");
    expect(moves.redo).toHaveBeenCalledWith("edit-aminah", expect.anything());
    answer(moves.redo);

    press("Z", { shiftKey: true });
    expect(moves.redo).toHaveBeenCalledTimes(2);
  });

  it("stay the field's own while typing", () => {
    const field = document.createElement("input");
    document.body.append(field);
    expect(press("z", {}, field).defaultPrevented).toBe(false);
    expect(moves.undo).not.toHaveBeenCalled();
  });

  it("wait while a dialog is open", () => {
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.append(dialog);
    press("z");
    expect(moves.undo).not.toHaveBeenCalled();
  });

  it.each(["menu", "listbox"])("wait while a %s is open", (role) => {
    const open = document.createElement("div");
    open.setAttribute("role", role);
    open.dataset.state = "open";
    document.body.append(open);
    press("z");
    press("y");
    expect(moves.undo).not.toHaveBeenCalled();
    expect(moves.redo).not.toHaveBeenCalled();
  });

  it("wait for the one before to finish", () => {
    press("z");
    press("z");
    expect(moves.undo).toHaveBeenCalledTimes(1);
    answer(moves.undo);
    press("z");
    expect(moves.undo).toHaveBeenCalledTimes(2);
  });

  it("leave other keys alone", () => {
    press("z", { ctrlKey: false });
    press("z", { altKey: true });
    press("s");
    expect(moves.undo).not.toHaveBeenCalled();
    expect(moves.redo).not.toHaveBeenCalled();
  });

  it("leave the keyboard on Undo as it's pressed, and once there's nothing left to undo", () => {
    // The hint that shows as Undo takes the focus measures itself, as jsdom can't.
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    const again = () => act(() => root.render(<UndoRedo />));
    const button = (name: string) => document.querySelector(`button[aria-label^="${name}"]`);
    const undo = button("Undo") as HTMLButtonElement;
    act(() => undo.focus());
    act(() => undo.click());
    expect(moves.undo).toHaveBeenCalledTimes(1);
    now.busy = true;
    again();
    // Switched off, a browser takes the focus from it.
    expect(undo.disabled).toBe(false);

    now.busy = false;
    now.steps = { ...both, undo: null };
    again();
    expect(undo.disabled).toBe(false);
    expect(undo.getAttribute("aria-disabled")).toBe("true");
    expect(undo.getAttribute("aria-label")).toBe("Nothing to undo");
    act(() => undo.click());
    expect(moves.undo).toHaveBeenCalledTimes(1);

    // Left, it's off as before, and Tab passes it by.
    act(() => (button("Redo") as HTMLButtonElement).focus());
    expect(undo.disabled).toBe(true);
  });
});
