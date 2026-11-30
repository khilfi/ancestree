import type { Locator, Page } from "@playwright/test";
import { expect, notesGone, settle, slowly, test, underNotes } from "./fixtures";

/*
 * The notes beside someone's panel (D103): with someone's panel open beside the tree, the
 * timeline or the map, a note stands at the foot of the view beside it, clear of the panel and
 * inside the view, narrowed where the view is narrower than a note; so it does beside what takes
 * the panel's place, the person form and a relationship's answer; it follows the panel's handle
 * as it's dragged; and someone low in the panel, where the note stood before, is clicked while
 * it's up, with no waiting for it. With no panel open, and on a phone, it stands where it did.
 * Before, it stood in the window's corner, over the panel's lower part, and took the clicks meant
 * for whoever was there. The note is a child's, added to Rokiah from her relatives, made up for
 * the journey: "Added …", with its Open.
 *
 * And from the answers of 1 Dec 2026: on the tree, the chosen person and their + buttons are kept
 * clear of the notes, the tree gliding up for one that comes over them, and for nothing else; a
 * note's button drops below its words where they'd have too little room; and the notes stand clear
 * of the map's place list too, where there's the room.
 */

type Box = { x: number; y: number; width: number; height: number };
type Placed = { note: Box; handle: Box; view: Box };

const ROOM = 24; // sonner's own, from the window's edges
const NOTE = 356; // and its width for a note

/** Someone in the example family, by their full name: their id, from the engine. */
async function idOf(page: Page, fullName: string): Promise<string> {
  const found = await page.request.get("/api/persons", { params: { q: fullName, limit: 1 } });
  const [person] = (await found.json()) as { id: string }[];
  if (!person) throw new Error(`${fullName} isn't in the example family`);
  return person.id;
}

/** Rokiah's panel, open on a view. */
async function rokiah(page: Page, view: string): Promise<Locator> {
  await page.goto(`/${view}?person=${await idOf(page, "Rokiah binti Salleh")}`);
  const panel = page.getByRole("complementary", { name: "Person" });
  await expect(panel.getByRole("heading", { name: "Rokiah binti Salleh", level: 2 })).toBeVisible();
  return panel;
}

/** A child added to the person whose panel is open, from their relatives: its note. */
async function addChild(page: Page, panel: Locator, name: string): Promise<Locator> {
  await panel.getByRole("tab", { name: /^Relatives/ }).click();
  await panel.getByRole("button", { name: "Add child" }).click();
  const adding = page.getByRole("dialog", { name: /^Add a child of / });
  await adding.getByRole("textbox", { name: "Full name" }).fill(name);
  await adding.getByRole("button", { name: "Add", exact: true }).click();
  await expect(adding).toBeHidden();
  const note = page.locator("[data-sonner-toast]").filter({ hasText: `Added ${name}.` });
  await expect(note).toBeVisible();
  return note;
}

/** Where they stand: the note, the panel's handle, and the view beside it. */
async function placed(page: Page, note: Locator): Promise<Placed> {
  const [shown, handle, view] = await Promise.all([
    note.boundingBox(),
    page.locator("[data-separator]").boundingBox(),
    page.locator("[data-panel]").first().boundingBox(),
  ]);
  if (!shown || !handle || !view) throw new Error("No note, or no panel beside the view");
  return { note: shown, handle, view };
}

/** The note clear of the panel, left of its handle, and inside the view beside it, as wide as
 *  sonner has it or as that view leaves room for: soft, so each view says what it found. */
function beside({ note, handle, view }: Placed): void {
  expect
    .soft(note.x + note.width, "the note's right edge, left of the panel's handle")
    .toBeLessThan(handle.x);
  expect.soft(note.x, "the note's left edge, inside the view").toBeGreaterThanOrEqual(view.x);
  expect.soft(note.y, "the note's top, inside the view").toBeGreaterThanOrEqual(view.y);
  expect
    .soft(note.y + note.height, "the note's foot, inside the view")
    .toBeLessThanOrEqual(view.y + view.height);
  const room = Math.min(NOTE, handle.x - view.x - 2 * ROOM);
  expect.soft(Math.abs(note.width - room), "the note's width, off its room").toBeLessThan(2);
}

/** The note in the window's corner, as sonner has it. */
async function inTheCorner(page: Page, note: Locator): Promise<void> {
  const { width, height } = page.viewportSize() ?? { width: 0, height: 0 };
  await expect
    .poll(async () => {
      const box = await note.boundingBox();
      return box && [box.x + box.width, box.y + box.height, box.width].map(Math.round);
    }, "the note's right edge, its foot and its width")
    .toEqual([width - ROOM, height - ROOM, NOTE]);
}

/** Someone's line in the panel, scrolled to where the note stood before, in the window's corner:
 *  its middle, on screen. */
async function whereTheNoteStood(page: Page, line: Locator, note: Box) {
  const { width, height } = page.viewportSize() ?? { width: 0, height: 0 };
  const foot = height - ROOM;
  await line.evaluate(
    (element, middle) => {
      for (let up = element.parentElement; up; up = up.parentElement) {
        const scrolls = ["auto", "scroll"].includes(getComputedStyle(up).overflowY);
        if (!scrolls || up.scrollHeight <= up.clientHeight) continue;
        const box = element.getBoundingClientRect();
        up.scrollTop += box.top + box.height / 2 - middle;
        return;
      }
    },
    foot - note.height / 2,
  );
  const box = await line.boundingBox();
  if (!box) throw new Error("Their line isn't drawn");
  const at = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  expect(at.y, "their line, no higher than the note was").toBeGreaterThan(foot - note.height);
  expect(at.y, "their line, no lower than the note was").toBeLessThan(foot);
  expect(at.x, "their line, as far in as the note was").toBeGreaterThan(width - ROOM - NOTE);
  expect(at.x, "their line, as far out as the note was").toBeLessThan(width - ROOM);
  return at;
}

test("the notes beside someone's panel on the tree, the timeline and the map; someone low in it clicked", async ({
  page,
}) => {
  for (const { view, child } of [
    { view: "tree", child: "Siti binti Yusof" },
    { view: "timeline", child: "Iman binti Yusof" },
    { view: "map", child: "Adam bin Yusof" },
  ]) {
    await test.step(`on the ${view}`, async () => {
      const panel = await rokiah(page, view);
      const note = await addChild(page, panel, child);
      const where = await placed(page, note);
      beside(where);

      // Her daughter, brought to where the note stood before: what's there is her line, not the
      // note, and the mouse reaches it, the note still up.
      const faridah = panel.getByRole("button", { name: /^Faridah binti Yusof / });
      const at = await whereTheNoteStood(page, faridah, where.note);
      expect
        .soft(
          await faridah.evaluate(
            (line, { x, y }) => line.contains(document.elementFromPoint(x, y)),
            at,
          ),
          "her own line, at its middle",
        )
        .toBe(true);
      await expect(note).toBeVisible();
      await page.mouse.click(at.x, at.y);
      await expect
        .soft(panel.getByRole("heading", { name: "Faridah binti Yusof", level: 2 }))
        .toBeVisible({ timeout: slowly(3_000) });
      await expect.soft(note, "the note, still up").toBeVisible({ timeout: 1 });
    });
  }
});

test("the notes beside what takes the panel's place: the form, and a relationship's answer", async ({
  page,
}) => {
  const note = await addChild(page, await rokiah(page, "tree"), "Siti binti Yusof");
  beside(await placed(page, note));
  const top = page.getByRole("banner");

  await test.step("the form", async () => {
    await page.goto("/tree?new=1");
    const form = page.getByRole("heading", { name: "Add a person" });
    await expect(form).toBeVisible();
    await top.getByRole("button", { name: /^Undo: Add Siti binti Yusof/ }).click();
    const undone = page.locator("[data-sonner-toast]").filter({ hasText: "Undone: Add Siti" });
    await expect(undone).toBeVisible();
    await expect(form).toBeVisible();
    beside(await placed(page, undone));
  });

  await test.step("a relationship's answer", async () => {
    const [from, to] = [
      await idOf(page, "Rokiah binti Salleh"),
      await idOf(page, "Hassan bin Ismail"),
    ];
    await page.goto(`/tree?person=${from}&relate=${to}`);
    await expect(page.getByRole("complementary", { name: "Relationship" })).toBeVisible();
    await top.getByRole("button", { name: /^Redo: Add Siti binti Yusof/ }).click();
    const redone = page.locator("[data-sonner-toast]").filter({ hasText: "Redone: Add Siti" });
    await expect(redone).toBeVisible();
    beside(await placed(page, redone));
  });
});

test("the note follows the panel's handle as it's dragged", async ({ page }) => {
  const note = await addChild(page, await rokiah(page, "tree"), "Siti binti Yusof");
  const before = await placed(page, note);
  beside(before);
  // The room between the note and the handle, kept as it moves, to a pixel or so of rounding.
  const room = (now: Placed) => now.handle.x - (now.note.x + now.note.width);
  const kept = async () => Math.abs(room(await placed(page, note)) - room(before)) <= 1.5;

  // The panel 100 pixels narrower, by its handle: the note follows while it moves, before it's
  // let go.
  const middle = { x: before.handle.x + before.handle.width / 2, y: before.handle.y + 100 };
  await page.mouse.move(middle.x, middle.y);
  await page.mouse.down();
  await page.mouse.move(middle.x + 100, middle.y, { steps: 10 });
  await expect
    .poll(async () => (await placed(page, note)).handle.x, "the handle, moving")
    .toBeGreaterThan(before.handle.x + 90);
  await expect.poll(kept, "the note, following the handle as it moves").toBe(true);
  beside(await placed(page, note));
  await page.mouse.up();
  await expect.poll(kept, "the note, where the handle was let go").toBe(true);
  beside(await placed(page, note));
});

test("the note in the window's corner once the panel closes, and beside it once it opens again", async ({
  page,
}) => {
  const panel = await rokiah(page, "tree");
  const note = await addChild(page, panel, "Siti binti Yusof");
  beside(await placed(page, note));
  await panel.getByRole("button", { name: "Close the panel" }).click();
  await expect(panel).toBeHidden();
  await inTheCorner(page, note);
  await page.goBack();
  await expect(panel).toBeVisible();
  await expect(note).toBeVisible();
  // The panel has its width a moment after it's drawn, and the note its place a moment after that:
  // on GitHub's Mac, it was looked at in between, 14 pixels in from the corner.
  await expect
    .poll(async () => {
      const now = await placed(page, note);
      return now.note.x + now.note.width < now.handle.x;
    }, "the note, beside the panel as it opens again")
    .toBe(true);
  beside(await placed(page, note));
});

test("the notes on a phone, as they were", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "1366x768", "it sets its own window sizes");
  // Under 768 pixels, where the panel fills the screen and isn't docked: in the corner.
  await page.setViewportSize({ width: 700, height: 600 });
  const note = await addChild(page, await rokiah(page, "tree"), "Siti binti Yusof");
  await expect(page.locator("[data-separator]")).toHaveCount(0);
  await inTheCorner(page, note);
  // Under 600, as sonner has it: across the screen, 16 pixels each side.
  await page.setViewportSize({ width: 390, height: 780 });
  await expect
    .poll(async () => {
      const box = await note.boundingBox();
      return box && [box.x, box.x + box.width].map(Math.round);
    })
    .toEqual([16, 374]);
});

/** The tree's view: where it's moved to, and how near. */
async function viewNow(page: Page): Promise<{ x: number; y: number; zoom: number }> {
  const style = await page.locator(".react-flow__viewport").getAttribute("style");
  const [x = 0, y = 0, zoom = 1] = [...(style ?? "").matchAll(/-?[\d.]+(?:e-?\d+)?/g)].map(Number);
  return { x, y, zoom };
}

/** A point of the canvas with nothing on it, nor for so far below it, where a hand takes hold of
 *  it: the one it can be pulled furthest from, as far as `by` goes. */
async function emptySpot(
  page: Page,
  by = { x: 0, y: 0 },
  below = 8,
): Promise<{ x: number; y: number }> {
  const spot = await page.evaluate(
    ({ by, below }) => {
      const canvas = document.querySelector(".react-flow")?.getBoundingClientRect();
      if (!canvas) return null;
      const within = (at: number, low: number, high: number) => Math.min(Math.max(at, low), high);
      let best: { x: number; y: number; short: number } | null = null;
      for (let y = canvas.top + 12; y < canvas.bottom - 12; y += 12) {
        for (let x = canvas.left + 12; x < canvas.right - 12; x += 12) {
          const empty = (near: number, down: number) =>
            document.elementFromPoint(x + near, y + down)?.classList.contains("react-flow__pane");
          let clear = empty(-8, -8) && empty(8, 8);
          for (let down = 0; clear && down <= below; down += 8) clear = empty(0, down);
          if (!clear) continue;
          const short =
            Math.abs(x + by.x - within(x + by.x, canvas.left + 4, canvas.right - 4)) +
            Math.abs(y + by.y - within(y + by.y, canvas.top + 4, canvas.bottom - 4));
          if (!best || short < best.short) best = { x, y, short };
        }
      }
      return best;
    },
    { by, below },
  );
  if (!spot) throw new Error("Nowhere on the canvas is empty");
  return spot;
}

/** The tree taken by hand so Rokiah's + buttons are where a note will stand: at the foot of the
 *  view beside the panel, 24 pixels in. */
async function buttonsWhereANoteStands(page: Page): Promise<void> {
  const buttons = page.getByRole("group", { name: "Add to Rokiah" });
  for (let pull = 0; pull < 8; pull += 1) {
    await settle(page);
    const [box, view] = await Promise.all([
      buttons.boundingBox(),
      page.locator(".react-flow").boundingBox(),
    ]);
    if (!box || !view) throw new Error("Her buttons aren't drawn");
    const by = {
      x: view.x + view.width - ROOM - 150 - (box.x + box.width / 2),
      y: view.y + view.height - ROOM - 28 - (box.y + box.height / 2),
    };
    if (Math.abs(by.x) < 4 && Math.abs(by.y) < 4) return;
    const from = await emptySpot(page, by);
    const within = (at: number, low: number, high: number) => Math.min(Math.max(at, low), high);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(
      within(from.x + by.x, view.x + 4, view.x + view.width - 4),
      within(from.y + by.y, view.y + 4, view.y + view.height - 4),
      { steps: 8 },
    );
    await page.mouse.up();
  }
  throw new Error("Her buttons never came to where a note stands");
}

/** Her occupation changed and saved, in her panel: a note ("Saved."), nobody on the tree moved. */
async function saveOccupation(panel: Locator, occupation: string): Promise<void> {
  await panel.getByRole("button", { name: "Edit" }).click();
  await panel.getByRole("textbox", { name: "Occupation" }).fill(occupation);
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(panel.getByRole("button", { name: "Edit" })).toBeVisible();
}

const notes = (page: Page) => page.locator("[data-sonner-toast]");

/** The view as it was, after time enough for the tree to have moved if it were going to. */
async function stayed(
  page: Page,
  before: { x: number; y: number; zoom: number },
  what: string,
): Promise<void> {
  await page.waitForTimeout(slowly(900));
  const now = await viewNow(page);
  expect.soft(now.x, `${what}: across`).toBeCloseTo(before.x, 0);
  expect.soft(now.y, `${what}: up or down`).toBeCloseTo(before.y, 0);
  expect.soft(now.zoom, `${what}: how near`).toBeCloseTo(before.zoom, 3);
}

test("the chosen person's + buttons kept clear of the notes: up for one that comes over them, and for nothing else", async ({
  page,
}) => {
  const panel = await rokiah(page, "tree");
  await buttonsWhereANoteStands(page);
  const before = await viewNow(page);
  await panel.getByRole("button", { name: "Edit" }).click();
  await panel.getByRole("textbox", { name: "Occupation" }).fill("Guru");
  await stayed(page, before, "before a note comes");
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(notes(page).first()).toBeVisible();

  // Straight up, the note still there, its buttons free.
  await expect
    .poll(() => underNotes(page), { message: "under the note", timeout: slowly(2_000) })
    .toEqual([]);
  await expect(notes(page).first()).toBeVisible();
  await settle(page);
  const after = await viewNow(page);
  expect(after.y, "up").toBeLessThan(before.y - 20);
  expect(after.x, "straight up").toBeCloseTo(before.x, 0);
  expect(after.zoom, "as near").toBeCloseTo(before.zoom, 3);

  // More of them, stacking up, spread out and going: nothing moves for any of it.
  await page.keyboard.press("Control+z");
  await expect(notes(page).filter({ hasText: "Undone:" })).toBeVisible();
  await page.keyboard.press("Control+y");
  await expect(notes(page).filter({ hasText: "Redone:" })).toBeVisible();
  expect(await underNotes(page), "under the stack").toEqual([]);
  await stayed(page, after, "as they stack up");
  if (await notes(page).count()) await notes(page).first().hover();
  await stayed(page, after, "as they're spread out, pointed at");
  await notesGone(page);
  await stayed(page, after, "as they go");
});

test("a note never moves the tree under a hand, nor once it lets go, nor with no buttons drawn", async ({
  page,
}) => {
  const panel = await rokiah(page, "tree");
  await saveOccupation(panel, "Guru");
  await notesGone(page);

  await test.step("panning", async () => {
    await buttonsWhereANoteStands(page);
    const from = await emptySpot(page);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(from.x + 6, from.y, { steps: 3 });
    const held = await viewNow(page);
    await page.keyboard.press("Control+z");
    await expect(notes(page).filter({ hasText: "Undone:" })).toBeVisible();
    const under = async () => (await underNotes(page)).length;
    await expect.poll(under, "her buttons, under it").toBeGreaterThan(0); // it slides in
    await stayed(page, held, "held");
    await page.keyboard.press("Control+y"); // another, over the first
    await expect(notes(page).filter({ hasText: "Redone:" })).toBeVisible();
    await page.mouse.up();
    await expect(notes(page), "the first of them gone").toHaveCount(1);
    await stayed(page, held, "let go");
    await notesGone(page);
  });

  await test.step("dragging someone", async () => {
    await buttonsWhereANoteStands(page);
    const other = page.locator(".react-flow__node:not(.selected)").first();
    const people = await page.locator(".react-flow__node").all();
    let box = await other.boundingBox();
    const view = await page.locator(".react-flow").boundingBox();
    for (const person of people) {
      const at = await person.boundingBox();
      if (!at || !view || (await person.getAttribute("aria-label")) === "Rokiah binti Salleh")
        continue;
      const middle = at.y + 24;
      if (
        at.x > view.x &&
        at.x + at.width < view.x + view.width &&
        middle > view.y + 20 &&
        middle < view.y + view.height - 150
      ) {
        box = at;
        break;
      }
    }
    if (!box) throw new Error("Nobody else is on the canvas");
    await page.mouse.move(box.x + box.width / 2, box.y + 24);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 12, box.y + 30, { steps: 4 });
    const held = await viewNow(page);
    await page.keyboard.press("Control+z");
    await expect(notes(page).filter({ hasText: "Undone:" })).toBeVisible();
    await stayed(page, held, "dragging them");
    await page.mouse.up();
    await stayed(page, held, "let go of them");
    await notesGone(page);
  });

  await test.step("picking someone to compare with, no buttons drawn", async () => {
    await buttonsWhereANoteStands(page);
    await panel.getByRole("button", { name: "More" }).click();
    await page.getByRole("menuitem", { name: "Find relationship" }).click();
    await expect(page.getByRole("group", { name: "Add to Rokiah" })).toBeHidden();
    await settle(page);
    const before = await viewNow(page);
    await page.keyboard.press("Control+z");
    await expect(notes(page).filter({ hasText: "Undone:" })).toBeVisible();
    await stayed(page, before, "with no buttons drawn");
  });
});

test("a hand takes the tree's own glide over, and no note takes it back", async ({ page }) => {
  const panel = await rokiah(page, "tree");
  await saveOccupation(panel, "Guru");
  await notesGone(page);
  await buttonsWhereANoteStands(page);
  const by = { x: 60, y: 0 };
  const from = await emptySpot(page, by, 110); // the tree goes up under it, meanwhile
  await page.mouse.move(from.x, from.y);
  const before = await viewNow(page);
  await page.keyboard.press("Control+z");
  await expect.poll(async () => (await viewNow(page)).y, { intervals: [5] }).not.toBe(before.y);
  // Going up, for the note: pulled aside, let go, and the note grown, all before it would land.
  await page.mouse.down();
  await page.mouse.move(from.x + by.x, from.y);
  await page.mouse.up();
  const across = async () => (await viewNow(page)).x;
  await expect.poll(across, "pulled aside").toBeCloseTo(before.x + by.x, 0);
  await page
    .locator("[data-sonner-toaster]")
    .evaluate((list) => list.style.setProperty("--front-toast-height", "140px"));
  await page.waitForTimeout(slowly(900));
  expect(await across(), "where it was pulled to").toBeCloseTo(before.x + by.x, 0);
});

test("where the canvas hasn't the room for both, the toolbar wins", async ({ page }) => {
  await page.setViewportSize({ width: page.viewportSize()?.width ?? 0, height: 380 });
  const panel = await rokiah(page, "tree");
  await buttonsWhereANoteStands(page);
  await panel.getByRole("button", { name: "Edit" }).click();
  await panel.getByRole("textbox", { name: "Occupation" }).fill("Guru");
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(notes(page).first()).toBeVisible();
  // As far up as the canvas's top, her photo below the toolbar, and no further.
  const top = async () => {
    const [photo, view] = await Promise.all([
      page.getByRole("button", { name: "Rokiah binti Salleh", exact: true }).boundingBox(),
      page.locator(".react-flow").boundingBox(),
    ]);
    return Math.round((photo?.y ?? 0) - (view?.y ?? 0));
  };
  await expect.poll(top, "her photo, below the canvas's top").toBe(8);
  await settle(page);
  expect(await top(), "there it stays").toBe(8);
});

test("a narrow note reads: its buttons below its words, all of it inside the view", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "800x600", "it sets its own window size");
  // The narrowest window a panel is docked in, the panel at its widest: a note 259 wide.
  await page.setViewportSize({ width: 768, height: 600 });
  await page.goto("/settings/kinship");
  await page.evaluate(() => localStorage.setItem("ancestree:person-panel-width", "700"));
  const panel = await rokiah(page, "tree");
  // Two lines, one with its button: someone of that name already, and whose father she isn't.
  await panel.getByRole("tab", { name: /^Relatives/ }).click();
  await panel.getByRole("button", { name: "Add child" }).click();
  const adding = page.getByRole("dialog", { name: /^Add a child of / });
  await adding.getByRole("textbox", { name: "Full name" }).fill("Karim bin Hassan");
  await adding.getByRole("button", { name: "Add", exact: true }).click();
  const note = notes(page).filter({ hasText: "Added Karim bin Hassan." });
  await expect(note).toBeVisible();
  await expect(note.getByRole("button", { name: "Same person as…" })).toBeVisible();
  const where = await placed(page, note);
  beside(where);
  expect(Math.round(where.note.width), "a note's narrowest").toBe(259);
  const lines = await note.locator("li").evaluateAll((all) =>
    all.map((line) => {
      const words = line.querySelector("span")?.getBoundingClientRect();
      const button = line.querySelector("button")?.getBoundingClientRect();
      return {
        wide: Math.round(words?.width ?? 0),
        below: button && words ? button.top >= words.bottom : null,
      };
    }),
  );
  expect(lines.length, "lines under what was done").toBeGreaterThanOrEqual(2);
  for (const line of lines) expect.soft(line.wide, "its words' room").toBeGreaterThanOrEqual(96);
  expect.soft(lines[0]?.below, "its button, below its words").toBe(true);
});

test("the notes clear of the map's place list, with someone's panel open or not, where there's the room", async ({
  page,
}) => {
  const wide = (page.viewportSize()?.width ?? 0) >= 1366;
  const panel = await rokiah(page, "map");
  await saveOccupation(panel, "Guru");
  const list = page.getByRole("heading", { name: "Where they live" });
  const toggle = page.getByRole("button", { name: "64 placed" });
  const left = async () => {
    const box = await page.locator("div.w-72").filter({ has: list }).boundingBox();
    return box?.x ?? Number.NaN;
  };
  const right = async (note: Locator) => {
    const box = await note.boundingBox();
    return box ? Math.round(box.x + box.width) : Number.NaN;
  };
  const undo = async () => {
    await page.keyboard.press("Control+z");
    const note = notes(page).filter({ hasText: "Undone:" }).first();
    await expect(note).toBeVisible();
    return note;
  };
  const redo = async () => {
    await page.keyboard.press("Control+y");
    const note = notes(page).filter({ hasText: "Redone:" }).first();
    await expect(note).toBeVisible();
    return note;
  };

  await test.step("with her panel open", async () => {
    await notesGone(page);
    // At 800 pixels the list gave way to the panel, and over the map would leave a note too
    // little: there it stands over the list, clear of the panel alone.
    if (!wide) await toggle.click();
    await expect(list).toBeVisible();
    const note = await undo();
    const where = await placed(page, note);
    if (wide) expect.soft(await right(note), "left of the list").toBeLessThan(await left());
    beside(where);
    if (wide) {
      // Closed and opened again, the same note up: to the panel, and back to the list.
      await toggle.click();
      await expect
        .poll(() => right(note), "beside the panel")
        .toBe(Math.round(where.handle.x) + 1 - ROOM);
      await toggle.click();
      await expect
        .poll(async () => (await right(note)) < (await left()), "left of the list")
        .toBe(true);
    }
    await notesGone(page);
  });

  await test.step("with no panel open", async () => {
    await panel.getByRole("button", { name: "Close the panel" }).click();
    await expect(panel).toBeHidden();
    if (!(await list.isVisible())) await toggle.click();
    await expect(list).toBeVisible();
    const note = await redo();
    await expect
      .poll(async () => Math.round(await left()) - (await right(note)), "from the list")
      .toBe(ROOM);
    await toggle.click();
    await expect(list).toBeHidden();
    await inTheCorner(page, note);
    await toggle.click();
    await expect
      .poll(async () => Math.round(await left()) - (await right(note)), "from the list again")
      .toBe(ROOM);
    await notesGone(page);
  });

  await test.step("the list over the map, with her panel open", async () => {
    // 599 pixels of map: too little for the list beside it, and 263 left of it for a note.
    await page.setViewportSize({ width: 1040, height: 700 });
    await rokiah(page, "map");
    if (!(await list.isVisible())) await toggle.click();
    await expect(list).toBeVisible();
    const note = await undo();
    await expect
      .poll(async () => Math.round(await left()) - (await right(note)), "from the list over it")
      .toBe(ROOM);
    expect(Math.round((await note.boundingBox())?.width ?? 0), "narrowed to its room").toBe(263);
  });
});
