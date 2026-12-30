// @vitest-environment jsdom
/**
 * Children put in order from the keyboard, as a screen reader hears it: by name and place. The
 * engine's answers are made up here, and the people.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import type { PersonDetail } from "@/api/types";
import { RelativesTab } from "./RelativesTab";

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

const child = (id: string, full_name: string) => ({
  id,
  full_name,
  nickname: null,
  gender: "female",
  birth_year: null,
  death_year: null,
  photo_version: null,
  placeholder: false,
  label: "Daughter",
  link_id: `link-${id}`,
  kind: "biological",
});
const hassan = {
  id: "hassan",
  full_name: "Hassan bin Ismail",
  gender: "male",
  parents: [],
  spouses: [],
  siblings: [],
  child_groups: [
    {
      kind: null,
      other_parents: [],
      order_decided: true,
      children: [
        child("id-1", "Aminah binti Hassan"),
        child("id-2", "Aina binti Hassan"),
        child("id-3", "Zaharah binti Hassan"),
      ],
    },
  ],
} as unknown as PersonDetail;

let root: Root | undefined;

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const heard = () => document.querySelector('[id^="DndLiveRegion"]')?.textContent;

const press = (on: EventTarget | null, code: string) =>
  act(async () => {
    on?.dispatchEvent(new KeyboardEvent("keydown", { code, key: code, bubbles: true }));
    await new Promise((done) => setTimeout(done, 50));
  });

it("says who is moved, and to which place, never a code", async () => {
  vi.stubGlobal("fetch", async () => new Response("{}", { status: 404 }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  // Each row under the one before: jsdom lays nothing out.
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const row = this.closest("li");
    const at = row ? [...(row.parentElement?.children ?? [])].indexOf(row) : 0;
    return new DOMRect(0, at * 40, 300, 40);
  });
  const nothing = () => {};
  const router = createMemoryRouter([
    { path: "/", element: <RelativesTab person={hassan} onOpen={nothing} /> },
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

  const handle = document.querySelector<HTMLElement>('[aria-label^="Move Aminah binti Hassan"]');
  handle?.focus();
  await press(handle, "Space");
  expect(heard()).toBe("Picked up Aminah binti Hassan, 1 of 3.");
  await press(document, "ArrowDown");
  expect(heard()).toBe("Aminah binti Hassan is at 2 of 3.");
  await press(document, "ArrowUp");
  expect(heard()).toBe("Aminah binti Hassan is at 1 of 3.");
  await press(document, "Escape");
  expect(heard()).toBe("Aminah binti Hassan stays where they were.");
  await press(handle, "Space");
  await press(document, "ArrowDown");
  await press(document, "Space");
  expect(heard()).toBe("Aminah binti Hassan is now 2 of 3.");
});
