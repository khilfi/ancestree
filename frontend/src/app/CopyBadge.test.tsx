// @vitest-environment jsdom
/** The day a view-only copy was made, the same wherever it's opened: the day in the
 *  file's own name, and the one its facts are as on. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, it } from "vitest";
import { CopyBadge } from "./CopyBadge";
import { type CopyAbout, madeOn } from "./copy";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const own = process.env.TZ; // Node's time zone, which this test changes
let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  if (own === undefined) delete process.env.TZ;
  else process.env.TZ = own;
});

// Made in Malaysia at breakfast on New Year's Day, "ancestree-…-2027-01-01.html": in London and
// New York it was still 31 December, and so the copy said there, over the facts of January.
it("is the day where it was made, in every time zone", () => {
  const copy = { made_at: "2027-01-01T07:30:00+08:00", title: "", people: 1 } as CopyAbout;
  for (const zone of ["Asia/Kuala_Lumpur", "Europe/London", "America/New_York"]) {
    process.env.TZ = zone;
    const host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root?.render(<CopyBadge copy={copy} />));
    expect(host.textContent, zone).toContain("view-only, 1 Jan 2027");
    expect(madeOn(copy, "long"), zone).toBe("1 January 2027");
    act(() => root?.unmount());
  }
});
