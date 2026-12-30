// @vitest-environment jsdom
/** What a copy's page starts, and in what order. */
import { expect, it, vi } from "vitest";
import { backCloses } from "./back";
import { openCopy } from "./snapshot";

const started: string[] = [];

vi.mock("@/app/Root", () => ({ Root: () => null }));
vi.mock("./routes", () => ({ copyRoutes: [] }));
vi.mock("./answers", () => ({ installCopy: () => started.push("answers") }));
vi.mock("./back", () => ({ backCloses: vi.fn(() => started.push("back")) }));
vi.mock("./snapshot", () => ({
  DamagedError: Error,
  readSealed: () => ({ format: 1, gzip: "" }),
  openCopy: vi.fn(async () => ({ about: {} })),
}));
vi.mock("react-router", () => ({ createHashRouter: () => started.push("router") }));

// A minute: the page's styles and fonts are read in first, slowly on a busy computer.
it("listens for Back before the router does, so that it hears of each step first", {
  timeout: 60_000,
}, async () => {
  document.body.innerHTML = '<div id="root"></div>';
  await import("./main");
  await vi.waitFor(() => expect(backCloses).toHaveBeenCalledOnce(), { timeout: 10_000 });
  expect(openCopy).toHaveBeenCalledOnce();
  expect(started).toEqual(["answers", "back", "router"]);
});
