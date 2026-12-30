/**
 * Changes for review that have gone old: the review is compared with the tree once more just before
 * what's ticked comes in, and what changed in the tree since it was shown is looked at again first.
 */
import type { ImportChange } from "./types";

/** Those of the ticked changes that the tree has changed too since they were shown: what it held
 *  before isn't what was read, or it's a clash now. Bringing them in would put theirs over
 *  something you, or another computer, wrote since, unseen. */
export function changedSince(
  shown: ImportChange[],
  now: ImportChange[],
  chosen: Iterable<string>,
): ImportChange[] {
  const read = new Map(shown.map((change) => [change.id, change]));
  const ticked = new Set(chosen);
  return now.filter((change) => {
    const was = read.get(change.id);
    return (
      ticked.has(change.id) &&
      was !== undefined &&
      ((was.before ?? "") !== (change.before ?? "") || was.clash !== change.clash)
    );
  });
}

/** Nothing brought in yet: these changed in the tree since they were shown. */
export class LookAgainError extends Error {
  readonly ids: string[];
  constructor(changes: ImportChange[]) {
    const [first] = changes;
    const what = first?.column ? `${first.name}, ${first.column}` : (first?.name ?? "something");
    const more = changes.length > 1 ? `, and ${changes.length - 1} more` : "";
    super(
      `Changed in the tree since this was shown: ${what}${more}. ` +
        "Nothing has come in yet: look at it again, as it is now.",
    );
    this.name = "LookAgainError";
    this.ids = changes.map((change) => change.id);
  }

  /** Your ticks, but for what's to be looked at again. */
  without(ticks: Record<string, boolean>): Record<string, boolean> {
    return Object.fromEntries(Object.entries(ticks).filter(([id]) => !this.ids.includes(id)));
  }
}
