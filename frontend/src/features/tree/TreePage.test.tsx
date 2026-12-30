// @vitest-environment jsdom
/** The tree with someone's panel beside it: where the keyboard goes on as the panel closes. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { until } from "@/viewer/looking";
import { TreePage } from "./TreePage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.hoisted(() => {
  const NodeRequest = globalThis.Request;
  globalThis.Request = class extends NodeRequest {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      const { signal: _, ...rest } = init ?? {};
      super(typeof input === "string" ? new URL(input, window.location.href) : input, rest);
    }
  };
});

// The drawing itself needs a real browser's sizes: here, someone on it as React Flow draws them.
vi.mock("./TreeCanvas", () => ({
  TreeCanvas: () => (
    <button type="button" className="react-flow__node" data-id="aina">
      On the tree
    </button>
  ),
}));

const AINA = {
  id: "aina",
  full_name: "Aina binti Hassan",
  gender: "female",
  parents: [],
  spouses: [],
  siblings: [],
  child_groups: [],
};
let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

it.each(["×", "Esc"])("%s closes the panel, and goes back to them on the tree", async (by) => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const path = new URL((input as Request).url).pathname;
    if (path === "/api/graph") return Response.json({ people: [AINA], links: [] });
    if (path === "/api/persons/aina") return Response.json(AINA);
    return new Response("{}", { status: 404 });
  });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const router = createMemoryRouter([{ path: "/", element: <TreePage /> }], {
    initialEntries: ["/?person=aina"],
  });
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  act(() =>
    root?.render(
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    ),
  );
  await until("Aina binti Hassan");
  await until("On the tree"); // which has its own answer to wait for
  const close = document.querySelector<HTMLElement>('[aria-label="Close the panel"]');
  act(() => {
    close?.focus();
    if (by === "×") close?.click();
    else
      close?.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }),
      );
  });
  expect(router.state.location.search).toBe("");
  expect(document.activeElement?.getAttribute("data-id")).toBe("aina");
});
