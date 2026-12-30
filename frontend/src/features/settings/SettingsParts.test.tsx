// @vitest-environment jsdom
/**
 * Settings in fewer places: Kinship, and You and your family, each with its parts
 * headed and listed at the top, each a click away; the old addresses opening the new page at
 * their part; and every Settings link in the app landing on its page, and its part. One name,
 * one place: What's missing gone to Family facts, and Me to its menu, their old
 * addresses leading there; Help a link to the guide. The engine's answers are made up here.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { createMemoryRouter, matchRoutes, type RouteObject, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { appRoutes } from "@/app/routes";
import { useFamilyFactsOpen } from "@/lib/familyFacts";
import { until } from "@/viewer/looking";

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

const SETTINGS = appRoutes[0]?.children?.find((route) => route.path === "settings");
const MISSING = appRoutes[0]?.children?.find((route) => route.path === "missing");
if (!SETTINGS || !MISSING) throw new Error("no Settings");

/** The tree, saying which of Family facts' tabs is open, if any. */
function Tree() {
  return <p>The tree, Family facts: {useFamilyFactsOpen() ?? "closed"}</p>;
}

const ROUTES: RouteObject[] = [
  { path: "/", children: [SETTINGS, MISSING, { path: "tree", element: <Tree /> }] },
];

const FAMILIES = {
  open: "aaaaaaaaaaaaaaaa",
  families: [
    {
      id: "aaaaaaaaaaaaaaaa",
      name: "Keluarga Contoh",
      open: true,
      role: "",
      in_step: null,
      added: "2026-10-01T09:00:00+00:00",
    },
  ],
  removed: [],
};

/** The engine's answers: a family on its own, with no family folder; `desktop` for the
 *  desktop app's families, which a browser doesn't have; `folder` for a family folder; `more`
 *  for anything else. */
function answer(desktop: boolean, folder: object = {}, more: Record<string, unknown> = {}) {
  const answers: Record<string, unknown> = {
    "/api/me": { person: null },
    "/api/kinds": [],
    "/api/kinship/settings": { language: "en", titles: ["long"], youngest: "su" },
    "/api/trash": [],
    "/api/family-folder": {
      available: false,
      email: null,
      setup: null,
      asking: [],
      changes: [],
      answers: [],
      members: [],
      ...folder,
    },
    ...(desktop ? { "/api/desktop/families": FAMILIES } : {}),
    ...more,
  };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://localhost")
      .pathname;
    return path in answers
      ? Response.json(answers[path])
      : Response.json({ detail: "not here" }, { status: 404 });
  });
}

let root: Root | undefined;
let brought: string[] = [];

beforeEach(() => {
  brought = [];
  // jsdom lays nothing out: note which part was brought into view.
  Element.prototype.scrollIntoView = function (this: Element) {
    brought.push(this.id);
  };
});

afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

function open(address: string) {
  const router = createMemoryRouter(ROUTES, { initialEntries: [address] });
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
  return router;
}

function heading(part: string): string | undefined {
  return document.getElementById(part)?.querySelector("h2")?.textContent ?? undefined;
}

const listed = (label: string) =>
  [...document.querySelectorAll(`nav[aria-label="${label}"] a`)].map((link) =>
    link.textContent?.trim(),
  );

describe("Settings in fewer places", () => {
  it("reads Kinship, You and your family, then the rest", async () => {
    answer(true);
    open("/settings");
    await until("Relationship kinds");
    expect(listed("Settings")).toEqual([
      "Kinship",
      "You and your family",
      "Import",
      "Map",
      "Backups",
      "Trash",
      "Help",
      "About",
    ]);
  });

  it("shows Kinship's two parts, headed, and lists them at the top", async () => {
    answer(true);
    const router = open("/settings/kinship");
    await until("Relationship kinds");
    expect(listed("On this page")).toEqual(["Malay birth-order titles", "Relationship kinds"]);
    expect([heading("titles"), heading("kinds")]).toEqual([
      "Malay birth-order titles",
      "Relationship kinds",
    ]);
    expect(router.state.location.hash).toBe("");
    expect(brought).toEqual([]); // opened at its top
  });

  it("shows You and your family's two parts in the desktop app, and one in a browser", async () => {
    answer(true);
    open("/settings/family");
    await until("Add a family…");
    expect(listed("On this page")).toEqual(["Families", "Family folder"]);
    expect([heading("families"), heading("family-folder")]).toEqual(["Families", "Family folder"]);
    expect(document.getElementById("me")).toBeNull(); // in the Me menu alone
    act(() => root?.unmount());
    document.body.replaceChildren();

    answer(false);
    open("/settings/family");
    await until("Family folder");
    expect(listed("On this page")).toEqual(["Family folder"]);
    expect(document.getElementById("families")).toBeNull();
  });

  it("brings a part into view when its name at the top is clicked", async () => {
    answer(true);
    const router = open("/settings/family");
    await until("Add a family…");
    const link = [...document.querySelectorAll('nav[aria-label="On this page"] a')].find(
      (each) => each.textContent === "Family folder",
    );
    await act(async () =>
      link?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })),
    );
    expect(router.state.location.hash).toBe("#family-folder");
    expect(brought.at(-1)).toBe("family-folder");
  });

  it.each([
    ["/settings/families", "/settings/family", "families", "Families"],
    ["/settings/family-folder", "/settings/family", "family-folder", "Family folder"],
    ["/settings/kinds", "/settings/kinship", "kinds", "Relationship kinds"],
  ])("opens %s, an old address, at its part", async (old, page, part, title) => {
    answer(true);
    const router = open(old);
    await until(title);
    await until("On this page");
    expect(router.state.location.pathname).toBe(page);
    expect(router.state.location.hash).toBe(`#${part}`);
    for (let tries = 0; tries < 100 && !document.getElementById(part); tries++) {
      await act(async () => new Promise((done) => setTimeout(done, 10)));
    }
    expect(heading(part)).toBe(title);
    expect(brought).toContain(part);
  });

  it("opens /settings/me, Me's old address, at the page it was on", async () => {
    answer(true);
    const router = open("/settings/me");
    await until("Add a family…");
    expect(router.state.location.pathname).toBe("/settings/family");
    expect(router.state.location.hash).toBe("");
  });

  it.each(["/settings/missing", "/missing"])(
    "opens %s, an old address of What's missing, as Family facts' tab",
    async (old) => {
      answer(true);
      const router = open(old);
      await until("The tree, Family facts: missing");
      expect(router.state.location.pathname).toBe("/tree");
    },
  );

  it("lists the columns the template has, and no place of death, which an import doesn't read", async () => {
    answer(true);
    open("/settings/import");
    await until("What goes in each column");
    const guide = [...document.querySelectorAll("button")].find((each) =>
      each.textContent?.includes("What goes in each column"),
    );
    act(() => guide?.click());
    await until("Birthplace, Lives in");
    expect(document.body.textContent).not.toContain("Death place");
  });

  it("lets a workbook be chosen, so that it's said how to save it as CSV", async () => {
    answer(true);
    open("/settings/import");
    await until("Import from a spreadsheet");
    const kinds = document.querySelector<HTMLInputElement>('input[type="file"]')?.accept.split(",");
    // Left out, a relative's .xlsx isn't among the files offered at all: it seems not to be there.
    expect(kinds).toEqual(expect.arrayContaining([".csv", ".xlsx", ".xls", ".ods", ".numbers"]));
  });

  it("says first, on a relative's computer, that importing is the keeper's", async () => {
    answer(true, { setup: "member", role: "contributor" });
    open("/settings/import");
    await until(
      "Only the family's keeper brings people in from a spreadsheet: send them the file.",
    );
    const buttons = [...document.querySelectorAll("button")].map((each) => each.textContent);
    expect(buttons).toContain("Template (.csv)"); // to fill in, and send
    expect(buttons).not.toContain("Choose a file…");
  });

  // Each was offered there and refused only once it was filled in, or confirmed.
  const buttons = () => [...document.querySelectorAll("button")].map((each) => each.textContent);
  const LABEL = { neutral: "guardian", male: null, female: null };
  const KINDS = {
    "/api/relationship-kinds": [
      {
        key: "guardian",
        label: "Guardian",
        builtin: false,
        active: true,
        in_layout: false,
        usage: 0,
        parent_label: LABEL,
        child_label: { ...LABEL, neutral: "ward" },
      },
    ],
  };
  const BACKUPS = {
    "/api/backups": {
      folder: "backups",
      reachable: true,
      automatic_backups: true,
      bin: "Recycle Bin",
      backups: [
        {
          name: "a.zip",
          folder: "backups",
          made_at: "2026-10-02T09:00:00+00:00",
          people: 3,
          links: 2,
          files: 1,
          size: 1000,
        },
      ],
    },
  };
  const ZAINAB = {
    entry: "e1",
    full_name: "Zainab",
    deleted_at: "2026-10-02T09:00:00+00:00",
    restore_until: "2026-11-01T09:00:00+00:00",
    link_count: 0,
  };

  it("shows the relationship kinds on a relative's computer, and says whose they are", async () => {
    answer(true, { setup: "member", role: "trusted" }, KINDS);
    open("/settings/kinship");
    await until("The family's keeper sets them, for everyone");
    await until("guardian");
    expect(buttons()).not.toContain("Add kind");
    expect(buttons()).not.toContain("Edit");
    const switches = [...document.querySelectorAll<HTMLButtonElement>('[role="switch"]')];
    expect(switches.map((each) => each.disabled)).toEqual([true, true]);
  });

  it("changes the kinds on the keeper's computer, but not while the family is offered", async () => {
    answer(true, { setup: "keeper", role: "keeper" }, KINDS);
    open("/settings/kinship");
    await until("guardian");
    expect(buttons()).toEqual(expect.arrayContaining(["Add kind", "Edit"]));
    act(() => root?.unmount());
    answer(true, { setup: "keeper", role: "keeper", offer_made: { name: "Laptop" } }, KINDS);
    open("/settings/kinship");
    await until("guardian");
    await vi.waitFor(() => expect(buttons()).not.toContain("Add kind"));
  });

  it("says first, on a relative's computer, that restoring a backup is the keeper's", async () => {
    answer(true, { setup: "member", role: "contributor" }, BACKUPS);
    open("/settings/backups");
    await until("Only the family's keeper restores a backup, for everyone.");
    await until("2 Oct 2026");
    expect(buttons()).not.toContain("Restore…");
    act(() => root?.unmount());
    answer(true, {}, BACKUPS);
    open("/settings/backups");
    await until("2 Oct 2026");
    expect(buttons()).toContain("Restore…");
  });

  it("sends the keeper to no one but themselves while they offer the family", async () => {
    const offer = { device: "d2", name: "Mak Long's laptop", after: "trusted", made: "2026-10-10" };
    const offering = { setup: "keeper", role: "keeper", offer_made: offer };
    answer(true, offering, { "/api/trash": [ZAINAB] });
    open("/settings/trash");
    await until("They can't be brought back until your offer of the family is answered.");
    expect(document.body.textContent).not.toContain("ask the family's keeper");
  });

  it("brings no one back from the Trash on a viewer's computer, and says who can", async () => {
    answer(true, { setup: "member", role: "viewer" }, { "/api/trash": [ZAINAB] });
    open("/settings/trash");
    await until("They can't be brought back on this computer: ask the family's keeper.");
    await until("Zainab");
    expect(buttons()).not.toContain("Restore");
    act(() => root?.unmount());
    answer(true, { setup: "member", role: "contributor" }, { "/api/trash": [ZAINAB] });
    open("/settings/trash");
    await until("Zainab");
    expect(buttons()).toContain("Restore"); // it goes to the keeper, as any change of theirs
  });

  it("says of someone whose record in the Trash is damaged that they can't be restored", async () => {
    answer(true, {}, { "/api/trash": [{ ...ZAINAB, damaged: true }] });
    open("/settings/trash");
    await until("Zainab");
    await until("so they can't be restored from it. A backup made before then still has them.");
    expect(buttons()).not.toContain("Restore");
    expect(document.body.textContent).not.toContain("days left");
  });

  it("offers no Restore for someone in the Trash who's in the tree again", async () => {
    answer(true, {}, { "/api/trash": [{ ...ZAINAB, in_tree: true }] });
    open("/settings/trash");
    await until("Zainab");
    await until("In the tree again");
    expect(buttons()).not.toContain("Restore"); // it could only be refused
  });

  it("says In the tree of a kind by the tree's own name", async () => {
    answer(true);
    open("/settings/kinship");
    await until("are placed under this parent in the tree.");
    expect(document.body.textContent).not.toContain("lineage layout");
  });

  it("leads every Settings link in the app to its page, and its part", async () => {
    const src = join(process.cwd(), "src"); // the tests run in frontend/
    const found = new Set<string>();
    for (const name of readdirSync(src, { recursive: true }) as string[]) {
      if (!/\.tsx?$/.test(name) || /\.test\./.test(name)) continue;
      const text = readFileSync(join(src, name), "utf-8");
      for (const [, address] of text.matchAll(/["'`](\/settings(?:\/[\w-]+)?(?:#[\w-]+)?)["'`]/g)) {
        if (address) found.add(address);
      }
    }
    expect(found).toContain("/settings/family#family-folder");
    expect(found).toContain("/settings/family#families");
    for (const address of found) {
      const [path = "", part] = address.split("#");
      expect(matchRoutes(ROUTES, path), address).not.toBeNull();
      if (!part) continue;
      answer(true);
      open(address);
      for (let tries = 0; tries < 200 && !document.getElementById(part); tries++) {
        await act(async () => new Promise((done) => setTimeout(done, 10)));
      }
      expect(heading(part), address).toBeTruthy();
      act(() => root?.unmount());
      document.body.replaceChildren();
    }
  });
});
