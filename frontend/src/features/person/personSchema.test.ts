import { describe, expect, it } from "vitest";
import { personSchema } from "./personSchema";

describe("the person form's messages", () => {
  it.each(["", "  ", "\u200b", "\u200e \ufeff"])(
    "asks for a name that can be seen, not %j",
    (name) => {
      const { error } = personSchema.shape.full_name.safeParse(name);
      expect(error?.issues[0]?.message).toBe("A name is needed.");
    },
  );

  it("keeps a name as it's typed, a joiner of Jawi's in it", () => {
    const name = "محمد\u200cعلي";
    expect(personSchema.shape.full_name.parse(` ${name} `)).toBe(name);
  });

  it("calls the longer text the life story, as its page and tab do", () => {
    const { error } = personSchema.shape.notes.safeParse("a".repeat(5001));
    expect(error?.issues[0]?.message).toBe(
      "Keep notes under 5,000 characters; the life story is for longer text.",
    );
  });
});
