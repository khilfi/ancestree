/*
 * Where the notes in the corner are on screen (D103), for what must keep clear of them: on the
 * tree, the chosen person and their + Parent, + Spouse and + Child (`useKeepInView`). Read as
 * sonner stacks them, the front one and those behind it peeking above, from what it reckons them
 * by, not from where they're drawn: a note sliding in is already where it will stand, and notes
 * spread out, as they are when pointed at, are still where they stack, so nothing moves for that.
 */

/** The notes' box on screen; and the top a whole stack of them would have, so that clearing it
 *  once clears the notes that stack up behind. */
export type NotesBox = {
  left: number;
  top: number;
  right: number;
  bottom: number;
  stackTop: number;
};

/** Sonner's own: how many notes it shows, and how far above the one before each peeks at most. */
const SHOWN = 3;
const PEEK = 14;

let box: NotesBox | null = null;
const listeners = new Set<() => void>();

/** The notes as they're stacked now, or undefined until sonner knows how high the front one is. */
function read(section: HTMLElement): NotesBox | null | undefined {
  const list = section.querySelector<HTMLElement>("[data-sonner-toaster]");
  const notes = list?.querySelectorAll('[data-sonner-toast]:not([data-removed="true"])');
  if (!list || !notes?.length) return null;
  const front = Number.parseFloat(list.style.getPropertyValue("--front-toast-height"));
  if (!front) return undefined;
  const { left, right, bottom } = list.getBoundingClientRect();
  const behind = (shown: number) => PEEK * (Math.min(shown, SHOWN) - 1);
  return {
    left,
    top: bottom - front - behind(notes.length),
    right,
    bottom,
    stackTop: bottom - front - behind(SHOWN),
  };
}

/** Whether what clears the notes as they were clears them now: one has gone, or got smaller. */
const within = (now: NotesBox | null, before: NotesBox | null) =>
  now === null ||
  (before !== null &&
    now.left >= before.left &&
    now.right <= before.right &&
    now.top >= before.top &&
    now.stackTop >= before.stackTop &&
    now.bottom <= before.bottom);

/** The notes' section, sonner's own, as it's drawn: their box read as they come, change and go,
 *  and as the window changes; told only where they take up room they didn't. Its `ref`. */
export function watchNotes(section: HTMLElement | null): (() => void) | undefined {
  if (!section) return undefined;
  const look = () => {
    const next = read(section);
    if (next === undefined) return;
    const told = !within(next, box);
    box = next;
    if (told) for (const listener of listeners) listener();
  };
  const observer = new MutationObserver(look);
  observer.observe(section, { subtree: true, childList: true, attributes: true });
  window.addEventListener("resize", look);
  look();
  return () => {
    observer.disconnect();
    window.removeEventListener("resize", look);
    box = null;
  };
}

/** Where the notes are on screen, or null with none. */
export function notesBox(): NotesBox | null {
  return box;
}

/** Told each time one comes, grows or moves, but not as one goes; undone by what it answers. */
export function onNotes(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
