// @vitest-environment jsdom
/** Ages with the window left open: AncesTree runs for weeks, its window only hidden, and an
 *  age read as it opened was still said long after a birthday. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { PersonDetail } from "@/api/types";
import { PersonDetails } from "@/features/person/PersonDetails";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// Born on New Year's Day 1991: 36 from midnight.
const awal = {
  id: "awal",
  full_name: "Awal bin Hassan",
  gender: "male",
  birth_date: { value: { year: 1991, month: 1, day: 1, qualifier: "exact" }, description: "" },
  death_date: null,
  is_living: true,
} as unknown as PersonDetail;

let root: Root;

beforeEach(() => {
  vi.useFakeTimers({ now: new Date(2026, 11, 31, 23, 58) });
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root.render(<PersonDetails person={awal} />));
  expect(document.body.textContent).toContain("35 years old");
});

afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  vi.useRealTimers();
});

it("says the new age from midnight on, the window left open", () => {
  act(() => void vi.advanceTimersByTime(3 * 60_000));
  expect(document.body.textContent).toContain("36 years old");
});

it("says it as the window comes back, the computer asleep since", () => {
  vi.setSystemTime(new Date(2027, 0, 9, 8, 0)); // no timer ran meanwhile
  act(() => void window.dispatchEvent(new Event("focus")));
  expect(document.body.textContent).toContain("36 years old");
});

it("leaves nothing running once no age is shown", () => {
  act(() => root.unmount());
  expect(vi.getTimerCount()).toBe(0);
  root = createRoot(document.createElement("div"));
});
