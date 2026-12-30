// @vitest-environment jsdom
/**
 * The tree and the timeline with no one in the family yet: how to begin, with Add person, on the
 * computer that keeps it; on a relative's, the code to read to the keeper while it waits to be let in, and
 * never the "Add person" it hasn't got. The family and the code are made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CanEdit, useWordsHere } from "@/app/copy";
import { TimelinePage } from "@/features/timeline/TimelinePage";
import { TreePage } from "@/features/tree/TreePage";
import { until } from "@/viewer/looking";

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

let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

function show(page: ReactNode, status: object, backups: object[] = []) {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const path = new URL((input as Request).url).pathname;
    if (path === "/api/family-folder") return Response.json(status);
    if (path === "/api/graph") return Response.json({ people: [], links: [] });
    if (path === "/api/backups") return Response.json({ backups });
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
  const router = createMemoryRouter([{ path: "/", element: page }]);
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
}

const said = () => document.body.textContent ?? "";

/** Where the page's own Add person goes, with one there. */
const addPerson = () =>
  [...document.querySelectorAll("a")]
    .find((each) => each.textContent === "Add person")
    ?.getAttribute("href");

describe.each([
  ["the tree", () => <TreePage />, "Start with the oldest ancestor you know."],
  ["the timeline", () => <TimelinePage />, "Add people on the tree"],
])("%s with no one in the family", (_, page, begin) => {
  it("says how to begin, where people can be added", async () => {
    show(page(), { setup: null });
    await until("No one here yet.");
    expect(said()).toContain(begin);
    expect(addPerson()).toBe("/tree?new=1"); // the form, as the bar's opens it
  });

  it("says a backup has the family, when the database was lost and made anew", async () => {
    const backups = [
      { name: "newest.zip", made_at: "2026-10-03T09:00:00+08:00", people: 0 },
      { name: "before.zip", made_at: "2026-10-02T09:00:00+08:00", people: 41 },
    ];
    show(page(), { setup: null }, backups);
    await until("The backup of 2 October 2026 has 41 people.");
    expect(said()).toContain("don't begin again: restore it in Settings → Backups.");
    expect(said()).not.toContain(begin);
    act(() => root?.unmount());
    show(page(), { setup: "keeper" }, backups);
    await until("the family comes back by itself from the family folder");
  });

  it("tells a keeper's new computer to wait for the family, not how to begin", async () => {
    show(page(), { setup: "keeper", coming_back: true });
    await until("The family is on its way back here, from its family folder.");
    expect(said()).not.toContain(begin); // the bar at the top says to change nothing
    expect(addPerson()).toBeUndefined();
  });

  it("has no Add person while the family is offered to another computer", async () => {
    show(page(), { setup: "keeper", offer_made: { name: "Danial's laptop" } });
    await until("No one here yet.");
    expect(addPerson()).toBeUndefined();
  });

  it("gives a relative waiting to be let in the code for the keeper", async () => {
    show(page(), { setup: "member", role: "waiting", code: "WXYZ-2345" });
    await until("Waiting to be let in");
    expect(said()).toContain("WXYZ-2345");
    expect(said()).not.toContain(begin);
    expect(addPerson()).toBeUndefined();
  });

  it("says a relative let in that the family arrives by itself", async () => {
    show(page(), { setup: "member", role: "viewer", code: null });
    await until("The family arrives here by itself, from its keeper.");
    expect(said()).not.toContain(begin);
    expect(addPerson()).toBeUndefined();
  });

  it("promises nothing to a computer removed from the family", async () => {
    show(page(), { setup: "member", role: "removed", code: null });
    await until("This computer was removed from the family");
    expect(said()).not.toContain("arrives here by itself");
    expect(said()).not.toContain(begin);
  });
});

/** Add person and Write your own words, as the app shows them where they can be used. */
function Offered() {
  const words = useWordsHere();
  return (
    <p>
      Offered: <CanEdit>Add person</CanEdit> {words.write && "Your words"}
    </p>
  );
}

// At each start on a viewer's computer, Add person showed until the engine had answered.
describe("before the family folder's state is known", () => {
  const waiting = () => {
    vi.stubGlobal("fetch", () => new Promise(() => {}));
    const host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() =>
      root?.render(
        <QueryClientProvider client={new QueryClient()}>
          <Offered />
        </QueryClientProvider>,
      ),
    );
  };

  it("offers no change where the page came saying nothing's changed here", () => {
    document.documentElement.dataset.kept = "yes";
    waiting();
    delete document.documentElement.dataset.kept;
    expect(said()).toContain("Offered:");
    expect(said()).not.toContain("Add person");
  });

  it("offers it at once anywhere else", () => {
    waiting();
    expect(said()).toContain("Add person");
  });
});

// The first arrival takes the place of what's here: someone added before it went from the tree.
describe.each(["contributor", "trusted", "viewer"])("a %s's computer let in", (role) => {
  it("offers no change until the family has first arrived", async () => {
    const page = (
      <>
        <TreePage />
        <Offered />
      </>
    );
    show(page, { setup: "member", role, received: null });
    await until("The family arrives here by itself, from its keeper.");
    // Each part of the page hears of it in turn, on a busy computer a moment apart.
    await act(() => vi.waitFor(() => expect(said()).not.toContain("Add person")));
    expect(said()).not.toContain("Your words");
    act(() => root?.unmount());
    show(page, { setup: "member", role, received: "2026-10-02T09:00:00+00:00" });
    await until("The family arrives here by itself, from its keeper.");
    expect(said()).toContain("Your words");
    expect(said().includes("Add person")).toBe(role !== "viewer");
  });
});
