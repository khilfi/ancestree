// @vitest-environment jsdom
/**
 * A link changed from someone's Relatives, said in a note even where its row went with the
 * change: removed, with Undo in the note, and a child's kind changed, which moves the child
 * among the children of another kind. The engine's answers are made up here, and the people.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { toast } from "sonner";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PersonDetail, Relative } from "@/api/types";
import { UndoRedo } from "@/features/history/UndoRedo";
import { until } from "@/viewer/looking";
import { PersonPanel } from "./PersonPanel";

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

const relative = (id: string, name: string, label: string) =>
  ({
    id,
    full_name: name,
    nickname: null,
    gender: "male",
    birth_year: null,
    death_year: null,
    photo_version: null,
    placeholder: false,
    label,
    link_id: `link-${id}`,
    kind: "biological",
  }) as unknown as Relative;

const hassan = relative("hassan", "Hassan bin Ismail", "Father");
const amir = relative("amir", "Amir bin Zaki", "Son");
const kind = (key: string, label: string) => ({
  key,
  label,
  active: true,
  parent_label: { neutral: "parent" },
  child_label: { neutral: "child" },
});

let root: Root | undefined;
let asked: string[] = [];
let fatherLinked = true;
let amirsKind = "biological";

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  asked = [];
  fatherLinked = true;
  amirsKind = "biological";
});

/** Aina, with her father while they're linked, and her son under how he's hers. */
const aina = () =>
  ({
    id: "aina",
    full_name: "Aina binti Hassan",
    nickname: null,
    gender: "female",
    birth_date: null,
    birth_place: null,
    death_date: null,
    residence: null,
    parents_apart: false,
    is_living: true,
    placeholder: false,
    photo_version: null,
    parents: fatherLinked ? [hassan] : [],
    spouses: [],
    siblings: [],
    child_groups: [
      {
        kind: amirsKind === "biological" ? null : amirsKind,
        other_parents: [],
        order_decided: true,
        children: [{ ...amir, kind: amirsKind }],
      },
    ],
    link_count: 2,
  }) as unknown as PersonDetail;

const removed = { id: "step-1", label: "Remove the link", at: "2026-12-29T10:00:00+08:00" };

function answers() {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const request = input as Request;
    const { pathname, search } = new URL(request.url);
    if (request.method !== "GET") asked.push(`${request.method} ${pathname}${search}`);
    if (pathname === "/api/persons/aina") return Response.json(aina());
    if (pathname === "/api/relationship-kinds") {
      return Response.json([kind("biological", "Biological"), kind("adoptive", "Adoptive")]);
    }
    if (pathname === "/api/relationships/link-hassan" && request.method === "DELETE") {
      if (!fatherLinked) {
        return Response.json({ detail: "That link isn't in the tree." }, { status: 404 });
      }
      fatherLinked = false;
      return new Response(null, { status: 204 });
    }
    if (pathname === "/api/relationships/link-amir" && request.method === "PATCH") {
      amirsKind = ((await request.json()) as { kind: string }).kind;
      return Response.json({ notices: [] });
    }
    if (pathname === "/api/history") {
      // A moment after her, as the rest of the family is read again: her row has gone by then.
      await new Promise((done) => setTimeout(done, 50));
      return Response.json({ undo: fatherLinked ? null : removed, redo: null });
    }
    if (pathname === "/api/history/undo") {
      fatherLinked = true;
      return Response.json({ done: removed, history: { undo: null, redo: removed } });
    }
    return new Response("{}", { status: 404 });
  });
}

/** Her panel, on Relatives, with Undo and Redo as the top bar has them. */
async function relatives() {
  answers();
  Element.prototype.scrollIntoView ??= () => {};
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const nothing = () => {};
  const element = (
    <>
      <UndoRedo />
      <PersonPanel
        personId="aina"
        onSelect={nothing}
        onClose={nothing}
        onDelete={nothing}
        onFindRelationship={nothing}
      />
    </>
  );
  const router = createMemoryRouter([{ path: "/", element }]);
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
  const tab = [...document.querySelectorAll<HTMLElement>('[role="tab"]')].find((each) =>
    each.textContent?.startsWith("Relatives"),
  );
  act(() => {
    tab?.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, button: 0 }));
  });
  await until("Hassan bin Ismail");
}

async function wait(done: () => boolean): Promise<void> {
  for (let tries = 0; tries < 200 && !done(); tries++) {
    await act(async () => {
      await new Promise((next) => setTimeout(next, 10));
    });
  }
}

/** The menu beside someone's row, and the item of it with these words. */
async function choose(whose: string, words: string) {
  const more = document.querySelector<HTMLElement>(`[aria-label="Link with ${whose}"]`);
  act(() => {
    more?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  });
  const item = () =>
    [...document.querySelectorAll<HTMLElement>('[role^="menuitem"]')].find(
      (each) => each.textContent?.trim() === words,
    );
  await wait(() => item() !== undefined);
  act(() => item()?.click());
}

describe("a link changed from Relatives", () => {
  it("says it's removed, once its row has gone, with Undo that brings it back", async () => {
    const said = vi.spyOn(toast, "success").mockImplementation(() => "");
    await relatives();
    await choose("Hassan bin Ismail", "Remove link");
    await until("Remove this link?");
    const sure = [...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')].at(-1);
    act(() => sure?.click());
    await until("No parents recorded.");
    await wait(() => said.mock.calls.length > 0);
    expect(said.mock.calls.map(([words]) => words)).toEqual(["Link removed."]);

    const undo = said.mock.lastCall?.[1]?.action as { label: string; onClick: () => void };
    expect(undo?.label).toBe("Undo");
    act(() => undo.onClick());
    await until("Hassan bin Ismail");
    expect(asked.at(-1)).toBe("POST /api/history/undo?step=step-1");
  });

  // Two windows on one family, as the app and a browser: it stayed, to be refused each time.
  it("takes a link away that has gone already, from another window", async () => {
    const said = vi.spyOn(toast, "error").mockImplementation(() => "");
    await relatives();
    await choose("Hassan bin Ismail", "Remove link");
    await until("Remove this link?");
    fatherLinked = false;
    const sure = [...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')].at(-1);
    act(() => sure?.click());
    await until("No parents recorded.");
    await wait(() => said.mock.calls.length > 0);
    expect(said.mock.calls.map(([words]) => words)).toEqual(["That link isn't in the tree."]);
  });

  it("says a child's kind changed, once the child has moved among those of that kind", async () => {
    const said = vi.spyOn(toast, "success").mockImplementation(() => "");
    await relatives();
    await choose("Amir bin Zaki", "Adoptive");
    await wait(() => document.body.textContent?.includes("Adoptive") ?? false);
    await wait(() => said.mock.calls.length > 0);
    expect(said.mock.calls.map(([words]) => words)).toEqual(["Link updated."]);
  });
});
