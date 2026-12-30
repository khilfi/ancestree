import { Redo2Icon, Undo2Icon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useHistory } from "@/api/queries";
import { Hint } from "@/components/Hint";
import { Button } from "@/components/ui/button";
import { typing } from "@/lib/keyboard";
import { type Direction, useMoves } from "./useMoves";

/** What's open over the page. A list that's always there, as a search's may be, isn't. */
const OPEN = [
  '[role="dialog"]',
  '[role="alertdialog"]',
  '[role="menu"][data-state="open"]',
  '[role="listbox"][data-state="open"]',
].join(",");

/**
 * Undo and Redo in the top bar, and Ctrl+Z, Ctrl+Y or Ctrl+Shift+Z. They take back
 * or redo the latest change to the tree, on any page. In a text field or the story editor
 * the keys stay the field's own.
 */
export function UndoRedo() {
  const history = useHistory();
  const { move, busy } = useMoves();

  const next = useCallback(
    (direction: Direction) => {
      const step = direction === "undo" ? history.data?.undo : history.data?.redo;
      if (step && !busy) move(direction, step.id);
    },
    [history.data, busy, move],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key !== "z" && key !== "y") return;
      // A dialog, a menu or a list that's open has the keys, like a field being typed in.
      if (typing(event.target) || document.querySelector(OPEN)) return;
      event.preventDefault();
      next(key === "y" || event.shiftKey ? "redo" : "undo");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [next]);

  const undoStep = history.data?.undo;
  const redoStep = history.data?.redo;
  // A button pressed by keyboard keeps the focus, while its step is on its way and once there's
  // none left: switched off, it would lose it to the page, and each press after the first.
  const [focused, setFocused] = useState<Direction | null>(null);
  const keeping = (direction: Direction, step: unknown) => ({
    disabled: !step && focused !== direction,
    "aria-disabled": !step || busy,
    className: "aria-disabled:opacity-50",
    onClick: () => next(direction),
    onFocus: () => setFocused(direction),
    onBlur: () => setFocused(null),
  });
  return (
    <div className="flex items-center">
      <Hint label={undoStep ? `Undo: ${undoStep.label} (Ctrl+Z)` : "Nothing to undo"}>
        <Button
          variant="ghost"
          size="icon-sm"
          {...keeping("undo", undoStep)}
          aria-label={undoStep ? `Undo: ${undoStep.label}` : "Nothing to undo"}
        >
          <Undo2Icon />
        </Button>
      </Hint>
      <Hint label={redoStep ? `Redo: ${redoStep.label} (Ctrl+Y)` : "Nothing to redo"}>
        <Button
          variant="ghost"
          size="icon-sm"
          {...keeping("redo", redoStep)}
          aria-label={redoStep ? `Redo: ${redoStep.label}` : "Nothing to redo"}
        >
          <Redo2Icon />
        </Button>
      </Hint>
    </div>
  );
}
