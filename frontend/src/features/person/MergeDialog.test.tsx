// @vitest-environment jsdom
/**
 * Same person as…, merging, with the engine's answers made up here: two records of Ali made one,
 * from the warning on adding the second, whose panel was open. Names are made up.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { toast } from "sonner";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useBiography } from "@/api/queries";
import type { MergePreview, PersonDetail } from "@/api/types";
import { until } from "@/viewer/looking";
import { MergeDialog } from "./MergeDialog";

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

const KEPT = "ali-first";
const TWICE = "ali-again";
const ali = { id: KEPT, full_name: "Ali bin Hassan" } as PersonDetail;
const preview: MergePreview = {
  keep: KEPT,
  keep_name: "Ali bin Hassan",
  other: TWICE,
  other_name: "Ali bin Hassan",
  details: [],
  links: [],
  photo: "taken",
  story: "none",
};

/** Their story, as the panel's Life story tab reads it. */
function Told() {
  return <p>Their story: {useBiography(KEPT).data?.story || "none written"}</p>;
}

let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Same person as…", () => {
  it("opens the one kept when the one made one with them was open", async () => {
    const merged: unknown[] = [];
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const request = input as Request;
      const path = new URL(request.url).pathname;
      if (path === `/api/persons/${KEPT}/merge/${TWICE}`) return Response.json(preview);
      if (path === `/api/persons/${KEPT}/merge` && request.method === "POST") {
        merged.push(await request.clone().json());
        return Response.json({ person: ali, notices: [] });
      }
      return new Response("{}", { status: 404 });
    });
    const router = createMemoryRouter(
      [
        {
          path: "/tree",
          element: <MergeDialog person={ali} other={TWICE} open onOpenChange={() => {}} />,
        },
      ],
      { initialEntries: [`/tree?layout=fan&person=${TWICE}`] },
    );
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
    await until("Ali bin Hassan takes their photo.");

    const make = [...document.querySelectorAll("button")].find(
      (button) => button.textContent === "Make them one person",
    );
    act(() => make?.click());
    for (let tries = 0; tries < 100 && router.state.location.search.includes(TWICE); tries++) {
      await act(async () => {
        await new Promise((done) => setTimeout(done, 10));
      });
    }

    expect(merged).toEqual([{ other: TWICE }]);
    expect(router.state.location.search).toBe(`?layout=fan&person=${KEPT}`);
  });

  it("leaves whoever went on elsewhere where they are, once it's done", async () => {
    let done = () => {};
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const request = input as Request;
      const path = new URL(request.url).pathname;
      if (path === `/api/persons/${KEPT}/merge/${TWICE}`) return Response.json(preview);
      if (path === `/api/persons/${KEPT}/merge` && request.method === "POST") {
        await new Promise<void>((answer) => {
          done = answer; // a big family takes a while
        });
        return Response.json({ person: ali, notices: [] });
      }
      return new Response("{}", { status: 404 });
    });
    const closed = vi.fn<(open: boolean) => void>();
    const said = vi.spyOn(toast, "success").mockReturnValue(1);
    const router = createMemoryRouter(
      [
        {
          path: "/tree",
          element: <MergeDialog person={ali} other={TWICE} open onOpenChange={closed} />,
        },
        { path: "/timeline", element: <p>The timeline</p> },
      ],
      { initialEntries: [`/tree?person=${KEPT}`] },
    );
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
    await until("Ali bin Hassan takes their photo.");
    const make = [...document.querySelectorAll("button")].find(
      (button) => button.textContent === "Make them one person",
    );
    act(() => make?.click());
    await until("Making them one…");

    await act(() => router.navigate("/timeline?person=aina"));
    done();
    for (let tries = 0; tries < 1000 && said.mock.calls.length === 0; tries++) {
      await act(async () => {
        await new Promise((next) => setTimeout(next, 10));
      });
    }

    expect(said).toHaveBeenCalledOnce();

    expect(router.state.location.pathname).toBe("/timeline");
    expect(router.state.location.search).toBe("?person=aina");
    expect(closed).not.toHaveBeenCalled(); // nor what's been asked there since
  });

  // The one kept takes the other's story when they have none: with their Life story tab open,
  // it went on saying no story was written.
  it("shows the story the one kept has taken", async () => {
    let story = "";
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const request = input as Request;
      const path = new URL(request.url).pathname;
      if (path === `/api/persons/${KEPT}/biography`) return Response.json({ story });
      if (path === `/api/persons/${KEPT}/merge/${TWICE}`) return Response.json(preview);
      if (path === `/api/persons/${KEPT}/merge` && request.method === "POST") {
        story = "Ali kept chickens.";
        return Response.json({ person: ali, notices: [] });
      }
      return new Response("{}", { status: 404 });
    });
    const router = createMemoryRouter([
      {
        path: "/",
        element: (
          <>
            <Told />
            <MergeDialog person={ali} other={TWICE} open onOpenChange={() => {}} />
          </>
        ),
      },
    ]);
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
    await until("Their story: none written");
    await until("Ali bin Hassan takes their photo.");

    const make = [...document.querySelectorAll("button")].find(
      (button) => button.textContent === "Make them one person",
    );
    act(() => make?.click());
    await until("Their story: Ali kept chickens.");
  });
});
