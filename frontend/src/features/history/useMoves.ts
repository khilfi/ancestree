import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef } from "react";
import { toast } from "sonner";
import { keys, useHistoryMove } from "@/api/queries";
import type { HistoryView } from "@/api/types";
import { ACTION_MS, type Done, offerTryAgain } from "@/lib/notify";

export type Direction = "undo" | "redo";

/** Take back a step, or redo it, with a note that says which and goes the other way. */
export function useMoves() {
  const { mutate: undo, isPending: undoing } = useHistoryMove("undo");
  const { mutate: redo, isPending: redoing } = useHistoryMove("redo");
  // Set at once, unlike `busy`: a second Ctrl+Z pressed straight after the first waits.
  const moving = useRef(false);

  const move = useCallback(
    (direction: Direction, step: string) => {
      if (moving.current) return;
      moving.current = true;
      const run = direction === "undo" ? undo : redo;
      run(step, {
        onSettled: () => {
          moving.current = false;
        },
        onSuccess: ({ done }) => {
          const back: Direction = direction === "undo" ? "redo" : "undo";
          toast(`${direction === "undo" ? "Undone" : "Redone"}: ${done.label}`, {
            duration: ACTION_MS,
            action: {
              label: back === "redo" ? "Redo" : "Undo",
              onClick: () => move(back, done.id),
            },
          });
        },
        onError: (error) => offerTryAgain(error, () => move(direction, step)),
      });
    },
    [undo, redo],
  );
  return { move, busy: undoing || redoing };
}

/** The Undo of a change just made, for its note: what Undo would take back now. If something
 *  else has been changed by the time it's pressed, the engine refuses it, and says so. */
export function useUndoLatest(): () => Done["action"] {
  const client = useQueryClient();
  const { move } = useMoves();
  return () => {
    const step = client.getQueryData<HistoryView>(keys.history)?.undo;
    return step ? { label: "Undo", onClick: () => move("undo", step.id) } : undefined;
  };
}
