// @vitest-environment jsdom
/**
 * The filters under the toolbar, by keyboard: each goes as its ✕ is pressed, and the
 * focus with it unless it's given on.
 */
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import type { Graph } from "@/api/types";
import { FilterChips, FilterMenu } from "./FilterMenu";
import { NO_FILTER, type TreeFilter } from "./filters";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const graph = {
  people: [],
  parent_links: [],
  spouse_links: [],
  layout: { seats: {}, units: [] },
} as unknown as Graph;

function Filters() {
  const [filter, setFilter] = useState<TreeFilter>({
    ...NO_FILTER,
    genders: new Set(["female"]),
    missing: new Set(["year", "photo"]),
  });
  return (
    <>
      <FilterMenu graph={graph} filter={filter} onChange={setFilter} />
      <FilterChips graph={graph} filter={filter} onChange={setFilter} />
    </>
  );
}

let root: Root | undefined;
afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
});

function show() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root?.render(<Filters />));
}

const focused = () =>
  document.activeElement?.getAttribute("aria-label") ?? document.activeElement?.textContent;

/** Enter on what has the focus. */
function press(first?: string) {
  const button = first
    ? [...document.querySelectorAll("button")].find(
        (each) => (each.getAttribute("aria-label") ?? each.textContent) === first,
      )
    : (document.activeElement as HTMLElement);
  act(() => {
    button?.focus();
    button?.click();
  });
}

describe("the filters under the toolbar, by keyboard", () => {
  it("give the focus on as each goes: to the next, then to Filter", () => {
    show();
    press("Remove: Only women");
    expect(focused()).toMatch(/^Remove: /);
    press();
    expect(focused()).toMatch(/^Remove: /);
    press();
    expect(focused()).toBe("Filter");
  });

  it("give it to Filter as Clear all takes them all", () => {
    show();
    press("Clear all");
    expect(focused()).toBe("Filter");
  });
});
