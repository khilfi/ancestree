// @vitest-environment jsdom
/**
 * The small cards on the tree's canvas, one after another: each is about its own people. One
 * opened from another kept what was asked of the first, and an answer on its way closed whichever
 * was open by the time it came. React Flow is made up here: what it tells the canvas of a link
 * dragged, or a click. Made-up people.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactFlowProps } from "@xyflow/react";
import { act, type MouseEvent } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Graph, GraphPerson } from "@/api/types";
import { until } from "@/viewer/looking";
import { TreeCanvas } from "./TreeCanvas";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const flow = vi.hoisted(() => {
  const NodeRequest = globalThis.Request;
  globalThis.Request = class extends NodeRequest {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      const { signal: _, ...rest } = init ?? {};
      super(typeof input === "string" ? new URL(input, window.location.href) : input, rest);
    }
  };
  return { props: {} as Record<string, unknown> };
});
vi.mock("@xyflow/react", async (original) => ({
  ...(await original<typeof import("@xyflow/react")>()),
  ReactFlow: (props: Record<string, unknown>) => {
    flow.props = props;
    return null;
  },
  useOnViewportChange: () => {},
  useStore: () => undefined,
  useReactFlow: () => ({
    getNode: () => ({ position: { x: 0, y: 0 } }),
    getInternalNode: () => undefined,
    getViewport: () => ({ x: 0, y: 0, zoom: 1 }),
    setViewport: async () => true,
    fitView: async () => true,
    fitBounds: async () => true,
    setCenter: async () => true,
    zoomIn: async () => true,
    zoomOut: async () => true,
    flowToScreenPosition: (at: { x: number; y: number }) => at,
  }),
}));

const names = ["Siti Aminah", "Ali bin Hassan", "Nurul Huda", "Yusof bin Kassim"];
const ids = names.map((_, n) => `00000000-0000-4000-8000-00000000000${n + 1}`);
const [SITI, ALI, NURUL, YUSOF] = ids as [string, string, string, string];
const [FIRST, SECOND] = ["11", "12"].map((n) => `00000000-0000-4000-8000-0000000000${n}`) as [
  string,
  string,
];
const UNSAID = {
  nickname: null,
  gender: "unknown",
  birth_year: null,
  death_year: null,
  birth_order: null,
  photo_version: null,
  born: null,
  died: null,
  is_living: true,
  has_story: false,
};
const seat = (generation: number, parent: string | null) => ({
  unit: "main:0",
  generation,
  parent,
  order: 0,
  partner_of: null,
  branch: null,
});
const graph = {
  people: [
    ...names.map((full_name, n) => ({ ...UNSAID, id: ids[n], full_name, placeholder: false })),
    ...[FIRST, SECOND].map((id) => ({ ...UNSAID, id, full_name: "Unknown", placeholder: true })),
  ] as unknown as GraphPerson[],
  links: [],
  layout: {
    units: [{ id: "main:0", centre: [YUSOF], anchor: null, anchor_seat: null, size: 6 }],
    seats: {
      [YUSOF]: seat(1, null),
      ...Object.fromEntries([SITI, ALI, NURUL, FIRST, SECOND].map((id) => [id, seat(2, YUSOF)])),
    },
    unlinked: [],
    centre_chosen: false,
    loops: [],
  },
} as unknown as Graph;

let root: Root | undefined;
let answer: ((response: Response) => void) | null = null;

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    if ((input as Request).method === "GET") return Response.json([]);
    return new Promise<Response>((resolve) => {
      answer = resolve;
    });
  });
  const router = createMemoryRouter([
    { path: "/", element: <TreeCanvas graph={graph} selectedId={null} onSelect={() => {}} /> },
  ]);
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() =>
    root?.render(
      <QueryClientProvider client={new QueryClient()}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    ),
  );
});

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

const told = () => flow.props as unknown as ReactFlowProps;
const drag = (source: string, target: string) =>
  act(() => told().onConnect?.({ source, target, sourceHandle: null, targetHandle: null }));
const clickUnknown = (id: string) =>
  act(() =>
    told().onNodeClick?.({ clientX: 0, clientY: 0 } as MouseEvent, {
      id,
      type: "unknown",
      position: { x: 0, y: 0 },
      data: {},
    }),
  );
const press = (words: string) =>
  act(() =>
    [...document.querySelectorAll("button")]
      .find((button) => button.textContent === words)
      ?.click(),
  );
/** The link asked for, answered: once it's on its way. */
async function answered(body: unknown, status = 200) {
  await vi.waitFor(() => expect(answer).not.toBeNull());
  await act(async () => {
    answer?.(Response.json(body, { status }));
    answer = null;
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
}
const card = () => document.querySelector("[role=dialog]")?.getAttribute("aria-label");

describe("The cards on the canvas", () => {
  it("never asks of one pair what was asked of another", async () => {
    drag(SITI, ALI);
    press("Sibling");
    await answered(
      {
        detail: {
          code: "choose_shared_parents",
          message: "Which parents do they share?",
          candidates: [{ id: YUSOF, full_name: "Yusof bin Kassim", parent_of: ALI }],
        },
      },
      409,
    );
    await until("Which parents do");
    drag(SITI, NURUL);
    expect(card()).toBe("Link Siti Aminah and Nurul Huda");
  });

  it("closes only the card that asked, when its answer comes", async () => {
    drag(SITI, ALI);
    press("Parent");
    drag(SITI, NURUL);
    await answered({ link: null, notices: [], suggestions: [] });
    expect(card()).toBe("Link Siti Aminah and Nurul Huda");
  });

  it("gives each unknown parent a card of its own", () => {
    clickUnknown(FIRST);
    press("Someone new");
    expect(document.querySelector("input")).not.toBeNull();
    clickUnknown(SECOND);
    expect(document.querySelector("input")).toBeNull();
  });
});
