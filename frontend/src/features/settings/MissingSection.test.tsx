// @vitest-environment jsdom
/** What's missing → Birth order not known: saved for brothers and sisters whose only
 *  parent recorded is an unknown one, too. The family is a made-up one. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Graph, GraphLink, GraphPerson } from "@/api/types";
import { until } from "@/viewer/looking";
import { MissingSection } from "./MissingSection";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// openapi-fetch asks for "/api/..."; the tests' Request needs whole addresses.
vi.hoisted(() => {
  const NodeRequest = globalThis.Request;
  globalThis.Request = class extends NodeRequest {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      const { signal: _, ...rest } = init ?? {};
      super(typeof input === "string" ? new URL(input, window.location.href) : input, rest);
    }
  };
});

const [UNKNOWN, UMAR, HANA] = [1, 2, 3].map((n) => `00000000-0000-4000-8000-00000000000${n}`) as [
  string,
  string,
  string,
];

const person = (id: string, full_name: string, placeholder = false): GraphPerson => ({
  id,
  full_name,
  nickname: null,
  gender: "unknown",
  birth_year: null,
  death_year: null,
  birth_order: null,
  placeholder,
  photo_version: null,
  has_story: false,
  birthplace: null,
  x: null,
  y: null,
});

const parent = (n: number, source: string, target: string): GraphLink => ({
  id: `01a1f3e0-0000-7000-8000-00000000000${n}`,
  type: "parent",
  source,
  target,
  kind: "biological",
  status: null,
  in_layout: true,
});

const graph: Graph = {
  people: [person(UNKNOWN, "Unknown parent", true), person(UMAR, "Umar"), person(HANA, "Hana")],
  links: [parent(4, UNKNOWN, UMAR), parent(5, UNKNOWN, HANA)],
  layout: { units: [], seats: {}, unlinked: [], centre_chosen: false },
};

let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

describe("What's missing", () => {
  // The family's facts and the map answer after the family: what waits for them was closed the
  // first time it was looked at, and open the next.
  it("opens each list with something in it, whichever answer comes last", async () => {
    let answerFacts = () => {};
    const later = new Promise<void>((done) => {
      answerFacts = done;
    });
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const path = new URL((input as Request).url).pathname;
      if (path === "/api/graph") return Response.json(graph);
      if (path === "/api/family/facts") {
        await later;
        const children = [{ id: UMAR, name: "Umar" }];
        return Response.json({ to_fill_in: { no_birth_order: [{ parents: [], children }] } });
      }
      return new Response("{}", { status: 404 });
    });
    const router = createMemoryRouter([{ path: "/", element: <MissingSection /> }]);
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
    await until("Birth order not known");
    const open = (title: string) =>
      [...document.querySelectorAll("button[aria-expanded]")]
        .find((button) => button.textContent?.startsWith(title))
        ?.getAttribute("aria-expanded");
    expect(open("Gender not recorded")).toBe("true");
    expect(open("Not linked to anyone")).toBe("false"); // nobody

    answerFacts();
    await until("Birth order not known1");
    expect(open("Birth order not known")).toBe("true");
  });
});

describe("What's missing: Birth order not known", () => {
  it("saves the order of an unknown parent's children", async () => {
    const asked: { path: string; body: unknown }[] = [];
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const request = input as Request;
      const path = new URL(request.url).pathname;
      if (request.method === "PUT") asked.push({ path, body: await request.json() });
      if (path === "/api/graph") return Response.json(graph);
      if (path === "/api/family/facts") {
        const children = [
          { id: UMAR, name: "Umar" },
          { id: HANA, name: "Hana" },
        ];
        return Response.json({ to_fill_in: { no_birth_order: [{ parents: [], children }] } });
      }
      return new Response("{}", { status: 404 });
    });
    const router = createMemoryRouter([{ path: "/", element: <MissingSection /> }]);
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
    await until("Birth order not known1");
    const heading = [...document.querySelectorAll("button")].find((button) =>
      button.textContent?.startsWith("Birth order not known"),
    );
    if (heading?.getAttribute("aria-expanded") === "false") act(() => heading.click());
    await until("Children of unknown parents, eldest first:");
    const save = [...document.querySelectorAll("button")].find(
      (button) => button.textContent === "Save this order",
    );
    expect(save?.disabled).toBe(false);
    act(() => save?.click());
    await vi.waitFor(() =>
      expect(asked).toEqual([
        { path: `/api/persons/${UNKNOWN}/children/order`, body: { child_ids: [UMAR, HANA] } },
      ]),
    );
  });
});

// A row goes as it's filled in, and an arrow has nowhere to go at the list's end: each took the
// keyboard's place with it, and Tab began again at the top of the window.
describe("What's missing, by keyboard", () => {
  const button = (name: string, at = 0) =>
    [...document.querySelectorAll("button")].filter(
      (each) => (each.getAttribute("aria-label") ?? each.textContent) === name,
    )[at] as HTMLButtonElement;

  async function show() {
    let people = graph.people;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const request = input as Request;
      const path = new URL(request.url).pathname;
      if (request.method === "PATCH") {
        const id = path.split("/").at(-1);
        people = people.map((each) => (each.id === id ? { ...each, gender: "male" } : each));
        return Response.json({ person: { id }, notices: [] });
      }
      if (path === "/api/graph") return Response.json({ ...graph, people });
      if (path === "/api/family/facts") {
        const children = [
          { id: UMAR, name: "Umar" },
          { id: HANA, name: "Hana" },
        ];
        return Response.json({ to_fill_in: { no_birth_order: [{ parents: [], children }] } });
      }
      return new Response("{}", { status: 404 });
    });
    const router = createMemoryRouter([{ path: "/", element: <MissingSection /> }]);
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
    await until("Birth order not known1");
  }

  const fill = (name: string) =>
    act(() => {
      button(name).focus();
      button(name).click();
    });

  it("goes on from the row that takes the place of the one filled in", async () => {
    await show();
    fill("Man"); // Hana's, the first by name
    await until("Gender not recorded1");
    expect(document.activeElement?.tagName).toBe("LI");
    expect(document.activeElement?.textContent).toContain("Umar");

    // The last one too: to the list's own heading, with nobody left in it.
    fill("Man");
    await until("Everyone's gender is recorded.");
    expect(document.activeElement?.textContent).toMatch(/^Gender not recorded/);
  });

  it("stays on the arrow that moved someone to the end", async () => {
    await show();
    fill("Move Umar down");
    const down = button("Move Umar down");
    // Switched off, a browser takes the focus from it.
    expect(down.disabled).toBe(false);
    expect(down.getAttribute("aria-disabled")).toBe("true");
    expect(document.activeElement).toBe(down);
    const order = () => [...document.querySelectorAll("ol li")].map((each) => each.textContent);
    expect(order()).toEqual(["1Hana", "2Umar"]);
    act(() => down.click());
    expect(order()).toEqual(["1Hana", "2Umar"]);
  });
});

describe("What's missing, where nothing can be changed", () => {
  // Each quick fix was offered on a viewer's computer, and refused once it was used.
  it("says what's missing on a viewer's computer, with no quick fix", async () => {
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const path = new URL((input as Request).url).pathname;
      if (path === "/api/graph") return Response.json(graph);
      if (path === "/api/family-folder") {
        return Response.json({ setup: "member", role: "viewer", family: "Keluarga Contoh" });
      }
      if (path === "/api/family/facts") {
        const children = [
          { id: UMAR, name: "Umar" },
          { id: HANA, name: "Hana" },
        ];
        return Response.json({ to_fill_in: { no_birth_order: [{ parents: [], children }] } });
      }
      return new Response("{}", { status: 404 });
    });
    const router = createMemoryRouter([{ path: "/", element: <MissingSection /> }]);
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
    await until("if you know any of it, tell the family's keeper.");
    await until("Birth order not known1");
    // Every list opened: the names are there, to read and to open.
    for (const button of document.querySelectorAll<HTMLButtonElement>('[aria-expanded="false"]')) {
      act(() => button.click());
    }
    expect(document.body.textContent).toContain("Children of unknown parents: Umar, Hana");
    expect(document.body.textContent).toContain("Gender not recorded2");
    const offered = [...document.querySelectorAll("button")]
      .filter((button) => !button.hasAttribute("aria-expanded"))
      .map((button) => button.textContent);
    expect(offered).toEqual([]);
    expect(document.querySelectorAll("input, textarea")).toHaveLength(0);
  });
});
