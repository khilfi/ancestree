import { type ReactNode, useEffect, useRef, useState } from "react";
import { type Location, useBlocker } from "react-router";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { useEscape } from "@/lib/escape";

/** What of an address keeps the form open: the page, and whose panel is on it, or a new person's,
 *  or how two are related in its place. The rest is how the page is drawn, the tree's layout and
 *  its filters, and the form stays open as it changes. */
function formAt({ pathname, search }: Location): string {
  const params = new URLSearchParams(search);
  return JSON.stringify([pathname, ...["person", "new", "relate"].map((name) => params.get(name))]);
}

/**
 * Typed changes are never thrown away without a question, for a form that's part of
 * the page, as the person form is. **Cancel** and Esc ask "Discard your changes?" first when
 * something has changed, and so does leaving it for another address, or closing the window.
 * Esc in the question, or **Keep editing**, goes back to the form as it was; **Discard** leaves.
 * With nothing changed, they leave at once.
 *
 * `changed` is asked each time it's needed, so a form that has just saved has nothing to lose.
 */
export function useDiscardGuard(
  changed: () => boolean,
  leave: () => void,
): { cancel: () => void; question: ReactNode } {
  const now = useRef(changed);
  now.current = changed;
  const discarded = useRef(false); // left on purpose: what follows asks nothing more
  const unsaved = () => !discarded.current && now.current();
  const [asking, setAsking] = useState(false);

  // Leaving for another address asks first, inside the app.
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      unsaved() && formAt(currentLocation) !== formAt(nextLocation),
  );
  // And so does closing the window, in the browser's own words.
  useAskOnClosing(changed());

  const cancel = () => {
    if (unsaved()) setAsking(true);
    else leave();
  };
  // Esc is Cancel, when nothing opened after the form is still open.
  useEscape(cancel);

  const blocked = blocker.state === "blocked";
  const keep = () => {
    setAsking(false);
    if (blocked) blocker.reset?.();
  };
  const discard = () => {
    setAsking(false);
    if (blocked) {
      blocker.proceed?.();
      return;
    }
    discarded.current = true;
    leave();
  };
  const question = <DiscardQuestion open={asking || blocked} onKeep={keep} onDiscard={discard} />;
  return { cancel, question };
}

/**
 * The same question for a dialog's form, by the user's answer of 19–20 Nov 2026: Add a
 * relative, and a relationship kind. Its **Cancel**, Esc and × ask "Discard your changes?" first
 * when something has been typed, and so does closing the window; with nothing typed, they close
 * it at once. Esc reaches the dialog itself first, so the dialog calls `cancel` for it, as for ×,
 * from its `onOpenChange`. A dialog covers the page, so nothing guards leaving it for another
 * address: React Router keeps one such guard at a time, the person form's, which may be open
 * behind it.
 *
 * An Esc that reaches the dialog while the question is open is the question's: Keep editing.
 * Radix hands Esc to a dialog opened over another only once it has drawn both again, a moment
 * after the question shows, and an Esc pressed in that moment went to the dialog under it, which
 * asked again, so the question stayed.
 */
export function useDialogDiscard(
  changed: () => boolean,
  leave: () => void,
): { cancel: () => void; question: ReactNode } {
  const now = useRef(changed);
  now.current = changed;
  const [asking, setAsking] = useState(false);
  const open = useRef(false); // asking, as the next key finds it
  const ask = (next: boolean) => {
    open.current = next;
    setAsking(next);
  };
  useAskOnClosing(changed());
  const cancel = () => {
    if (open.current) ask(false);
    else if (now.current()) ask(true);
    else leave();
  };
  const question = (
    <DiscardQuestion
      open={asking}
      onKeep={() => ask(false)}
      onDiscard={() => {
        ask(false);
        leave();
      }}
    />
  );
  return { cancel, question };
}

/**
 * The same question before AncesTree starts again, to update or on another family, which takes
 * the page away as closing the window does, though nothing in the browser asks. What isn't saved
 * is found as closing finds it: the page is told it's closing, so a story still being typed is
 * saved, and a form with changes says so. `first` then asks, or does it at once.
 */
export function useAskFirst(): { first: (go: () => void) => void; question: ReactNode } {
  const [waiting, setWaiting] = useState<{ go: () => void } | null>(null);
  const first = (go: () => void) => {
    const closing = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(closing);
    if (closing.defaultPrevented) setWaiting({ go });
    else go();
  };
  const question = (
    <DiscardQuestion
      open={waiting !== null}
      onKeep={() => setWaiting(null)}
      onDiscard={() => {
        setWaiting(null);
        waiting?.go();
      }}
    />
  );
  return { first, question };
}

/** Closing the window with something changed asks first, in the browser's own words. */
function useAskOnClosing(dirty: boolean): void {
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
}

/** "Discard your changes?": **Keep editing**, or Esc, goes back; **Discard** leaves. */
function DiscardQuestion({
  open,
  onKeep,
  onDiscard,
}: {
  open: boolean;
  onKeep: () => void;
  onDiscard: () => void;
}) {
  return (
    <AlertDialog open={open} onOpenChange={(next) => !next && onKeep()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Discard your changes?</AlertDialogTitle>
          <AlertDialogDescription>
            You've changed this form but haven't saved it.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Keep editing</AlertDialogCancel>
          <AlertDialogAction
            onClick={(event) => {
              event.preventDefault(); // closed by leaving, never as Keep editing
              onDiscard();
            }}
          >
            Discard
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
