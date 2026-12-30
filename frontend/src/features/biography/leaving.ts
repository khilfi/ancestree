import { createContext, useContext, useEffect } from "react";

/** The way out of a life story's window, for what's on its page: `leave` does what it's given,
 *  asking "Discard your changes?" first where words are typed there and not saved; and
 *  `unsaved` tells it of them, by how many boxes hold some. */
export type Leaving = {
  leave: (go: () => void) => void;
  unsaved: (more: 1 | -1) => void;
};

export const LeavingContext = createContext<Leaving>({ leave: (go) => go(), unsaved: () => {} });

export const useLeaving = (): Leaving => useContext(LeavingContext);

/** Words typed in a box of the page aren't saved, for as long as `changed`. */
export function useUnsaved(changed: boolean): void {
  const { unsaved } = useLeaving();
  useEffect(() => {
    if (!changed) return;
    unsaved(1);
    return () => unsaved(-1);
  }, [changed, unsaved]);
}
