import type { Guide } from "./layouts";
import { ARC_LABEL, polar, type Ring, type RingLayout, ringText } from "./rings";

/*
 * Everything drawn on the tree's canvas, as one box in the tree's own coordinates (D101): each
 * person's photo and name, each family's rings and what they say, the main rings' and every
 * married-in family's, whole circles or a fan's arcs, the tray of those not linked yet, and the
 * other layouts' rows and bands with their words. **Show everyone**, and F, fit the view to it,
 * not to the people alone as React Flow's own fitting does: the rings are drawn apart from them
 * (`RingsBackdrop.tsx`), and with Discs the topmost married-in family's ring and its couple's
 * name were left past the canvas's top. The first view frames it too, where it all fits. The
 * Centre menu's **Show** frames one family's part of it (`familyBounds`, D102): with Discs, a
 * married-in family whose people sat inside its disc had the disc's top and its name cut.
 */

/** A box: its top-left corner and its size, as React Flow's `fitBounds` takes it. */
export type Box = { x: number; y: number; width: number; height: number };

/** Someone on the canvas, as React Flow places them: the top-left corner, and the size. */
type Placed = {
  position: { x: number; y: number };
  width?: number;
  height?: number;
  type?: string;
};

export type Drawing = {
  nodes: readonly Placed[];
  rings: readonly Ring[];
  tray: RingLayout["tray"];
  guides: readonly Guide[];
};

/** How wide a ring's or a row's words are, in pixels at life size. */
export type Measure = (text: string) => number;

/** The words' 12-pixel letters (`text-xs`), at most this wide on the whole: a little more than
 *  most of the app's font, so a name is never wider than it's counted. */
const LETTER = 7;
/** A ring's or a row's words: their letters, 4 pixels each side (`px-1`), a line 16 high. */
const PADDED = 8;
const LINE = 16;
/** A name's soft background reaches 4 pixels past the person's own width (`-mx-1`). */
const NAME_PAST = 4;
/** The tray's "Not linked yet" stands 12 pixels above its top edge (`-top-3`). */
const TRAY_WORDS = 12;

/** Each letter counted as `LETTER` wide: no canvas needed to measure them, here or in tests. */
export const estimate: Measure = (text) => text.length * LETTER;

type Edges = { left: number; top: number; right: number; bottom: number };

/** The box round all that's drawn, or null when nothing is. */
export function drawingBounds(drawing: Drawing, measure: Measure = estimate): Box | null {
  const edges: Edges = { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity };
  const take = (left: number, top: number, right: number, bottom: number) => {
    edges.left = Math.min(edges.left, left);
    edges.top = Math.min(edges.top, top);
    edges.right = Math.max(edges.right, right);
    edges.bottom = Math.max(edges.bottom, bottom);
  };
  // A ring's or a row's words, `width` across: centred on x, or starting at it.
  const words = (text: string, x: number, top: number, centred = true) => {
    const width = measure(text) + PADDED;
    const left = centred ? x - width / 2 : x;
    take(left, top, left + width, top + LINE);
  };

  for (const { position, width = 0, height = 0, type } of drawing.nodes) {
    const past = type === "unknown" ? 0 : NAME_PAST; // an unknown parent has no name
    take(position.x - past, position.y, position.x + width + past, position.y + height);
  }
  for (const ring of drawing.rings) {
    const text = ringText(ring);
    if (!ring.span) {
      take(ring.x - ring.radius, ring.y - ring.radius, ring.x + ring.radius, ring.y + ring.radius);
      // Above the circle, as `RingsBackdrop` sets it: lifted 1.4 times its own height.
      if (text) words(text, ring.x, ring.y - ring.radius - 1.4 * LINE);
      continue;
    }
    const { from, to } = ring.span;
    // The arc's ends, and the top, right, bottom or left of its circle wherever it passes them.
    const angles = [from, to];
    for (let quarter = Math.ceil(from / (Math.PI / 2)); quarter * (Math.PI / 2) < to; quarter++) {
      angles.push(quarter * (Math.PI / 2));
    }
    for (const angle of angles) {
      const point = polar(ring.radius, angle);
      take(ring.x + point.x, ring.y + point.y, ring.x + point.x, ring.y + point.y);
    }
    // Just before the arc's start, in line with it, centred there.
    if (text) {
      const at = polar(ring.radius, from - ARC_LABEL / ring.radius);
      words(text, ring.x + at.x, ring.y + at.y - LINE / 2);
    }
  }
  const { tray } = drawing;
  if (tray) take(tray.x, tray.y - TRAY_WORDS, tray.x + tray.width, tray.y + tray.height);
  for (const guide of drawing.guides) {
    if (guide.kind === "row") {
      take(guide.x1, guide.y, guide.x2, guide.y);
      words(guide.label, guide.x1, guide.y - 22, false); // above the row, at its start
    } else if (guide.kind === "arc") {
      take(-guide.radius, -guide.radius, guide.radius, 0);
      words(guide.label, -guide.radius, 8); // under the half-circle's left end
    } else if (guide.kind === "line") {
      take(
        Math.min(guide.x1, guide.x2),
        Math.min(guide.y1, guide.y2),
        Math.max(guide.x1, guide.x2),
        Math.max(guide.y1, guide.y2),
      );
    } else {
      words(guide.label, guide.x, guide.y);
    }
  }
  if (!Number.isFinite(edges.left)) return null;
  return {
    x: edges.left,
    y: edges.top,
    width: edges.right - edges.left,
    height: edges.bottom - edges.top,
  };
}

/** One family, as the Centre menu's **Show** frames it (D102): its people (those of `people` on
 *  the canvas) with their names, and its own rings, whole or a fan's arcs, with what they say;
 *  nobody else, and no other family's rings. Tucked in, a married-in family has no rings of its
 *  own, its people being on its host's: they and their names alone. Null when none of it is
 *  drawn. */
export function familyBounds(
  nodes: readonly (Placed & { id: string })[],
  rings: readonly Ring[],
  family: { unit: string; people: ReadonlySet<string> },
  measure: Measure = estimate,
): Box | null {
  return drawingBounds(
    {
      nodes: nodes.filter((node) => family.people.has(node.id)),
      rings: rings.filter((ring) => ring.unit === family.unit),
      tray: null,
      guides: [],
    },
    measure,
  );
}
