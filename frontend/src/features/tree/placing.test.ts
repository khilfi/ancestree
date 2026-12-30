import { describe, expect, it } from "vitest";
import type { Graph, GraphLink, GraphPerson, LayoutUnit, Seat } from "@/api/types";
import { allFamilies, ringLayout, WAYS, type Way } from "./placing";
import { measure } from "./sideBySide/measures";

/*
 * The ways of placing married-in families the Layout menu offers, three again
 * since your word of 21 Nov 2026: Fans, Discs and Tucked in. On a family seated by hand: a
 * son's wife and a daughter's husband each bring their family, and the wife's sister's husband
 * brings his, so one married-in family hangs off another. Then each way at 2,000 people.
 */

function person(id: string): GraphPerson {
  return {
    id,
    full_name: id,
    nickname: null,
    gender: "unknown",
    birth_year: null,
    death_year: null,
    birth_order: null,
    placeholder: false,
    photo_version: null,
    has_story: false,
    birthplace: null,
    x: null,
    y: null,
  };
}

function seat(unit: string, generation: number, fields: Partial<Seat> = {}): Seat {
  return { unit, generation, parent: null, order: 0, partner_of: null, branch: null, ...fields };
}

const unit = (id: string, centre: string, anchor: string | null, size = 0): LayoutUnit => ({
  id,
  centre: [centre],
  anchor,
  anchor_seat: anchor ? seat(id, 2, { parent: centre, order: 0 }) : null,
  size,
});

const seats: Record<string, Seat> = {
  tok: seat("main:0", 1),
  nek: seat("main:0", 1, { partner_of: "tok" }),
  ali: seat("main:0", 2, { parent: "tok", order: 0 }),
  siti: seat("main:0", 2, { parent: "tok", order: 1 }),
  abu: seat("main:0", 2, { parent: "tok", order: 2 }),
  wife: seat("main:0", 2, { partner_of: "ali" }),
  husband: seat("main:0", 2, { partner_of: "siti" }),
  cucu: seat("main:0", 3, { parent: "ali", order: 0 }),
  inlaw: seat("cluster:wife", 1),
  inlawWife: seat("cluster:wife", 1, { partner_of: "inlaw" }),
  sister: seat("cluster:wife", 2, { parent: "inlaw", order: 1 }),
  brother: seat("cluster:wife", 2, { parent: "inlaw", order: 2 }),
  sistersHusband: seat("cluster:wife", 2, { partner_of: "sister" }),
  other: seat("cluster:husband", 1),
  otherWife: seat("cluster:husband", 1, { partner_of: "other" }),
  otherSon: seat("cluster:husband", 2, { parent: "other", order: 1 }),
  third: seat("cluster:sistersHusband", 1),
  thirdSon: seat("cluster:sistersHusband", 2, { parent: "third", order: 1 }),
};

let next = 0;
function link(type: "parent" | "spouse", source: string, target: string): GraphLink {
  next += 1;
  const id = `00000000-0000-4000-8000-${String(next).padStart(12, "0")}`;
  return {
    id,
    type,
    source,
    target,
    kind: type === "parent" ? "biological" : null,
    status: type === "spouse" ? "married" : null,
    in_layout: true,
  };
}
const children = (parents: string[], kids: string[]) =>
  parents.flatMap((parent) => kids.map((kid) => link("parent", parent, kid)));

const graph: Graph = {
  people: Object.keys(seats).map(person),
  links: [
    link("spouse", "tok", "nek"),
    ...children(["tok", "nek"], ["ali", "siti", "abu"]),
    link("spouse", "ali", "wife"),
    link("spouse", "siti", "husband"),
    ...children(["ali", "wife"], ["cucu"]),
    link("spouse", "inlaw", "inlawWife"),
    ...children(["inlaw", "inlawWife"], ["wife", "sister", "brother"]),
    link("spouse", "sister", "sistersHusband"),
    link("spouse", "other", "otherWife"),
    ...children(["other", "otherWife"], ["husband", "otherSon"]),
    ...children(["third"], ["sistersHusband", "thirdSon"]),
  ],
  layout: {
    units: [
      unit("main:0", "tok", null),
      unit("cluster:wife", "inlaw", "wife", 5),
      unit("cluster:husband", "other", "husband", 3),
      unit("cluster:sistersHusband", "third", "sistersHusband", 2),
    ],
    seats,
    unlinked: [],
    centre_chosen: false,
  },
};

const everyone = allFamilies(graph);
const distance = (a?: { x: number; y: number }, b?: { x: number; y: number }) =>
  a && b ? Math.hypot(a.x - b.x, a.y - b.y) : Number.NaN;

describe("the ways of placing married-in families", () => {
  it.each(WAYS.map(({ way }) => way))("%s: places everyone, apart, the same every time", (way) => {
    const layout = ringLayout(graph, everyone, way as Way);
    expect([...layout.points.keys()].sort()).toEqual(Object.keys(seats).sort());
    expect(layout.hidden.size).toBe(0);
    expect(measure(graph, layout).overlaps).toBe(0);
    expect(measure(graph, layout).ringsCrossing).toBe(0);
    const again = ringLayout(graph, everyone, way as Way);
    expect([...again.points]).toEqual([...layout.points]);
  });

  it("fans, unless this computer chose another way", () => {
    // Three to choose from, Discs back between the two since your word of 21 Nov 2026.
    expect(WAYS.map(({ way }) => way)).toEqual(["fans", "discs", "tucked"]);
    expect(WAYS[0]?.way).toBe("fans");
    expect([...ringLayout(graph, everyone).points]).toEqual([
      ...ringLayout(graph, everyone, "fans").points,
    ]);
  });

  it("discs: each family keeps its whole rings, apart from its host's", () => {
    const layout = ringLayout(graph, everyone, "discs");
    expect(layout.rings.every((ring) => ring.span === undefined)).toBe(true);
    const families = layout.rings.filter((ring) => ring.unit === "cluster:wife");
    const host = layout.rings.filter((ring) => ring.unit === "main:0");
    const outer = (rings: typeof host) => Math.max(...rings.map((ring) => ring.radius));
    expect(distance(families[0], host[0])).toBeGreaterThan(outer(families) + outer(host));
  });

  it.each(WAYS.map(({ way }) => way))("%s: a family keeps off those not linked yet", (way) => {
    // The oldest's wife stands to his left, and her family opens that way, where the tray is.
    const waiting = ["w1", "w2", "w3", "w4", "w5", "w6"];
    const hers: Record<string, Seat> = {
      tok: seat("main:0", 1),
      nek: seat("main:0", 1, { partner_of: "tok" }),
      ali: seat("main:0", 2, { parent: "tok" }),
      father: seat("cluster:nek", 1),
      mother: seat("cluster:nek", 1, { partner_of: "father" }),
      brother: seat("cluster:nek", 2, { parent: "father", order: 1 }),
    };
    const units = [unit("main:0", "tok", null), unit("cluster:nek", "father", "nek", 3)];
    const together: Graph = {
      people: [...Object.keys(hers), ...waiting].map(person),
      links: [],
      layout: { units, seats: hers, unlinked: waiting, centre_chosen: false },
    };
    const layout = ringLayout(together, allFamilies(together), way as Way);
    expect(measure(together, layout).overlaps).toBe(0);
    const { x, y, width, height } = layout.tray ?? { x: 0, y: 0, width: 0, height: 0 };
    for (const id of ["father", "mother", "brother"]) {
      const at = layout.points.get(id) ?? { x, y };
      const inTray = at.x > x && at.x < x + width && at.y > y && at.y < y + height;
      expect(inTray, id).toBe(false);
    }
  });

  it.each(WAYS.map(({ way }) => way))("%s: families in a row, with no rings, apart", (way) => {
    // Her two earlier husbands each had two other wives, and no one has children: four in a
    // row for each, herself among them, and no ring to say how far it reaches.
    const rows: Record<string, Seat> = {
      tok: seat("main:0", 1),
      her: seat("main:0", 1, { partner_of: "tok" }),
    };
    const units = [unit("main:0", "tok", null)];
    for (const husband of ["first", "second"]) {
      const family = `cluster:her:${husband}`;
      rows[husband] = seat(family, 1);
      for (const order of [1, 2])
        rows[`${husband}-${order}`] = seat(family, 1, { partner_of: husband, order });
      const beside = seat(family, 1, { partner_of: husband });
      units.push({ ...unit(family, husband, "her", 3), anchor_seat: beside });
    }
    const family: Graph = {
      people: Object.keys(rows).map(person),
      links: [],
      layout: { units, seats: rows, unlinked: [], centre_chosen: false },
    };
    const layout = ringLayout(family, allFamilies(family), way as Way);
    expect(layout.points.size).toBe(8);
    expect(measure(family, layout).overlaps).toBe(0);
  });

  it("fans: each family's rings are arcs, its oldest generation nearest its person", () => {
    const layout = ringLayout(graph, everyone, "fans");
    const arcs = layout.rings.filter((ring) => ring.unit !== "main:0");
    expect(arcs.length).toBeGreaterThan(0);
    expect(arcs.every((ring) => ring.span && ring.span.to - ring.span.from < Math.PI)).toBe(true);
    const at = (id: string) => layout.points.get(id);
    expect(distance(at("inlaw"), at("wife"))).toBeLessThan(distance(at("sister"), at("wife")));
    expect(distance(at("third"), at("sistersHusband"))).toBeLessThan(
      distance(at("thirdSon"), at("sistersHusband")),
    );
  });

  it("tucked in: married-in families' people on their host's own rings", () => {
    const layout = ringLayout(graph, everyone, "tucked");
    expect(new Set(layout.rings.map((ring) => ring.unit))).toEqual(new Set(["main:0"]));
    const middle = layout.middles.get("main:0");
    const radii = [0, ...layout.rings.map((ring) => ring.radius)];
    for (const id of ["inlaw", "sister", "other", "third", "thirdSon"]) {
      const reach = distance(layout.points.get(id), middle);
      expect(Math.min(...radii.map((radius) => Math.abs(reach - radius))), id).toBeLessThan(
        // a partner sits beside their person, a little off the ring's line
        70,
      );
    }
  });

  it("tucked in: her first husband beside her, and their child a ring further out", () => {
    // He's in her own family's rings, not a family of his own: his brother married her sister.
    const both: Record<string, Seat> = {
      tok: seat("main:0", 1),
      ali: seat("main:0", 2, { parent: "tok" }),
      wife: seat("main:0", 2, { partner_of: "ali" }),
      inlaw: seat("cluster:wife", 1),
      sister: seat("cluster:wife", 2, { parent: "inlaw", order: 1 }),
      hisBrother: seat("cluster:wife", 2, { partner_of: "sister" }),
      firstHusband: seat("cluster:wife", 2, { partner_of: "wife" }),
      theirs: seat("cluster:wife", 3, { parent: "wife" }),
    };
    const units = [unit("main:0", "tok", null), unit("cluster:wife", "inlaw", "wife", 5)];
    const family: Graph = {
      people: Object.keys(both).map(person),
      links: [],
      layout: { units, seats: both, unlinked: [], centre_chosen: false },
    };
    const layout = ringLayout(family, allFamilies(family), "tucked");
    const middle = layout.middles.get("main:0");
    const out = (id: string) => distance(layout.points.get(id), middle);
    expect(measure(family, layout).overlaps).toBe(0);
    expect(out("firstHusband")).toBeCloseTo(out("wife"));
    // Which ring each is on, from the middle.
    const radii = layout.rings.map((ring) => ring.radius);
    const ring = (id: string) => radii.findIndex((radius) => Math.abs(out(id) - radius) < 1);
    expect([ring("wife"), ring("theirs")]).toEqual([0, 1]);
    const from = (id: string) => distance(layout.points.get("theirs"), layout.points.get(id));
    expect(from("wife")).toBeLessThan(from("inlaw")); // out from her, not from her father
  });

  it.each(WAYS.map(({ way }) => way))("%s: a folded family is hidden, with its badge", (way) => {
    const layout = ringLayout(graph, new Set(["cluster:husband"]), way as Way);
    for (const id of ["inlaw", "sister", "third", "thirdSon"])
      expect(layout.hidden.has(id)).toBe(true);
    expect(layout.hidden.has("other")).toBe(false);
    expect(layout.folds.get("wife")).toEqual([{ unit: "cluster:wife", size: 5, open: false }]);
    expect(layout.folds.get("husband")).toEqual([{ unit: "cluster:husband", size: 3, open: true }]);
  });
});

/** A made-up family of `size`: each couple has four children, three of whom marry, and every
 *  seventh who marries brings their parents and two brothers or sisters along. */
function bigFamily(size: number): Graph {
  const big: Record<string, Seat> = {
    p0: seat("main:0", 1),
    p1: seat("main:0", 1, { partner_of: "p0" }),
  };
  const units: LayoutUnit[] = [unit("main:0", "p0", null)];
  const waiting: [string, number][] = [["p0", 1]];
  let count = 2;
  let marriages = 0;
  while (count < size && waiting.length) {
    const [parent, generation] = waiting.shift() ?? ["", 0];
    for (let order = 0; order < 4 && count < size; order++) {
      const child = `p${count++}`;
      big[child] = seat("main:0", generation + 1, { parent, order });
      if (order === 3 || count >= size) continue;
      const spouse = `p${count++}`;
      big[spouse] = seat("main:0", generation + 1, { partner_of: child });
      waiting.push([child, generation + 1]);
      if (++marriages % 7 || count + 4 > size) continue;
      const family = `cluster:${spouse}`;
      const father = `p${count}`;
      big[father] = seat(family, 1);
      big[`p${count + 1}`] = seat(family, 1, { partner_of: father });
      big[`p${count + 2}`] = seat(family, 2, { parent: father, order: 1 });
      big[`p${count + 3}`] = seat(family, 2, { parent: father, order: 2 });
      count += 4;
      units.push(unit(family, father, spouse, 4));
    }
  }
  return {
    people: Object.keys(big).map(person),
    links: [],
    layout: { units, seats: big, unlinked: [], centre_chosen: false },
  };
}

describe("a married-in family bigger than the family at the centre", () => {
  // The wife's father had three children, and they had many each: his daughter's husband brings
  // two families of his own, which open further out than the whole of hers.
  const seats: Record<string, Seat> = {
    tok: seat("main:0", 1),
    wife: seat("main:0", 1, { partner_of: "tok" }),
    father: seat("cluster:wife", 1),
    son: seat("cluster:wife", 2, { parent: "father", order: 1 }),
    daughter: seat("cluster:wife", 2, { parent: "father", order: 2 }),
    husband: seat("cluster:wife", 2, { partner_of: "daughter" }),
    youngest: seat("cluster:wife", 2, { parent: "father", order: 3 }),
  };
  for (const parent of ["son", "daughter", "youngest"]) {
    for (let n = 0; n < 250; n++)
      seats[`${parent}-${n}`] = seat("cluster:wife", 3, { parent, order: n });
  }
  for (const [family, count] of [
    ["cluster:husband", 4],
    ["cluster:husband:2", 3],
  ] as const) {
    seats[`${family}-1`] = seat(family, 1);
    for (let n = 2; n <= count; n++)
      seats[`${family}-${n}`] = seat(family, 2, { parent: `${family}-1`, order: n });
  }
  const units = [
    unit("main:0", "tok", null),
    unit("cluster:wife", "father", "wife", 755),
    unit("cluster:husband", "cluster:husband-1", "husband", 4),
    unit("cluster:husband:2", "cluster:husband:2-1", "husband", 3),
  ];
  const family: Graph = {
    people: Object.keys(seats).map(person),
    links: [],
    layout: { units, seats, unlinked: [], centre_chosen: false },
  };

  it.each(WAYS.map(({ way }) => way))("%s: nobody on top of anyone", (way) => {
    const layout = ringLayout(family, allFamilies(family), way as Way);
    expect(measure(family, layout).overlaps).toBe(0);
  });
});

describe("each way at 2,000 people", () => {
  const thousands = bigFamily(2000);
  const open = allFamilies(thousands);

  it.each(WAYS.map(({ way }) => way))(
    "%s: within 50 milliseconds, nobody overlapping",
    async (way) => {
      // The quickest of up to twenty tries, a moment apart, stopping at the first within the
      // limit. Other tests take turns with these, and on a busy PC, such as with several runs
      // of the checks at once, so do other runs: that only ever makes a try slower. A try takes
      // 6 to 17 ms alone, shorter than a turn, and a thread that has just waited gets a fresh
      // turn, so some try still runs through untouched. Starved of the CPU, where the quickest
      // of five back to back took up to 85 ms, each way had one within 50 ms in eight tries at
      // most. A real slowdown makes every try slow. (This thread's own clock, which leaves out
      // the others' turns, counts in steps of 15.6 ms on Windows: too coarse for this.)
      let quickest = Number.POSITIVE_INFINITY;
      for (let tries = 0; tries < 20 && quickest >= 50; tries++) {
        if (tries) await new Promise((done) => setTimeout(done, 10));
        const started = performance.now();
        ringLayout(thousands, open, way as Way);
        quickest = Math.min(quickest, performance.now() - started);
      }
      expect(quickest).toBeLessThan(50);
      expect(measure(thousands, ringLayout(thousands, open, way as Way)).overlaps).toBe(0);
    },
  );
});

describe("a married-in family of 1,500, beside thirty others", () => {
  // Tok's thirty children married, and each husband or wife brings a family. The last one's
  // father had thirty children, and they fifty each: it finds no room near, and thousands of
  // places are tried for it, each with everyone in it.
  const seats: Record<string, Seat> = { tok: seat("main:0", 1) };
  const units = [unit("main:0", "tok", null)];
  const brings = (anchor: string, children: number, grandchildren: number) => {
    const family = `cluster:${anchor}`;
    seats[`${anchor}-father`] = seat(family, 1);
    for (let child = 0; child < children; child++) {
      const id = `${anchor}-${child}`;
      seats[id] = seat(family, 2, { parent: `${anchor}-father`, order: child });
      for (let n = 0; n < grandchildren; n++)
        seats[`${id}-${n}`] = seat(family, 3, { parent: id, order: n });
    }
    units.push(unit(family, `${anchor}-father`, anchor, 1 + children * (1 + grandchildren)));
  };
  for (let child = 0; child < 30; child++) {
    seats[`c${child}`] = seat("main:0", 2, { parent: "tok", order: child });
    seats[`s${child}`] = seat("main:0", 2, { partner_of: `c${child}` });
    if (child < 29) brings(`s${child}`, 3, 3);
  }
  brings("s29", 30, 50);
  const family: Graph = {
    people: Object.keys(seats).map(person),
    links: [],
    layout: { units, seats, unlinked: [], centre_chosen: false },
  };

  it("fans: opens without the window standing still", () => {
    const started = performance.now();
    const layout = ringLayout(family, allFamilies(family), "fans");
    const took = performance.now() - started;
    expect(measure(family, layout).overlaps).toBe(0);
    expect(took).toBeLessThan(2000);
  });
});
