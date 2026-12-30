// @vitest-environment jsdom
/**
 * Settings kept together, saved from a page that read them a while ago: another window, or the
 * family arriving from the family folder, has changed one since. Only what's chosen here is
 * changed; the rest stays as it is now.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { KindView } from "@/api/types";
import { LanguageSwitch } from "@/features/kinship/LanguageSwitch";
import { until } from "@/viewer/looking";
import { KindDialog } from "./KindDialog";
import { KinshipSection } from "./KinshipSection";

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
let engine: Record<string, Record<string, unknown>> = {};
let saved: { path: string; body: unknown }[] = [];

async function show(page: ReactNode, text: string, holds: typeof engine) {
  engine = holds;
  saved = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const request = input as Request;
    const path = new URL(request.url).pathname;
    if (request.method === "PUT") {
      engine[path] = await request.json();
      saved.push({ path, body: engine[path] });
    }
    if (request.method === "PATCH") saved.push({ path, body: await request.json() });
    const held = engine[path];
    return held ? Response.json(held) : new Response("{}", { status: 404 });
  });
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  act(() => root?.render(<QueryClientProvider client={client}>{page}</QueryClientProvider>));
  await until(text);
  await settle();
}

const settle = () => act(async () => new Promise((done) => setTimeout(done, 20)));

function button(name: string): HTMLButtonElement {
  const found = [...document.querySelectorAll("button")].find((each) =>
    each.textContent?.includes(name),
  );
  if (!found) throw new Error(`no button ${name}`);
  return found;
}

function type(field: string, value: string) {
  const input = document.getElementById(field) as HTMLInputElement;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function sent() {
  for (let tries = 0; tries < 200 && saved.length === 0; tries++) {
    await act(async () => new Promise((done) => setTimeout(done, 10)));
  }
  return saved;
}

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

const KINSHIP = "/api/kinship/settings";
const TITLES = { language: "en", titles: ["long", "ngah"], youngest: "su" };

describe("settings changed elsewhere since the page read them", () => {
  it("keeps the family's new titles when the language is switched", async () => {
    await show(<LanguageSwitch />, "Jawa", { [KINSHIP]: TITLES });
    await vi.waitFor(() => expect(button("Jawa").disabled).toBe(false)); // read, so it can be
    engine[KINSHIP] = { ...TITLES, titles: ["sulung", "ngah"] }; // the keeper's, just arrived
    act(() => button("Jawa").click());
    expect(await sent()).toEqual([
      { path: KINSHIP, body: { language: "jv", titles: ["sulung", "ngah"], youngest: "su" } },
    ]);
  });

  it("keeps the language when titles are saved", async () => {
    await show(<KinshipSection />, "Malay birth-order titles", { [KINSHIP]: TITLES });
    engine[KINSHIP] = { ...TITLES, language: "ms" };
    type("title-0", "sulung");
    act(() => button("Save titles").click());
    expect(await sent()).toEqual([
      { path: KINSHIP, body: { language: "ms", titles: ["sulung", "ngah"], youngest: "su" } },
    ]);
  });

  it("changes only the words changed of a relationship kind", async () => {
    const wording = { neutral: "a", male: "b", female: "c" };
    const kind: KindView = {
      key: "guardian",
      label: "Guardian",
      parent_label: wording,
      child_label: wording,
      blood: false,
      in_layout: true,
      builtin: false,
      active: true,
      sort_order: 5,
      words: {},
      usage: 0,
    };
    await show(<KindDialog kind={kind} onClose={() => {}} />, "Edit “Guardian”", {
      "/api/relationship-kinds/guardian": kind as unknown as Record<string, unknown>,
    });
    type("kind_label", "Guardian (wali)");
    act(() => button("Save").click());
    expect((await sent())[0]?.body).toEqual({ label: "Guardian (wali)" });
  });
});
