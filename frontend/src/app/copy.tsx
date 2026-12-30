import { createContext, type ReactNode, useContext } from "react";
import { stillToArrive, useFamilyFolder, useKeptByTheKeeper } from "@/api/familyFolder";

/** What a copy says about itself: shown in its top bar and About. */
export type CopyAbout = {
  title: string;
  made_at: string;
  people: number;
  hidden_living: boolean;
  archive: boolean; // whether the full archive is among its exports
  family: string;
  version: string;
  centres: string[]; // whom a viewer can put at the centre: the copy carries their seats
};

/** The day a copy was made, "1 January 2027": the day it was there, as in the file's name and
 *  as its facts are, wherever it's opened. */
export function madeOn(copy: CopyAbout, month: "short" | "long"): string {
  return new Date(`${copy.made_at.slice(0, 10)}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month,
    year: "numeric",
  });
}

const CopyContext = createContext<CopyAbout | null>(null);

/** Set only in a copy (src/viewer/main.tsx); the app itself has none. */
export const CopyProvider = CopyContext.Provider;

/** The copy this is, or null in the app itself. */
export function useCopy(): CopyAbout | null {
  return useContext(CopyContext);
}

/**
 * Whether a change can be made here: in the app, unless it's a relative's computer that only
 * receives the family; never in a copy.
 */
export function useCanEdit(): boolean {
  const copy = useContext(CopyContext);
  // A relative's computer keeps the family as its keeper sends it: nothing changes it.
  const keptByTheKeeper = useKeptByTheKeeper(copy === null);
  return copy === null && !keptByTheKeeper;
}

/**
 * What people say about someone, here: whether you may write your own words, as
 * anyone in the family may, on a viewer's computer too; and whether anyone's may be taken out,
 * as on the keeper's computer, or one with no family folder. Neither in a copy, nor while the
 * keeper offers the family to another computer, nor before the family has arrived.
 */
export function useWordsHere(): { write: boolean; takeOut: boolean } {
  const copy = useContext(CopyContext);
  const status = useFamilyFolder(copy === null).data;
  if (copy !== null) return { write: false, takeOut: false };
  if (status?.setup === "member") {
    const role = status.role ?? "";
    const writes = ["contributor", "trusted", "viewer"].includes(role);
    return { write: writes && !stillToArrive(status), takeOut: false };
  }
  const offered = status?.setup === "keeper" && Boolean(status.offer_made);
  return { write: !offered, takeOut: !offered };
}

/**
 * Anything that adds, changes or deletes sits inside this, so a copy leaves it out, and
 * so does a computer that only receives the family. A copy refuses such a change anyway; this
 * keeps its buttons from showing.
 */
export function CanEdit({ children }: { children: ReactNode }) {
  return useCanEdit() ? children : null;
}

/** Only in the app itself, never in a copy: Settings, making copies, pins on the map. */
export function InAppOnly({ children }: { children: ReactNode }) {
  return useCopy() === null ? children : null;
}
