import { isDeepStrictEqual } from "node:util";
import { describe, expect, it } from "vitest";
import { type Golden, type GoldenName, golden } from "./golden";
import { KinshipTwin } from "./twin";

function twinOf(data: Golden): KinshipTwin {
  return new KinshipTwin(data.people, data.links, data.kinds, data.kinship);
}

const FAMILIES: GoldenName[] = ["seed", "tables", "notes", "generated"];

describe.each(FAMILIES)("the %s family", (name) => {
  it("gets the Python engine's answers word for word", () => {
    const data = golden(name);
    const twin = twinOf(data);
    const wrong = data.answers.filter(
      (expected) => !isDeepStrictEqual(twin.answer(expected.a, expected.b), expected),
    );
    const first = wrong[0];
    if (first) {
      const said = `${wrong.length} of ${data.answers.length} answers differ; the first, ${first.a} > ${first.b}`;
      expect(twin.answer(first.a, first.b), said).toEqual(first);
    }
    expect(data.answers.length).toBeGreaterThan(0);
  });
});

describe("in a copy's own family", () => {
  const { kinds, kinship } = golden("seed");
  const someone = (id: string, gender: "male" | "female", more = {}) =>
    ({
      id,
      full_name: id,
      nickname: null,
      gender,
      birth_order: null,
      born: null,
      ...more,
    }) as never;
  const parent = (source: string, target: string) =>
    ({ id: `${source}-${target}`, type: "parent", source, target, kind: "biological" }) as never;
  const people = [
    someone("hassan", "male"),
    someone("aminah", "female"),
    someone("ali", "male"),
    someone("siti", "female"),
  ];
  const [hassan, aminah] = [parent("hassan", "siti"), parent("aminah", "siti")];
  const said = (links: never[]) =>
    new KinshipTwin(people, links, kinds, kinship).answer("ali", "siti").relations[0]?.forward.term;

  it("says half-sister only where both have two parents recorded", () => {
    const zainab = someone("zainab", "female");
    people.push(zainab);
    expect(said([hassan, aminah, parent("hassan", "ali")])).toBe("sister");
    expect(said([hassan, aminah, parent("hassan", "ali"), parent("zainab", "ali")])).toMatch(
      /half-sister/,
    );
  });

  it("finds the nearest line where there are too many to list", () => {
    // A brother and a sister at the top of each of 14 generations: 16,384 lines up.
    const closed = Array.from({ length: 14 }, (_, n) => [
      someone(`man ${n}`, "male"),
      someone(`woman ${n}`, "female"),
    ]).flat();
    const up = Array.from({ length: 13 }, (_, n) =>
      ["man", "woman"].flatMap((child) => [
        parent(`man ${n + 1}`, `${child} ${n}`),
        parent(`woman ${n + 1}`, `${child} ${n}`),
      ]),
    ).flat();
    const links = [...up, parent("man 0", "ali"), parent("woman 0", "siti")];
    const twin = new KinshipTwin([...people, ...closed], links, kinds, kinship);
    const { relations } = twin.answer("ali", "siti");
    expect(relations.map(({ path }) => path)).toEqual([
      ["ali", "man 0", "man 1", "woman 0", "siti"],
    ]);
    expect(relations[0]?.shared_ancestors).toEqual(["man 1", "woman 1"]);
  });

  it("asks for someone else when the same person is chosen twice", () => {
    const { message, relations } = new KinshipTwin(people, [], kinds, kinship).answer("ali", "ali");
    expect(message).toBe("That's ali again: pick someone else.");
    expect(relations).toEqual([]);
  });
});

describe("in a family of 2,000", () => {
  it("answers as fast as the app (under 300 ms)", () => {
    const data = golden("generated");
    const started = performance.now();
    const twin = twinOf(data);
    const built = performance.now() - started;
    const times = data.answers.map(({ a, b }) => {
      const start = performance.now();
      twin.answer(a, b);
      return performance.now() - start;
    });
    const each = times.reduce((sum, time) => sum + time, 0) / times.length;

    expect(built, "building the family").toBeLessThan(300);
    expect(each, "an answer, on average").toBeLessThan(100);
    expect(Math.max(...times), "the slowest answer").toBeLessThan(300);
  });
});
