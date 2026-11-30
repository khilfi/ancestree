import { useSyncExternalStore } from "react";

/*
 * The notes in the corner beside someone's panel (D103). While a person's panel is open beside the
 * tree, the timeline or the map, the notes stand at the foot of the view beside it, clear of it:
 * over the panel's lower part, they took the clicks meant for whoever was there, a note pointed
 * at staying open. The panel, docked by `usePanelWidth`, says where it is as it opens, as its
 * handle moves and as the window changes; `Notes` (app/Root.tsx) places them by it. So does the
 * map's place list, docked at the right of the map, with or without someone's panel open: but
 * where that would leave a note less than beside a panel at its widest, they stand over the list.
 * With neither open, and on a phone, where both fill the screen and aren't docked, they stay where
 * they were.
 */

/** Where the notes stand: their right edge, this far in from the window's right, and how wide a
 *  note is, in pixels. */
export type NotesPlace = { right: number; width: number };

/** Sonner's own room from the window's edges, and its width for a note. */
const ROOM = 24;
const NOTE = 356;
/** A note's narrowest beside a panel: the narrowest window it's docked in (768), the panel at its
 *  widest (60%). */
const NARROWEST = 259;

let panel: HTMLElement | null = null;
let list: HTMLElement | null = null;
let place: NotesPlace | null = null;
const listeners = new Set<() => void>();

/** The window's width, less any scroll bar, as the notes are placed in it. */
function across(): number {
  return document.documentElement.clientWidth || window.innerWidth;
}

/** Beside what's docked at the right: the notes 24 pixels clear of its left edge, a note no wider
 *  than the view beside it leaves room for, 24 pixels each side. */
function beside(docked: HTMLElement | null): NotesPlace | null {
  if (!docked?.isConnected) return null;
  const left = docked.getBoundingClientRect().left;
  const from = docked.parentElement?.getBoundingClientRect().left ?? 0;
  return {
    right: Math.round(across() - left + ROOM),
    width: Math.max(0, Math.min(NOTE, Math.floor(left - from - 2 * ROOM))),
  };
}

/** Clear of the place list where there's the room; else of the panel, over the list. */
function measure(): void {
  const clear = beside(list);
  const next = clear && clear.width >= NARROWEST ? clear : beside(panel);
  if (next?.right === place?.right && next?.width === place?.width) return;
  place = next;
  for (const listener of listeners) listener();
}

/** While anything is docked, the window's changes move it too. */
function held(): void {
  if (panel || list) window.addEventListener("resize", measure);
  else window.removeEventListener("resize", measure);
  measure();
}

/** The open panel's element, as it's drawn, or null as it closes: its `elementRef`. */
export function holdPanel(element: HTMLElement | null): void {
  panel = element;
  held();
}

/** The panel's width changed, as it opens and while its handle moves: its `onResize`. */
export function panelResized(): void {
  measure();
}

/** The map's place list, docked at the right of the map, beside it or over it: its `ref`. */
export function holdList(element: HTMLElement | null): void {
  list = element;
  held();
}

/** The map's area changed, and the list with it. */
export function listMoved(): void {
  measure();
}

/** Where the notes stand now, or null for where they always were. */
export function notesPlace(): NotesPlace | null {
  return place;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** For whoever places the notes: beside the open panel, or null with none. */
export function useNotesPlace(): NotesPlace | null {
  return useSyncExternalStore(subscribe, notesPlace, () => null);
}
