import { getViewportForBounds, type Viewport } from "@xyflow/react";
import { describe, expect, it } from "vitest";
import type { Graph } from "@/api/types";
import graphFile from "@/features/timeline/example-graph.json";
import { type Box, drawingBounds, estimate, familyBounds } from "./bounds";
import { familyMembers } from "./families";
import {
  type Arrangement,
  familyTreeLayout,
  fanLayout,
  hourglassLayout,
  ringsArrangement,
} from "./layouts";
import { allFamilies, WAYS } from "./placing";
import { ARC_LABEL, polar, type Ring, ringText } from "./rings";
import { toFlow } from "./toFlow";

/*
 * Everything drawn on the tree, in one box (D101): what Show everyone, and F, fit the view to.
 * First each part alone, then the example family, as the engine answers it, every way and every
 * layout, fitted as React Flow fits a box, at the journeys' two sizes: nothing past the canvas.
 * Then one family's box, what the Centre menu's Show fits (D102), the same way.
 */

const person = (x: number, y: number, type = "person") => ({
  position: { x, y },
  width: 128,
  height: type === "unknown" ? 32 : 112,
  type,
});
const nothing = { nodes: [], rings: [], tray: null, guides: [] };
const ring = (fields: Partial<Ring>): Ring => ({
  unit: "main:0",
  generation: 2,
  x: 0,
  y: 0,
  radius: 300,
  cluster: false,
  ...fields,
});

describe("the box round everything drawn", () => {
  it("holds each person's photo, and their name, 4 pixels wider each side", () => {
    expect(drawingBounds({ ...nothing, nodes: [person(0, 0)] })).toEqual({
      x: -4,
      y: 0,
      width: 136,
      height: 112,
    });
    // An unknown parent has no name under it.
    expect(drawingBounds({ ...nothing, nodes: [person(0, 0, "unknown")] })).toEqual({
      x: 0,
      y: 0,
      width: 128,
      height: 32,
    });
  });

  it("holds a whole ring, and its name above it", () => {
    const disc = ring({ cluster: true, label: "Rashid & Kamariah" });
    // Lifted 1.4 times its line, 16 pixels, above the circle's top.
    expect(drawingBounds({ ...nothing, rings: [disc] })).toEqual({
      x: -300,
      y: -300 - 22.4,
      width: 600,
      height: 600 + 22.4,
    });
    // A name wider than its ring: all of it.
    const small = ring({ radius: 20, label: "Rashid & Kamariah" });
    const wide = estimate("Rashid & Kamariah") + 8;
    expect(drawingBounds({ ...nothing, rings: [small] })?.width).toBe(wide);
    // A ring that says nothing: the circle alone.
    expect(drawingBounds({ ...nothing, rings: [ring({ label: null })] })?.y).toBe(-300);
  });

  it("holds a fan's arc, round the top of its circle, and its name before its start", () => {
    const arc = ring({
      radius: 200,
      cluster: true,
      span: { from: -0.5, to: 0.5 },
      label: "Pak & Mak",
    });
    const box = drawingBounds({ ...nothing, rings: [arc] });
    const label = polar(200, -0.5 - ARC_LABEL / 200);
    const half = (estimate("Pak & Mak") + 8) / 2;
    expect(box?.y).toBeCloseTo(Math.min(-200, label.y - 8)); // the top of its circle
    expect(box?.x).toBeCloseTo(label.x - half); // its name, before its start
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeCloseTo(polar(200, 0.5).x); // its end
    expect((box?.y ?? 0) + (box?.height ?? 0)).toBeCloseTo(
      Math.max(polar(200, 0.5).y, label.y + 8),
    );
  });

  it("holds the tray, and its words above it", () => {
    const tray = { x: -600, y: -100, width: 592, height: 218 };
    expect(drawingBounds({ ...nothing, tray })).toEqual({
      x: -600,
      y: -112,
      width: 592,
      height: 230,
    });
  });

  it("holds a layout's rows and bands, and their words", () => {
    const row = { kind: "row" as const, y: 0, x1: -500, x2: 500, label: "Generation 1" };
    expect(drawingBounds({ ...nothing, guides: [row] })).toEqual({
      x: -500,
      y: -22,
      width: 1000,
      height: 22,
    });
    const band = { kind: "arc" as const, radius: 400, label: "Grandparents" };
    const half = (estimate("Grandparents") + 8) / 2;
    expect(drawingBounds({ ...nothing, guides: [band] })).toEqual({
      x: -400 - half,
      y: -400,
      width: 800 + half,
      height: 400 + 24,
    });
    const side = { kind: "text" as const, x: 400, y: 68, label: "Mother's side" };
    const line = { kind: "line" as const, x1: 0, y1: -68, x2: 0, y2: -468 };
    const both = drawingBounds({ ...nothing, guides: [side, line] });
    expect(both?.y).toBe(-468);
    expect((both?.x ?? 0) + (both?.width ?? 0)).toBe(400 + (estimate("Mother's side") + 8) / 2);
  });

  it("is nothing where nothing is drawn", () => {
    expect(drawingBounds(nothing)).toBeNull();
  });
});

// ---------------------------------------------------------------------------------------------
// The example family

const graph = graphFile as unknown as Graph;
const open = allFamilies(graph);
const byName = (name: string) => graph.people.find((each) => each.full_name === name)?.id ?? "";

/** The canvas at the journeys' two sizes, under the example family's note and the tree's
 *  toolbar; and as tall again without the note, as a family of one's own has it. */
const CANVASES = [
  { width: 1366, height: 629 },
  { width: 800, height: 437 },
  { width: 1366, height: 670 },
  { width: 800, height: 502 },
];

type Edges = { left: number; top: number; right: number; bottom: number };

/** A part of what's drawn: what it is, whose (a person's id, or a ring's family), and where. */
type Part = { what: string; of: string; edges: Edges };

/** What's drawn, each part's box on its own: whom, and where, in the tree's coordinates. Worked
 *  out here as the canvas draws it, not by the box under test. */
function parts(layout: Arrangement): Part[] {
  const { nodes } = toFlow(graph, layout, "off", { saved: layout.layout === "rings" });
  const found: Part[] = [];
  for (const node of nodes) {
    const { x, y } = node.position;
    // A name's soft background, 4 pixels past the person's width each side (`-mx-1`).
    const past = node.type === "unknown" ? 0 : 4;
    found.push({
      what: node.data.person.full_name,
      of: node.id,
      edges: {
        left: x - past,
        top: y,
        right: x + (node.width ?? 0) + past,
        bottom: y + (node.height ?? 0),
      },
    });
  }
  const words = (text: string, x: number, top: number) => {
    const half = (text.length * 7 + 8) / 2;
    return { left: x - half, top, right: x + half, bottom: top + 16 };
  };
  for (const each of layout.rings) {
    const name = `${each.unit}'s ring ${each.generation}`;
    const text = ringText(each);
    const of = each.unit;
    if (each.span) {
      // Along the arc, a point every few degrees.
      const { from, to } = each.span;
      for (let step = 0; step <= 64; step++) {
        const at = polar(each.radius, from + ((to - from) * step) / 64);
        const [x, y] = [each.x + at.x, each.y + at.y];
        found.push({ what: name, of, edges: { left: x, top: y, right: x, bottom: y } });
      }
      if (text) {
        const at = polar(each.radius, from - ARC_LABEL / each.radius);
        found.push({
          what: `"${text}"`,
          of,
          edges: words(text, each.x + at.x, each.y + at.y - 8),
        });
      }
      continue;
    }
    const r = each.radius;
    found.push({
      what: name,
      of,
      edges: { left: each.x - r, top: each.y - r, right: each.x + r, bottom: each.y + r },
    });
    if (text) {
      found.push({ what: `"${text}"`, of, edges: words(text, each.x, each.y - r - 22.4) });
    }
  }
  for (const guide of layout.guides) {
    const of = layout.layout; // the whole layout's
    if (guide.kind === "row") {
      found.push({
        what: `"${guide.label}"`,
        of,
        edges: { left: guide.x1, top: guide.y - 22, right: guide.x2, bottom: guide.y },
      });
    } else if (guide.kind === "arc") {
      found.push({
        what: `${guide.label}'s band`,
        of,
        edges: { left: -guide.radius, top: -guide.radius, right: guide.radius, bottom: 0 },
      });
      found.push({ what: `"${guide.label}"`, of, edges: words(guide.label, -guide.radius, 8) });
    } else if (guide.kind === "text") {
      found.push({ what: `"${guide.label}"`, of, edges: words(guide.label, guide.x, guide.y) });
    }
  }
  return found;
}

/** Fitted as Show everyone fits it: React Flow's view of the box, with its room around it. */
function shown(box: Box, canvas: { width: number; height: number }): Viewport {
  return getViewportForBounds(box, canvas.width, canvas.height, 0.03, 2, 0.1);
}

/** Whatever of it is past the canvas's edges once fitted. */
function cut(layout: Arrangement, canvas: { width: number; height: number }): string[] {
  const { nodes } = toFlow(graph, layout, "off", { saved: layout.layout === "rings" });
  const box = drawingBounds({
    nodes,
    rings: layout.rings,
    tray: layout.tray,
    guides: layout.guides,
  });
  if (!box) return ["nothing drawn"];
  const { x, y, zoom } = shown(box, canvas);
  return parts(layout)
    .filter(
      ({ edges }) =>
        edges.left * zoom + x < 0 ||
        edges.top * zoom + y < 0 ||
        edges.right * zoom + x > canvas.width ||
        edges.bottom * zoom + y > canvas.height,
    )
    .map(({ what }) => what);
}

describe("Show everyone, on the example family (D101)", () => {
  for (const { way } of WAYS) {
    it(`frames every photo, name, ring and its name, as ${way}`, () => {
      const layout = ringsArrangement(graph, open, null, way);
      for (const canvas of CANVASES) {
        expect(cut(layout, canvas), `at ${canvas.width} × ${canvas.height}`).toEqual([]);
      }
    });
  }

  it("frames the topmost married-in family's disc and its couple's name, with Discs", () => {
    const layout = ringsArrangement(graph, open, null, "discs");
    const top = layout.rings
      .filter((each) => each.cluster && ringText(each))
      .toSorted((a, b) => a.y - a.radius - (b.y - b.radius))[0];
    expect(top, "a married-in family's disc").toBeDefined();
    if (!top) return;
    for (const canvas of CANVASES) {
      expect(cut(layout, canvas)).not.toContain(`"${ringText(top)}"`);
    }
  });

  it("frames the other layouts' rows and bands, and their words", () => {
    const tok = graph.layout.units[0]?.centre[0] ?? "";
    for (const layout of [
      familyTreeLayout(graph, open, null),
      hourglassLayout(graph, tok, 3, null),
      fanLayout(graph, byName("Irfan bin Azman"), 4, null),
    ]) {
      for (const canvas of CANVASES) {
        expect(
          cut(layout, canvas),
          `${layout.layout} at ${canvas.width} × ${canvas.height}`,
        ).toEqual([]);
      }
    }
  });

  it("frames a smaller family tree's rows, which start further out than its people", () => {
    // The family's first three generations, as a filter keeps them: 13 people, three rows.
    const kept = new Set(
      Object.entries(graph.layout.seats)
        .filter(([, seat]) => seat.unit === "main:0" && seat.generation <= 3)
        .map(([id]) => id),
    );
    const layout = familyTreeLayout(graph, new Set(), kept);
    for (const canvas of CANVASES) {
      expect(cut(layout, canvas), `at ${canvas.width} × ${canvas.height}`).toEqual([]);
    }
  });
});

// ---------------------------------------------------------------------------------------------
// Show, in the Centre menu, for one family (D102)

/** Show's room round what it frames, as React Flow counts it: a share of the canvas. */
const SHOW_ROOM = 0.2;

/** Whatever of one family is past Show's view of it, or in the room it leaves round it: its
 *  people and their names, its own rings and what they say. Fitted as Show fits it, never nearer
 *  than life. */
function cutByShow(
  layout: Arrangement,
  unit: string,
  canvas: { width: number; height: number },
): string[] {
  const { nodes } = toFlow(graph, layout, "off", { saved: layout.layout === "rings" });
  const people = new Set(familyMembers(graph, unit));
  const box = familyBounds(nodes, layout.rings, { unit, people });
  if (!box) return ["nothing drawn"];
  const view = getViewportForBounds(box, canvas.width, canvas.height, 0.03, 1, SHOW_ROOM);
  const { x, y, zoom } = view;
  // The room each side, less a pixel for rounding, as the journeys allow.
  const room = (size: number) => Math.floor((size - size / (1 + SHOW_ROOM)) / 2) - 1;
  const [across, down] = [room(canvas.width), room(canvas.height)];
  const cut = parts(layout)
    .filter(({ of }) => of === unit || people.has(of))
    .filter(
      ({ edges }) =>
        edges.left * zoom + x < across ||
        edges.top * zoom + y < down ||
        edges.right * zoom + x > canvas.width - across ||
        edges.bottom * zoom + y > canvas.height - down,
    )
    .map(({ what }) => what);
  return [...new Set(cut)]; // an arc once, not each of its points
}

describe("one family's box, for Show (D102)", () => {
  const of = (people: string[], unit = "cluster:1") => ({ unit, people: new Set(people) });
  const nodes = [
    { id: "a", ...person(0, 0) },
    { id: "b", ...person(400, 0) },
  ];

  it("holds its people and their names, and nobody else", () => {
    expect(familyBounds(nodes, [], of(["a"]))).toEqual({ x: -4, y: 0, width: 136, height: 112 });
  });

  it("holds its own rings, whole or an arc, and what they say; no other family's", () => {
    // Its person inside its disc, the disc's top and its name above them.
    const disc = ring({ unit: "cluster:1", cluster: true, x: 64, y: 200, label: "Pak & Mak" });
    const other = ring({ unit: "main:0", radius: 2000 });
    const box = familyBounds(nodes, [disc, other], of(["a"]));
    expect(box?.x).toBe(64 - 300);
    expect(box?.y).toBeCloseTo(200 - 300 - 22.4); // its name, lifted above its top
    expect(box?.width).toBe(600);
    expect((box?.y ?? 0) + (box?.height ?? 0)).toBe(500); // the circle's foot
    const arc = ring({
      unit: "cluster:1",
      cluster: true,
      radius: 200,
      span: { from: -0.5, to: 0.5 },
      label: "Pak & Mak",
    });
    expect(familyBounds([], [arc, other], of([]))).toEqual(
      drawingBounds({ ...nothing, rings: [arc] }),
    );
  });

  it("is its people alone where it has no rings of its own, tucked in", () => {
    const main = ring({ unit: "main:0" });
    expect(familyBounds(nodes, [main], of(["a", "b"]))).toEqual({
      x: -4,
      y: 0,
      width: 536,
      height: 112,
    });
  });

  it("is nothing where none of it is drawn", () => {
    expect(familyBounds(nodes, [], of(["c"]))).toBeNull();
  });
});

describe("Show, for one family, on the example family (D102)", () => {
  const families = graph.layout.units.map((unit) => unit.id);

  for (const { way } of WAYS) {
    it(`frames each family's people, their names, its rings and what they say, as ${way}`, () => {
      const layout = ringsArrangement(graph, open, null, way);
      const cut = families.flatMap((unit) =>
        CANVASES.flatMap((canvas) =>
          cutByShow(layout, unit, canvas).map(
            (what) => `${unit} at ${canvas.width} × ${canvas.height}: ${what}`,
          ),
        ),
      );
      expect(cut).toEqual([]);
    });
  }

  it("frames each family's people and their names in the family tree", () => {
    const layout = familyTreeLayout(graph, open, null);
    for (const unit of families) {
      for (const canvas of CANVASES) {
        expect(cutByShow(layout, unit, canvas), `${unit} at ${canvas.width}`).toEqual([]);
      }
    }
  });
});
