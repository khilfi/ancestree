// @vitest-environment jsdom
/** The page that asks for a locked copy's password, as a screen reader goes about it. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import { LockScreen } from "./LockScreen";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
});

describe("a locked copy's password page", () => {
  it("has its main part marked, as the app's own pages have", () => {
    const host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root?.render(<LockScreen onOpen={async () => {}} />));
    expect(document.querySelector("main")?.textContent).toContain("This copy of a family tree");
  });
});
