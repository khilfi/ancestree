// @vitest-environment jsdom
/**
 * Someone looked for by name: Enter takes the first found, once what's typed has been answered,
 * and never someone found for fewer letters. The engine's answers are made up here, and the people.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PersonDetail } from "@/api/types";
import { MeDialog } from "@/features/me/MeDialog";
import { AddRelativeDialog } from "@/features/person/AddRelativeDialog";
import { PeopleSearch } from "@/features/search/PeopleSearch";
import { UnknownParentCard } from "@/features/tree/UnknownParentCard";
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

const person = (id: string, full_name: string) => ({
  id,
  full_name,
  nickname: null,
  gender: "male",
  placeholder: false,
  photo_version: null,
  parents: [],
  spouses: [],
  siblings: [],
  child_groups: [],
});
const aina = person("aina", "Aina binti Hassan");
const FAMILY = [
  aina,
  person("osman", "Osman bin Latif"),
  person("omar", "Omar bin Latif"),
  person("rosli", "Rosli bin Latif"),
  person("zaki", "Zaki bin Osman"),
];

let root: Root | undefined;
let asked: string[] = [];
let answering = Promise.resolve(); // when the engine answers who is found
let opened: ReturnType<typeof createMemoryRouter>;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  asked = [];
  answering = Promise.resolve();
});

function show(element: ReactNode) {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const request = input as Request;
    const { pathname, searchParams } = new URL(request.url);
    const words = searchParams.get("q")?.toLowerCase() ?? "";
    const body = request.method === "GET" ? "" : await request.clone().text();
    if (pathname !== "/api/persons") asked.push(`${request.method} ${pathname} ${body}`.trim());
    if (pathname === "/api/persons") {
      await answering;
      return Response.json(FAMILY.filter((each) => each.full_name.toLowerCase().includes(words)));
    }
    if (pathname === "/api/family/me") return Response.json({ person: null });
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
  Element.prototype.scrollIntoView ??= () => {};
  opened = createMemoryRouter([{ path: "*", element }]);
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  act(() =>
    root?.render(
      <QueryClientProvider client={client}>
        <RouterProvider router={opened} />
      </QueryClientProvider>,
    ),
  );
}

const box = () => {
  const found = [...document.querySelectorAll<HTMLInputElement>("input")].at(-1);
  if (!found) throw new Error("No box to type a name in");
  return found;
};

function type(words: string) {
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  act(() => {
    setValue?.call(box(), words);
    box().dispatchEvent(new Event("input", { bubbles: true }));
  });
}

const enter = (repeat = false) =>
  act(async () => {
    box().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, repeat }));
    await new Promise((done) => setTimeout(done, 20));
  });

async function wait(done: () => boolean): Promise<void> {
  for (let tries = 0; tries < 200 && !done(); tries++) {
    await act(async () => {
      await new Promise((next) => setTimeout(next, 10));
    });
  }
}

/** Only who's found for the words typed: the others gone from the list. */
const found = (name: string, gone: string) =>
  wait(() => {
    const text = document.body.textContent ?? "";
    return text.includes(name) && !text.includes(gone);
  });

const nothing = () => {};

function tab(words: string) {
  const each = [...document.querySelectorAll<HTMLElement>('[role="tab"]')].find(
    (one) => one.textContent === words,
  );
  act(() => {
    each?.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, button: 0 }));
  });
}

describe("Enter takes the first found", () => {
  it("in Which person are you?", async () => {
    show(<MeDialog open onOpenChange={nothing} />);
    type("osman");
    await found("Osman bin Latif", "Aina binti Hassan");
    await enter();
    await wait(() => asked.length > 0);
    expect(asked.filter((each) => each.startsWith("PUT"))).toEqual([
      'PUT /api/family/me {"person":"osman"}',
    ]);
  });

  it("in Already in the tree", async () => {
    show(
      <AddRelativeDialog
        person={aina as unknown as PersonDetail}
        relation="parent"
        onClose={nothing}
        onOpenPerson={nothing}
      />,
    );
    tab("Already in the tree");
    await until("Zaki bin Osman");
    type("zaki");
    await found("Zaki bin Osman", "Osman bin Latif");
    await enter();
    const dialog = document.querySelector('[role="dialog"]')?.textContent;
    expect(dialog).toContain("Zaki bin Osman");
    expect(dialog).toContain("Change"); // chosen, with someone else a click away
  });
});

describe("Enter before the answer comes", () => {
  it("in Which person are you?, takes no one found for fewer letters", async () => {
    show(<MeDialog open onOpenChange={nothing} />);
    await until("Aina binti Hassan"); // everyone, with nothing typed
    type("zaki");
    await enter();
    expect(asked).toEqual([]);
    await found("Zaki bin Osman", "Aina binti Hassan");
    await enter();
    await wait(() => asked.length > 0);
    expect(asked).toEqual(['PUT /api/family/me {"person":"zaki"}']);
  });

  it("nor someone the arrows reached, however long the engine takes", async () => {
    show(<MeDialog open onOpenChange={nothing} />);
    await until("Aina binti Hassan");
    let answer = () => {};
    answering = new Promise((done) => {
      answer = done;
    });
    type("zaki");
    await act(() => new Promise((done) => setTimeout(done, 200))); // asked, and not answered yet
    await enter();
    act(() => {
      box().dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    });
    expect(document.querySelector('[aria-selected="true"]')).not.toBeNull();
    await enter();
    expect(asked).toEqual([]);
    answer();
    await found("Zaki bin Osman", "Aina binti Hassan");
    await enter();
    await wait(() => asked.length > 0);
    expect(asked).toEqual(['PUT /api/family/me {"person":"zaki"}']);
  });

  it("in Search people, opens no one found for fewer letters", async () => {
    show(<PeopleSearch />);
    act(() => document.querySelector<HTMLElement>('[aria-label="Search people"]')?.click());
    await until("Aina binti Hassan");
    type("zaki");
    await enter();
    expect(document.querySelector('[role="dialog"]')).not.toBeNull(); // still looking
    await found("Zaki bin Osman", "Aina binti Hassan");
    await enter();
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(opened.state.location.search).toContain("person=zaki");
  });

  it("for an unknown parent, fills in no one found for fewer letters", async () => {
    show(
      <UnknownParentCard
        id="unknown"
        kids={[]}
        at={{ x: 0, y: 0 }}
        bounds={{ width: 800, height: 600 }}
        onClose={nothing}
      />,
    );
    const existing = [...document.querySelectorAll("button")].find(
      (each) => each.textContent === "Someone in the tree",
    );
    act(() => existing?.click());
    await until("Aina binti Hassan"); // everyone, with nothing typed
    type("zaki");
    await enter();
    expect(asked).toEqual([]);
    await found("Zaki bin Osman", "Aina binti Hassan");
    await enter();
    await wait(() => asked.length > 0);
    expect(asked).toEqual(['POST /api/persons/unknown/fill-in {"existing":"zaki"}']);
  });
});

describe("Enter held down", () => {
  it("in Which person are you?, opened by it, takes no one", async () => {
    show(<MeDialog open onOpenChange={nothing} />);
    await until("Aina binti Hassan");
    await enter(true);
    expect(asked).toEqual([]);
  });
});
