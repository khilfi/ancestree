import type { Page } from "@playwright/test";
import { expect, settle, test } from "./fixtures";

/*
 * Discs, back by your word of 21 Nov 2026: under Married-in families in the Layout menu,
 * between Fans and Tucked in. Chosen, each married-in family is on whole rings of its own, apart
 * from the others and from the family it married into, no photo over another and no family's
 * rings across another's people, each ring said once; and it's kept on this computer, still
 * Discs when the page loads again. Show everyone, and F, frame all that's drawn (D101): every
 * ring and what it says, with every photo and name, inside the canvas and below its toolbar,
 * the topmost married-in family's disc and its couple's name too; as Fans and Tucked in as well.
 * The Centre menu's Show frames one family's the same way (D102): its disc and its name with its
 * people, where they sit well inside it.
 */

type Graph = {
  people: unknown[];
  layout: {
    units: { id: string; anchor: string | null }[];
    seats: Record<string, { unit: string }>;
  };
};

type Round = { x: number; y: number; r: number }; // on screen: its middle and its radius

type Drawn = {
  arcs: number; // rings drawn as arcs, over a fan alone
  rings: Round[];
  labels: string[]; // what the rings say
  photos: (Round & { id: string })[];
};

/** The rings as they're drawn, and the photo of everyone on the tree. */
async function drawn(page: Page): Promise<Drawn> {
  return page.evaluate(() => {
    const round = (element: Element) => {
      const box = element.getBoundingClientRect();
      return { x: box.x + box.width / 2, y: box.y + box.height / 2, r: box.width / 2 };
    };
    // The rings' own drawing, a point-sized layer under the people, which overflows it.
    const rings = document.querySelector('.react-flow svg[width="1"][height="1"]');
    return {
      arcs: rings ? rings.querySelectorAll("path").length : -1,
      rings: [...(rings?.querySelectorAll("circle") ?? [])].map(round),
      // Beside them, each ring's label (the tray of those not linked yet is a box, not one).
      labels: [
        ...(rings?.parentElement?.querySelectorAll(":scope > div.whitespace-nowrap") ?? []),
      ].map((label) => label.textContent?.trim() ?? ""),
      photos: [...document.querySelectorAll<HTMLElement>(".react-flow__node")].flatMap((node) => {
        const photo = node.querySelector(".person-photo");
        return photo ? [{ id: node.dataset.id ?? "", ...round(photo) }] : [];
      }),
    };
  });
}

/** Everyone on the tree in view, and drawn: React Flow draws only those in view. Once the tree
 *  has its first view: it's drawn first at life size, at its top left corner, and React Flow
 *  moves it to its first view a moment later, a few hundred milliseconds on a busy computer,
 *  which would undo a click before then. */
async function everyone(page: Page, graph: Graph): Promise<Drawn> {
  await expect
    .poll(async () => placeOf(await viewNow(page)), "the first view")
    .not.toEqual([0, 0, 1]);
  await settle(page);
  await page.getByRole("button", { name: "Show everyone" }).click();
  // The pointer off the tree: a photo pointed at grows.
  await page.mouse.move(1, 1);
  await expect(page.locator(".react-flow__node")).toHaveCount(graph.people.length);
  await settle(page);
  return drawn(page);
}

/** A family as the Centre menu names it, the couple at its middle, and everyone Show frames: its
 *  people, and the person it hangs off. */
type Family = { name: string; couple: [string, string]; people: string[] };

/** Hamid & Hawa's family, hanging off Rosli, their son, who married Kak Long. As discs, the two
 *  of them are at its middle, well inside its disc, its top and its name above them, and Rosli
 *  outside it, on the rings of the family he married into: Show framed the three of them alone,
 *  and cut the disc's top and its name off at the canvas's top (D102). */
const HAMID_AND_HAWA: Family = {
  name: "Hamid & Hawa",
  couple: ["Hamid bin Kassim", "Hawa binti Jaafar"],
  people: ["Hamid bin Kassim", "Hawa binti Jaafar", "Rosli bin Hamid"],
};

/**
 * Whatever is drawn but not in view (D101): each ring, whole or a fan's arc, and what it says;
 * each photo, and each name under it where names are drawn. In view is inside the canvas, below
 * the tree's toolbar, with the room React Flow leaves round what it fits: a share of the canvas's
 * width and height (`room`: 0.1 for Show everyone, 0.2 for Show), less a pixel for rounding. For
 * one family (D102), its own alone: its rings, round its couple at their middle, its name, and
 * its people.
 */
async function outOfView(
  page: Page,
  { room: share = 0.1, family }: { room?: number; family?: Family } = {},
): Promise<string[]> {
  const tools = await page.getByRole("group", { name: "The tree's tools" }).boundingBox();
  return page.evaluate(
    ({ toolsFoot, share, family }) => {
      const canvas = document.querySelector(".react-flow")?.getBoundingClientRect();
      if (!canvas) return ["no canvas"];
      const room = (size: number) => Math.floor((size - size / (1 + share)) / 2) - 1;
      const [across, down] = [room(canvas.width), room(canvas.height)];
      const top = Math.max(canvas.top, toolsFoot);
      const middleOf = (element: Element | null | undefined) => {
        const box = element?.getBoundingClientRect();
        return box ? { x: box.x + box.width / 2, y: box.y + box.height / 2 } : null;
      };
      const people = [...document.querySelectorAll(".react-flow__node")].filter(
        (node) => !family || family.people.includes(node.getAttribute("aria-label") ?? ""),
      );
      // A family's rings are round its couple, at the middle between their photos.
      let middle: { x: number; y: number } | null = null;
      if (family) {
        const [one, other] = family.couple.map((name) =>
          middleOf(
            people
              .find((node) => node.getAttribute("aria-label") === name)
              ?.querySelector(".person-photo"),
          ),
        );
        if (!one || !other) return [`${family.name}: its couple not drawn`];
        middle = { x: (one.x + other.x) / 2, y: (one.y + other.y) / 2 };
      }
      const around = (ring: Element) => {
        const at = middleOf(ring);
        return !middle || (!!at && Math.hypot(at.x - middle.x, at.y - middle.y) < 1);
      };
      const rings = document.querySelector('.react-flow svg[width="1"][height="1"]');
      const own = [...(rings?.querySelectorAll("circle, path") ?? [])]
        .map((ring, index): [string, Element] => [`ring ${index + 1}`, ring])
        .filter(([, ring]) => around(ring));
      const labels = [
        ...(rings?.parentElement?.querySelectorAll(":scope > div.whitespace-nowrap") ?? []),
      ]
        .map((label): [string, Element] => [`"${label.textContent?.trim()}"`, label])
        .filter(([what]) => !family || what === `"${family.name}"`);
      if (family && (own.length === 0 || labels.length !== 1)) {
        return [`${family.name}: ${own.length} rings round its couple, ${labels.length} names`];
      }
      const parts: [string, Element][] = [
        ...own,
        ...labels,
        ...people.flatMap((node): [string, Element][] => {
          const who = node.getAttribute("aria-label") ?? "someone";
          const photo = node.querySelector(".person-photo");
          const name = node.querySelector(".person-label");
          return [
            ...(photo ? [[`${who}'s photo`, photo] as [string, Element]] : []),
            ...(name ? [[`${who}'s name`, name] as [string, Element]] : []),
          ];
        }),
      ];
      return parts
        .filter(([, element]) => {
          const box = element.getBoundingClientRect();
          // Not drawn at this distance, as names aren't when everyone's small: nowhere.
          if (box.width === 0 || box.height === 0) return false;
          return (
            box.left < canvas.left + across ||
            box.right > canvas.right - across ||
            box.top < top + down ||
            box.bottom > canvas.bottom - down
          );
        })
        .map(([what]) => what);
    },
    { toolsFoot: (tools?.y ?? 0) + (tools?.height ?? 0), share, family },
  );
}

/** The tree's view: where it's moved to, and how near. */
async function viewNow(page: Page): Promise<string | null> {
  return page.evaluate(
    () => document.querySelector(".react-flow__viewport")?.getAttribute("style") ?? null,
  );
}

/**
 * Each married-in family on whole rings of its own: no arcs; the rings in sets around their own
 * middles; each married-in family's people inside one set, which holds nobody else; every set
 * clear of every other; no photo over another. And each ring said once: a family's own
 * rings their generation, a married-in family's no number, its oldest named for its couple.
 */
function onDiscs(graph: Graph, seen: Drawn): void {
  expect(seen.arcs, "rings drawn as arcs").toBe(0);
  const discs: { x: number; y: number; outer: number; rings: number; unit?: string }[] = [];
  for (const ring of seen.rings) {
    const disc = discs.find((each) => Math.hypot(each.x - ring.x, each.y - ring.y) < 1);
    if (disc) {
      disc.outer = Math.max(disc.outer, ring.r);
      disc.rings += 1;
    } else discs.push({ x: ring.x, y: ring.y, outer: ring.r, rings: 1 });
  }
  const unitOf = (id: string) => graph.layout.seats[id]?.unit ?? id;
  // Inside a set of rings, or touching its outermost.
  const within = (photo: Round, disc: (typeof discs)[number]) =>
    Math.hypot(photo.x - disc.x, photo.y - disc.y) <= disc.outer + photo.r;

  const married = graph.layout.units.filter((unit) => unit.anchor).map((unit) => unit.id);
  expect(married.length, "married-in families in the example family").toBeGreaterThanOrEqual(3);
  for (const unit of married) {
    const people = seen.photos.filter((photo) => unitOf(photo.id) === unit);
    expect(people.length, `${unit}'s people on the tree`).toBeGreaterThan(0);
    const holding = discs.filter((disc) => people.every((photo) => within(photo, disc)));
    expect(holding.length, `${unit}: one set of rings holding its people`).toBe(1);
  }
  for (const disc of discs) {
    const inside = seen.photos.filter((photo) => within(photo, disc));
    const units = new Set(inside.map((photo) => unitOf(photo.id)));
    expect([...units], "the people inside one set of rings: one family's").toHaveLength(1);
    disc.unit = [...units][0];
  }
  for (const [index, a] of discs.entries()) {
    for (const b of discs.slice(index + 1)) {
      expect(Math.hypot(a.x - b.x, a.y - b.y), "two sets of rings apart").toBeGreaterThan(
        a.outer + b.outer,
      );
    }
  }
  for (const [index, a] of seen.photos.entries()) {
    for (const b of seen.photos.slice(index + 1)) {
      expect(Math.hypot(a.x - b.x, a.y - b.y), "two photos apart").toBeGreaterThanOrEqual(
        a.r + b.r - 0.5,
      );
    }
  }
  const generations = seen.labels.filter((label) => /^Generation \d+$/.test(label));
  const own = discs.filter((disc) => !married.includes(disc.unit ?? ""));
  expect(generations.length, "each of a family's own rings, its generation").toBe(
    own.reduce((sum, disc) => sum + disc.rings, 0),
  );
  expect(seen.labels.length - generations.length, "each married-in family named once").toBe(
    married.length,
  );
}

/** The view's place and zoom, from its style: "translate(Xpx, Ypx) scale(Z)". */
function placeOf(style: string | null): number[] {
  return [...(style ?? "").matchAll(/-?[\d.]+(?:e-?\d+)?/g)].map(([number]) => Number(number));
}

test("Discs: each married-in family on whole rings of its own, kept when the page loads again; Show everyone frames every ring, and Show a family's", async ({
  page,
  picture,
  request,
}) => {
  const graph = (await (await request.get("/api/graph")).json()) as Graph;
  await page.goto("/tree");
  await expect(page.getByRole("button", { name: "Ahmad bin Musa", exact: true })).toBeVisible();
  const tools = page.getByRole("group", { name: "The tree's tools" });
  const layout = tools.getByRole("button", { name: /^Layout: / });

  await test.step("Fans, Discs and Tucked in, in that order; Fans the first choice", async () => {
    // As fans, a married-in family's rings are arcs; everything drawn in view (D101).
    expect((await everyone(page, graph)).arcs, "arcs, as fans").toBeGreaterThan(0);
    expect.soft(await outOfView(page), "out of view, as fans").toEqual([]);
    await layout.click();
    const ways = page
      .getByRole("menu")
      .getByRole("group")
      .filter({ has: page.getByRole("menuitemradio", { name: /^Fans/ }) });
    await expect(ways.getByRole("menuitemradio")).toHaveText([/^Fans/, /^Discs/, /^Tucked in/]);
    await expect(ways.getByRole("menuitemradio", { name: /^Fans/ })).toBeChecked();
    await expect(ways.getByRole("menuitemradio", { name: /^Discs/ })).toContainText(
      "Each on whole rings of its own, apart from the others",
    );

    const saved = page.waitForResponse(
      (answer) => answer.url().endsWith("/api/settings") && answer.request().method() === "PUT",
    );
    await ways.getByRole("menuitemradio", { name: /^Discs/ }).click();
    expect((await saved).ok(), "Discs saved").toBe(true);
    await expect(page.getByRole("menu")).toBeHidden();
  });

  await test.step("each married-in family on whole rings of its own", async () => {
    await expect.poll(async () => (await drawn(page)).arcs, "no arcs, as discs").toBe(0);
    onDiscs(graph, await everyone(page, graph));
    // The topmost family's disc and its couple's name too, below the toolbar (D101).
    expect.soft(await outOfView(page), "out of view, as discs").toEqual([]);
    await picture("discs");
  });

  await test.step("F frames it as Show everyone does", async () => {
    const everything = placeOf(await viewNow(page));
    await tools.getByRole("button", { name: "Zoom in" }).click();
    await tools.getByRole("button", { name: "Zoom in" }).click();
    await settle(page);
    expect(placeOf(await viewNow(page))[2], "nearer").toBeGreaterThan(everything[2] ?? 0);
    await page.keyboard.press("f");
    await page.mouse.move(1, 1);
    await settle(page);
    const again = placeOf(await viewNow(page));
    everything.forEach((part, index) => {
      expect(again[index], "the same view").toBeCloseTo(part, index === 2 ? 3 : 0);
    });
    expect.soft(await outOfView(page), "out of view, after F").toEqual([]);
  });

  await test.step("Show, in the Centre menu, frames a family's disc and its name", async () => {
    // In the toolbar where it fits; in ⋯ where it doesn't, as at 800 pixels.
    const centre = tools.getByRole("button", { name: /^Centre/ });
    if (!(await centre.isVisible())) {
      await tools.getByRole("button", { name: "More tools" }).click();
    }
    await page.getByRole("button", { name: /^Centre/ }).click();
    const menu = page.getByRole("dialog", { name: "Families in the tree" });
    await menu
      .getByRole("listitem")
      .filter({ hasText: HAMID_AND_HAWA.name })
      .getByRole("button", { name: "Show" })
      .click();
    await expect(menu).toBeHidden();
    // ⋯ closed, where it held the menu, and the focus off it, which would show its hint.
    const more = page.getByRole("dialog", { name: "More tools" });
    if (await more.isVisible()) {
      await page.keyboard.press("Escape");
      await expect(more).toBeHidden();
      await tools.getByRole("button", { name: "More tools" }).blur();
      await expect(page.getByRole("tooltip")).toHaveCount(0);
    }
    // The pointer off the tree, where the menu was: a photo pointed at grows.
    await page.mouse.move(1, 1);
    await settle(page);
    // Its ring, its name and its people, with Show's own room round them (D102).
    expect
      .soft(await outOfView(page, { room: 0.2, family: HAMID_AND_HAWA }), "out of view, Show")
      .toEqual([]);
    await picture("discs-show-family");
  });

  await test.step("still Discs when the page loads again", async () => {
    await page.reload();
    await expect(page.getByRole("button", { name: "Ahmad bin Musa", exact: true })).toBeVisible();
    onDiscs(graph, await everyone(page, graph));
    expect.soft(await outOfView(page), "out of view, as discs, loaded again").toEqual([]);
    await layout.click();
    await expect(page.getByRole("menuitemradio", { name: /^Discs/ })).toBeChecked();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toBeHidden();
    const settings = (await (await request.get("/api/settings")).json()) as { married_in: string };
    expect(settings.married_in).toBe("discs");
  });

  await test.step("Tucked in, everything in view too", async () => {
    await layout.click();
    const saved = page.waitForResponse(
      (answer) => answer.url().endsWith("/api/settings") && answer.request().method() === "PUT",
    );
    await page.getByRole("menuitemradio", { name: /^Tucked in/ }).click();
    expect((await saved).ok(), "Tucked in saved").toBe(true);
    await expect(page.getByRole("menu")).toBeHidden();
    // The family's own rings alone, round one middle: no married-in family's.
    const middles = async () =>
      new Set((await drawn(page)).rings.map(({ x, y }) => `${Math.round(x)},${Math.round(y)}`))
        .size;
    await expect.poll(middles, "one set of rings, tucked in").toBe(1);
    await everyone(page, graph);
    expect.soft(await outOfView(page), "out of view, tucked in").toEqual([]);
  });
});
