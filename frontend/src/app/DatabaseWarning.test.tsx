// @vitest-environment jsdom
/**
 * The engine there but stuck, or its database: it takes what it's asked and never answers. Seen by
 * freezing one, the page went on as if all were well for as long as it lasted, with every save
 * waiting. The engine's answers are made up here.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { DatabaseWarning } from "./DatabaseWarning";
import { SyncIndicator } from "./SyncIndicator";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.hoisted(() => {
  const NodeRequest = globalThis.Request;
  globalThis.Request = class extends NodeRequest {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      const { signal, ...rest } = init ?? {};
      super(typeof input === "string" ? new URL(input, window.location.href) : input, rest);
      if (signal) Object.defineProperty(this, "signal", { value: signal }); // jsdom's own
    }
  };
});

afterEach(() => {
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("says so within a minute when the engine takes what it's asked and never answers", async () => {
  vi.useFakeTimers();
  let stuck = false;
  const waiting = new Set<Request>(); // each holds one of the browser's 6 connections
  vi.stubGlobal("fetch", (request: Request) => {
    if (!stuck) return Promise.resolve(Response.json({ database: "up" }));
    waiting.add(request);
    return new Promise((_, stop) => {
      request.signal.addEventListener("abort", () => {
        waiting.delete(request);
        stop(new DOMException("Stopped", "AbortError"));
      });
    });
  });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const seconds = (count: number) => act(() => vi.advanceTimersByTimeAsync(count * 1000));
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <DatabaseWarning />
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
  await seconds(1);
  expect(host.textContent).toBe("");

  stuck = true;
  await seconds(75);
  expect(host.textContent).toBe("Can't reach the database");

  // Looked for again and again, and none of those left waiting: with 6, nothing else on the page
  // would be answered either, though it needs no database.
  await seconds(300);
  expect(waiting.size).toBeLessThanOrEqual(1);

  stuck = false; // free again: nothing to do but wait for the next look
  await seconds(75);
  expect(host.textContent).toBe("");
  act(() => root.unmount());
});

// A green tick, "In step", stood beside it: what was heard before the database stopped.
it("isn't beside a sign that the family is in step", async () => {
  vi.useFakeTimers();
  let database = "up";
  const status = {
    setup: "keeper",
    family: "Keluarga Contoh",
    available: true,
    email: "keeper@example.com",
    through: true,
    problem: "",
  };
  vi.stubGlobal("fetch", async (request: Request) =>
    new URL(request.url).pathname === "/api/health"
      ? Response.json({ database })
      : Response.json({ ...status, last_sync: new Date().toISOString() }),
  );
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const seconds = (count: number) => act(() => vi.advanceTimersByTimeAsync(count * 1000));
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <SyncIndicator />
          <DatabaseWarning />
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
  await seconds(1);
  expect(host.textContent).toContain("In step");

  database = "down";
  await seconds(20);
  expect(host.textContent).toBe("Can't reach the database");

  database = "up";
  await seconds(20);
  expect(host.textContent).toContain("In step");
  act(() => root.unmount());
});
