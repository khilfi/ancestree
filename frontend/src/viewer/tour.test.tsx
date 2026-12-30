// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root as Rendered } from "react-dom/client";
import { createMemoryRouter } from "react-router";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { AppLayout } from "@/app/AppLayout";
import { Root } from "@/app/Root";
import { PersonPanel } from "@/features/person/PersonPanel";
import { golden } from "@/kinship/golden";
import { installCopy } from "./answers";
import { controls, named, until } from "./looking";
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

// The same made-up family's graph and word lists, as the backend writes them down: what
// the copy's relationship finder works from.
const seed = golden("seed");
const copy = {
  ...family,
  graph: { people: seed.people, links: seed.links },
  kinship: seed.kinship,
} as unknown as CopySnapshot;
const HASSAN = Object.keys(copy.persons ?? {})[0] ?? "";
const nothing = () => {};

// Anything that would add, change or delete, by the name it's shown or read out with.
const CHANGES = [
  /^Add person/,
  /^Undo/,
  /^Redo/,
  /^Settings$/,
  /^Edit$/,
  /^Move to Trash$/,
  /^Centre the tree here$/,
  /^(Add|Change) (a|the) photo$/,
  /^Add (parent|spouse|sibling|child)$/,
  /^Link with /,
  /^Move .+ in the birth order$/,
  /^Make a copy/,
  /^Fill them in/,
];

function changes(): string[] {
  return [...controls(), ...items()].filter((name) => CHANGES.some((change) => change.test(name)));
}

/** The items of the menus open now, by what they say. */
function items(): string[] {
  return [...document.querySelectorAll('[role="menuitem"]')].map(
    (item) => item.textContent?.trim() ?? "",
  );
}

/** The panel's More, opened as the keyboard opens it. A menu measures where it goes. */
async function openMore(): Promise<void> {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  const more = document.querySelector('aside button[aria-label^="More for "]');
  if (!more) throw new Error(`No More in the panel, among: ${controls().join(", ")}`);
  act(() => {
    more.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  });
  for (let tries = 0; tries < 100 && items().length === 0; tries++) {
    await act(async () => {
      await new Promise((done) => setTimeout(done, 10));
    });
  }
}

function item(name: string): HTMLElement {
  const found = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
    (each) => each.textContent?.trim() === name,
  );
  if (!found) throw new Error(`No "${name}" among: ${items().join(", ")}`);
  return found;
}

describe("a view-only copy, looked around", () => {
  let host: HTMLDivElement;
  let root: Rendered;

  beforeAll(async () => {
    installCopy(copy);
    const router = createMemoryRouter([
      {
        path: "/",
        element: <AppLayout />,
        children: [
          {
            index: true,
            element: (
              <PersonPanel
                personId={HASSAN}
                onSelect={nothing}
                onClose={nothing}
                onDelete={nothing}
                onFindRelationship={nothing}
              />
            ),
          },
        ],
      },
    ]);
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root.render(<Root router={router} copy={copy.about} />));
    await until("Hassan bin Ismail");
  });

  afterAll(() => {
    act(() => root.unmount());
    document.body.replaceChildren();
  });

  it("says which copy it is, and offers nothing to change", () => {
    expect(document.body.textContent).toContain("Keluarga Contoh · view-only");
    expect(controls()).toContain("Export");
    expect(changes()).toEqual([]);
  });

  it("shows relatives without ways to add or relink them", async () => {
    act(() => {
      named("Relatives (10)").dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    });
    await until("Nenek Fatimah");
    expect(changes()).toEqual([]);
  });

  it("exports what the copy carries, but makes no copies of it", async () => {
    // Export, a short menu.
    act(() => {
      named("Export").dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0 }));
    });
    await until("Import template");
    expect(document.body.textContent).not.toContain("View-only copy…");
    expect(changes()).toEqual([]);
    act(() => {
      document
        .querySelector('[role="menu"]')
        ?.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
  });

  it("says where the template to send a correction with is, and Find relationship", async () => {
    const about = [...document.querySelectorAll("button")].find((button) =>
      button.textContent?.includes("view-only"),
    );
    act(() => about?.click());
    await until("To add someone or correct something");
    // The styles, which jsdom hasn't, show More or, in a very wide window, Export.
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(
      "MoreExport → Import template",
    );
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(
      "open someone, click More under their name, and choose Find relationship",
    );
    act(() => {
      document
        .querySelector('[role="dialog"]')
        ?.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
  });

  it("gives Family facts as they were when the copy was made", async () => {
    act(() => named("Family facts").click());
    await until("when this copy was made");
    expect(changes()).toEqual([]);
  });

  it("finds relationships, and lets each viewer say who they are", async () => {
    act(() => {
      named("Details").dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    });
    await until("Full name");
    // In More, under their name: only what changes nothing.
    await openMore();
    expect(items()).toEqual(["Find relationship"]);
    expect(changes()).toEqual([]);
    act(() => {
      item("Find relationship").dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
      );
    });

    Element.prototype.scrollIntoView ??= () => {}; // the list keeps who's pointed at in view
    act(() => named("Me").click());
    await until("Which person are you?");
    const search = document.querySelector<HTMLInputElement>('[aria-label="Search for yourself"]');
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    act(() => {
      setValue?.call(search, "zul");
      search?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await until("Zulkifli bin Hassan");
    const zul = [...document.querySelectorAll<HTMLElement>('[role="option"]')].find((option) =>
      option.textContent?.includes("Zulkifli bin Hassan"),
    );
    act(() => zul?.click());

    // Worked out by the copy's own finder: Hassan is Zul's father.
    await until("Your father");
    expect(changes()).toEqual([]);
  });
});

describe("a view-only copy's fan chart, drawn from someone", () => {
  it("offers Fan from here in the panel, and nothing that changes the family", async () => {
    installCopy(copy);
    let drawn = 0;
    const panel = (fromHere?: { layout: "hourglass" | "fan"; onClick: () => void }) => (
      <PersonPanel
        personId={HASSAN}
        onSelect={nothing}
        onClose={nothing}
        onDelete={nothing}
        fromHere={fromHere}
      />
    );
    const router = createMemoryRouter([
      {
        path: "/",
        element: <AppLayout />,
        children: [{ index: true, element: panel({ layout: "fan", onClick: () => drawn++ }) }],
      },
    ]);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    act(() => root.render(<Root router={router} copy={copy.about} />));
    await until("Hassan bin Ismail");

    await openMore();
    expect(items()).toEqual(["Fan from here"]);
    act(() => item("Fan from here").click());
    expect(drawn).toBe(1);
    expect(changes()).toEqual([]);
    act(() => root.unmount());
    document.body.replaceChildren();
  });
});
