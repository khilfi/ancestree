// @vitest-environment jsdom
/** A view-only copy on a phone, where most relatives open one. */
import { act } from "react";
import { createRoot, type Root as Rendered } from "react-dom/client";
import { createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppLayout } from "@/app/AppLayout";
import { Root } from "@/app/Root";
import { closeFamilyFacts } from "@/lib/familyFacts";
import { NARROW } from "@/lib/media";
import { installCopy } from "./answers";
import { named, until } from "./looking";
import type { CopySnapshot } from "./snapshot";
import family from "./tour-family.json";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// As in a browser, "/api/…" is read against the page. (Before the app's API client is made.)
vi.hoisted(() => {
  const NodeRequest = globalThis.Request;
  globalThis.Request = class extends NodeRequest {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      const { signal: _, ...rest } = init ?? {}; // jsdom's signals aren't Node's
      super(typeof input === "string" ? new URL(input, window.location.href) : input, rest);
    }
  };
});

const copy = { ...family, graph: { people: [], links: [] } } as unknown as CopySnapshot;
let root: Rendered | undefined;

async function look({ phone }: { phone: boolean }) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: phone && query === NARROW,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  installCopy(copy);
  const router = createMemoryRouter(
    [{ path: "/", element: <AppLayout />, children: [{ path: "tree", element: null }] }],
    { initialEntries: ["/tree"] },
  );
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root?.render(<Root router={router} copy={copy.about} />));
  return router;
}

afterEach(() => {
  act(() => {
    closeFamilyFacts();
    root?.unmount();
  });
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

const facts = () => document.querySelector('aside[aria-label="Family facts"]');

describe("whose copy it is, on a phone", () => {
  it("shows how old it is without anything being opened", async () => {
    await look({ phone: true });
    const badge = [...document.querySelectorAll("header button")].find((button) =>
      button.textContent?.includes("Keluarga Contoh"),
    );
    // jsdom applies no styles: the words for a phone are those hidden from the wider window.
    expect(badge?.querySelector(".md\\:hidden")?.textContent).toBe("Keluarga Contoh27 Sept 2026");
  });

  it("sends additions to the menu that's there: More, on a phone", async () => {
    await look({ phone: true });
    act(() =>
      named("Keluarga Contoh · view-only, 27 Sept 2026Keluarga Contoh27 Sept 2026").click(),
    );
    await until("About this copy");
    const where = [...document.querySelectorAll("strong")].find((each) =>
      each.textContent?.includes("Import template"),
    );
    expect(where?.textContent).toContain("More");
  });
});

describe("Family facts, on a phone", () => {
  it("gives way to someone opened from it, who'd be under it", async () => {
    const router = await look({ phone: true });
    act(() => named("Family facts").click());
    await until("Oldest recorded");

    await act(async () => named("Umar").click());

    expect(router.state.location.search).toContain("person=");
    expect(facts()).toBeNull();
  });

  it("stays beside them in a wider window", async () => {
    const router = await look({ phone: false });
    act(() => named("Family facts").click());
    await until("Oldest recorded");

    await act(async () => named("Umar").click());

    expect(router.state.location.search).toContain("person=");
    expect(facts()).not.toBeNull();
  });
});
