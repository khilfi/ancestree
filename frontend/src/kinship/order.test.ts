import { describe, expect, it } from "vitest";
import type { PartialDate } from "@/api/types";
import { compareBirths, compareSiblings, orderSiblings, type Sibling } from "./order";

const year = (y: number, qualifier: PartialDate["qualifier"] = "exact", to?: number) =>
  ({ year: y, qualifier, year_to: to ?? null }) as PartialDate;

const sib = (id: string, birth: PartialDate | null = null, birthOrder: number | null = null) =>
  ({ id, gender: "male", birth, birthOrder, tiebreak: id }) as Sibling;

const ids = (siblings: Sibling[]) => siblings.map((s) => s.id);

// As backend/tests/unit/test_birth_order.py checks the Python engine (#6 and #7).
describe("birth order in a copy's kinship engine", () => {
  it("is uncertain where about, before or between overlap", () => {
    expect(compareBirths(year(1960, "before"), year(1955))).toBeNull();
    expect(compareBirths(year(1950, "between", 1960), year(1955))).toBeNull();
    expect(compareBirths(year(1950, "about"), year(1953))).toBeNull();
    expect(compareBirths(year(1950, "after"), year(1955))).toBeNull();
    expect(compareBirths(year(1950, "before"), year(1955))).toBeLessThan(0);
    expect(compareBirths(year(1950, "about"), year(1960))).toBeLessThan(0);
    expect(compareBirths(year(1960, "after"), year(1955))).toBeGreaterThan(0);
  });

  it("keeps a hand-set order when a child is added, placing it by its date", () => {
    const a = sib("a", year(1962), 2);
    const b = sib("b", year(1965), 1);
    expect(ids(orderSiblings([a, b, sib("undated")])[0])).toEqual(["b", "a", "undated"]);
    expect(ids(orderSiblings([a, b, sib("eldest", year(1955))])[0])).toEqual(["eldest", "b", "a"]);
    expect(compareSiblings(a, b, [a, b, sib("c", year(1968))])).toBeGreaterThan(0);

    const first = sib("first", year(1960), 1);
    const second = sib("second", year(1965), 2);
    const third = sib("third", year(1970), 3);
    const added = sib("new", year(1967));
    const [ordered, decided] = orderSiblings([third, added, first, second]);
    expect(ids(ordered)).toEqual(["first", "second", "new", "third"]);
    expect(decided).toBe(true);
    expect(compareSiblings(added, second, ordered)).toBeGreaterThan(0);
    expect(compareSiblings(added, third, ordered)).toBeLessThan(0);
  });

  it("says who's the elder only where the dates agree with the place given by hand", () => {
    // Placed by hand against their dates: the youngest first.
    const placed = [sib("1970", year(1970), 1), sib("1960", year(1960), 2)] as const;
    const added = sib("new", year(1965));
    const family = [...placed, added];
    expect(ids(orderSiblings(family)[0])).toEqual(["1970", "1960", "new"]);
    expect(compareSiblings(added, placed[0], family)).toBeNull();
    expect(compareSiblings(added, placed[1], family)).toBeGreaterThan(0);
  });

  it("knows no order of two given the same place by hand", () => {
    expect(orderSiblings([sib("a", year(1960), 1), sib("b", year(1965), 1)])[1]).toBe(false);
    expect(orderSiblings([sib("a", year(1960), 1), sib("b", year(1965), 2)])[1]).toBe(true);
  });

  it("puts those with no date last, whatever their names", () => {
    expect(ids(orderSiblings([sib("a"), sib("b", year(1960))])[0])).toEqual(["b", "a"]);
  });

  it("never puts the younger of two first, whatever order they come in", () => {
    // The year alone comes after June and before January by the tiebreak, whatever's known.
    const june = sib("a", { ...year(1950), month: 6 });
    const alone = sib("b", year(1950));
    const january = sib("c", { ...year(1950), month: 1 });
    for (const family of [
      [june, alone, january],
      [june, january, alone],
      [alone, june, january],
      [alone, january, june],
      [january, june, alone],
      [january, alone, june],
    ]) {
      const [ordered, decided] = orderSiblings(family);
      expect(ids(ordered)).toEqual(["b", "c", "a"]);
      expect(decided).toBe(false);
    }
    // Added at the same moment, as an import adds them: by their ids.
    const twins = ["2", "3", "1"].map((id) => ({ ...sib(id), tiebreak: "same" }));
    expect(ids(orderSiblings(twins)[0])).toEqual(["1", "2", "3"]);
  });
});
