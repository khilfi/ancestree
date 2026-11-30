// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it } from "vitest";
import {
  holdList,
  holdPanel,
  listMoved,
  notesPlace,
  panelResized,
  useNotesPlace,
} from "./notesBeside";

/*
 * The notes in the corner beside someone's open panel (D103): their right edge 24 pixels clear
 * of the panel's left, a note as wide as sonner has it (356) or as the view beside the panel
 * leaves room for, following the panel as its handle moves and the window changes; none of it
 * with no panel open.
 */

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Edges = { left: number; right: number };

/** A window `width` across, holding a view and someone's panel side by side from `from`. */
function page(width: number, panelLeft: number, from = 0) {
  Object.defineProperty(document.documentElement, "clientWidth", {
    configurable: true,
    get: () => width,
  });
  const group = document.createElement("div");
  const panel = document.createElement("div");
  group.append(panel);
  document.body.append(group);
  const box = (edges: Edges) => () => ({ ...edges, x: edges.left }) as DOMRect;
  group.getBoundingClientRect = box({ left: from, right: width });
  panel.getBoundingClientRect = box({ left: panelLeft, right: width });
  return {
    panel,
    /** The handle dragged, or the window made another width. */
    move(next: { width?: number; panelLeft: number }) {
      if (next.width !== undefined) {
        const now = next.width;
        Object.defineProperty(document.documentElement, "clientWidth", {
          configurable: true,
          get: () => now,
        });
        group.getBoundingClientRect = box({ left: from, right: now });
      }
      panel.getBoundingClientRect = box({ left: next.panelLeft, right: next.width ?? width });
    },
  };
}

/** The map's place list, its left edge there, in the map's area, which starts at 0. */
function placeList(left: number, width = 288) {
  const area = document.createElement("div");
  const list = document.createElement("div");
  area.append(list);
  document.body.append(area);
  let now = left;
  area.getBoundingClientRect = () => ({ left: 0, right: now + width }) as DOMRect;
  list.getBoundingClientRect = () => ({ left: now, right: now + width }) as DOMRect;
  return {
    list,
    to(next: number) {
      now = next;
    },
  };
}

const none = () => {
  holdPanel(null);
  holdList(null);
};
beforeEach(none);
afterEach(() => {
  none();
  document.body.replaceChildren();
});

it("puts the notes beside an open panel, 24 pixels clear of it, as wide as sonner has them", () => {
  // 1366 pixels across, the panel 440 wide.
  const { panel } = page(1366, 926);
  holdPanel(panel);
  expect(notesPlace()).toEqual({ right: 464, width: 356 });
});

it("narrows a note where the view beside the panel is narrower than one", () => {
  // 800 pixels across, the panel 440 wide: the view beside it is 360.
  const { panel } = page(800, 360);
  holdPanel(panel);
  expect(notesPlace()).toEqual({ right: 464, width: 312 });
  // The view starting further in, as it would beside something at its left.
  const { panel: inner } = page(800, 360, 40);
  holdPanel(inner);
  expect(notesPlace()).toEqual({ right: 464, width: 272 });
});

it("follows the panel as its handle moves, and as the window changes", () => {
  const view = page(800, 360);
  holdPanel(view.panel);
  view.move({ panelLeft: 460 }); // the panel 100 narrower, by its handle
  panelResized();
  expect(notesPlace()).toEqual({ right: 364, width: 356 });
  // The window wider, the panel as wide as it was.
  view.move({ width: 1000, panelLeft: 560 });
  window.dispatchEvent(new Event("resize"));
  expect(notesPlace()).toEqual({ right: 464, width: 356 });
});

it("leaves the notes where they were with no panel open, or once it closes", () => {
  expect(notesPlace()).toBeNull();
  const { panel } = page(1366, 926);
  holdPanel(panel);
  holdPanel(null);
  expect(notesPlace()).toBeNull();
});

// The map's place list (D103), docked at the right of the map, beside it or over it.
it("puts the notes clear of the place list, with no panel open, and back once it closes", () => {
  page(1366, 1366);
  holdList(placeList(1078).list);
  expect(notesPlace()).toEqual({ right: 312, width: 356 });
  holdList(null);
  expect(notesPlace()).toBeNull();
});

it("puts them clear of the list beside an open panel, and of the panel alone once it closes", () => {
  holdPanel(page(1366, 926).panel);
  holdList(placeList(637).list);
  expect(notesPlace()).toEqual({ right: 1366 - 637 + 24, width: 356 });
  holdList(null);
  expect(notesPlace()).toEqual({ right: 464, width: 356 });
});

it("narrows them beside the list, but no further than beside a panel: there they stand over it", () => {
  holdPanel(page(1040, 599).panel);
  const list = placeList(311); // over the map: 311 left of it
  holdList(list.list);
  expect(notesPlace()).toEqual({ right: 1040 - 311 + 24, width: 263 });
  list.to(307); // 259, the narrowest beside a panel
  listMoved();
  expect(notesPlace()).toEqual({ right: 1040 - 307 + 24, width: 259 });
  list.to(306); // one less
  listMoved();
  expect(notesPlace()).toEqual({ right: 1040 - 599 + 24, width: 356 });
  // With no panel, where they always were.
  holdPanel(null);
  expect(notesPlace()).toBeNull();
});

it("follows the list as the map's area changes", () => {
  page(1366, 1366);
  const list = placeList(1078);
  holdList(list.list);
  list.to(700);
  listMoved();
  expect(notesPlace()).toEqual({ right: 690, width: 356 });
});

function Shown() {
  const place = useNotesPlace();
  return <p>{place ? `${place.right} ${place.width}` : "where they were"}</p>;
}

it("tells whoever places the notes, as the panel opens, moves and closes", () => {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<Shown />));
  expect(host.textContent).toBe("where they were");
  const view = page(1366, 926);
  act(() => holdPanel(view.panel));
  expect(host.textContent).toBe("464 356");
  view.move({ panelLeft: 1026 });
  act(() => panelResized());
  expect(host.textContent).toBe("364 356");
  view.move({ width: 900, panelLeft: 460 });
  act(() => {
    window.dispatchEvent(new Event("resize"));
  });
  expect(host.textContent).toBe("464 356");
  act(() => holdPanel(null));
  expect(host.textContent).toBe("where they were");
  act(() => root.unmount());
});
