import type { Locator } from "@playwright/test";
import { expect, settle, test } from "./fixtures";

/*
 * A Windows contrast theme takes away every background, and with it what only a background said:
 * the lives' bars on the timeline, the charts' bars in Family facts, which view or tab is
 * chosen, and whether a switch is on. Each is still seen there.
 */

// The colours a theme gives are the system's own, and no Mac or Linux has such a theme.
test.skip(process.platform !== "win32", "only Windows has contrast themes");

test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ forcedColors: "active" });
});

/** How each is painted, as it's seen: "" where it's as the page is, or see-through. */
async function painted(what: Locator): Promise<string[]> {
  return what.evaluateAll((all) => {
    const page = getComputedStyle(document.body).backgroundColor;
    return all.map((each) => {
      const { backgroundColor: colour, backgroundImage: image } = getComputedStyle(each);
      if (image !== "none") return image;
      return colour === page || /, 0\)$/.test(colour) ? "" : colour;
    });
  });
}

/** Whether each one's words are seen: the theme puts a box of the page's own colour behind words,
 *  over whatever they're on, but for those that keep their own colours. */
async function read(what: Locator): Promise<boolean[]> {
  return what.evaluateAll((all) => {
    const page = getComputedStyle(document.body).backgroundColor;
    return all.map((each) => {
      const { color, backgroundColor, forcedColorAdjust } = getComputedStyle(each);
      return color !== (forcedColorAdjust === "none" ? backgroundColor : page);
    });
  });
}

test("the timeline's bars, its key and the view chosen show in a contrast theme", async ({
  page,
}) => {
  await page.goto("/timeline");
  await settle(page);
  const bars = page.getByRole("button", { name: /, .*\d{4}/ }).locator("> span.h-1\\.5");
  await expect(bars.first()).toBeVisible();
  expect(await painted(bars)).not.toContain("");
  const views = page.getByRole("banner").getByRole("link");
  const view = (name: RegExp) => painted(views.filter({ hasText: name }));
  expect(await view(/^Timeline$/)).not.toEqual(await view(/^Tree$/));
  expect(await read(views)).not.toContain(false);
});

test("the charts' bars, the tab chosen and a switch that's on show in a contrast theme", async ({
  page,
}) => {
  await page.goto("/tree");
  await settle(page);
  await page.getByRole("button", { name: "Family facts" }).click();
  const facts = page.getByRole("complementary", { name: "Family facts" });
  const bars = facts.locator("fieldset button > span.rounded-sm");
  await expect(bars.first()).toBeVisible();
  expect(await painted(bars)).not.toContain("");
  const tab = (name: string) => painted(facts.getByRole("tab", { name }));
  expect(await tab("Facts")).not.toEqual(await tab("What's missing"));
  expect(await read(facts.getByRole("tab"))).not.toContain(false);

  await page.goto("/map");
  await settle(page);
  const moves = page.getByRole("switch", { name: "Moves" });
  const off = await painted(moves);
  await moves.click();
  await expect(moves).toBeChecked();
  await expect.poll(() => painted(moves)).not.toEqual(off);
});
