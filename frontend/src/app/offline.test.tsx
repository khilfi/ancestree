// @vitest-environment jsdom
/**
 * The internet gone while AncesTree is open: its engine is on this computer and still answers, so
 * people are read and changes saved as before. Left as TanStack Query comes, everything asked
 * waited, with nothing said, until the browser said the internet was back. People are made up.
 */
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { createMemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { useDeletePerson, usePerson } from "@/api/queries";
import { Root } from "./Root";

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

const NAMES: Record<string, string> = { aina: "Aina binti Hassan", adam: "Adam bin Johari" };

/** Someone read, another opened, and the one open moved to the Trash, by the app's own ways. */
function People() {
  const [id, setId] = useState("aina");
  const person = usePerson(id);
  const trash = useDeletePerson();
  return (
    <>
      <h2>{person.data?.full_name ?? "Reading…"}</h2>
      <button type="button" onClick={() => setId("adam")}>
        Open Adam
      </button>
      <button type="button" onClick={() => trash.mutate(id)}>
        Move to Trash
      </button>
    </>
  );
}

afterEach(() => {
  act(() => void window.dispatchEvent(new Event("online")));
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

it("reads and saves with the internet gone", async () => {
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    asked.push(`${request.method} ${pathname}`);
    return Response.json({ full_name: NAMES[pathname.split("/").at(-1) ?? ""] });
  });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  /** As soon as it's so, however busy the computer. */
  const once = (so: () => void) =>
    vi.waitFor(async () => {
      await act(() => new Promise((done) => setTimeout(done, 5)));
      so();
    });
  const name = () => host.querySelector("h2")?.textContent;
  const click = (words: string) =>
    act(() => [...host.querySelectorAll("button")].find((b) => b.textContent === words)?.click());

  act(() => root.render(<Root router={createMemoryRouter([{ path: "/", Component: People }])} />));
  await once(() => expect(name()).toBe("Aina binti Hassan"));

  // What the browser says as the Wi-Fi drops; 127.0.0.1 answers all the same.
  act(() => void window.dispatchEvent(new Event("offline")));
  click("Open Adam");
  await once(() => expect(name()).toBe("Adam bin Johari"));
  click("Move to Trash");
  await once(() => expect(asked).toContain("DELETE /api/persons/adam"));

  // Back again after a minute, what's open is read again, as when the window is come back to.
  asked.length = 0;
  const later = Date.now() + 60_000;
  vi.spyOn(Date, "now").mockImplementation(() => later);
  act(() => void window.dispatchEvent(new Event("online")));
  await once(() => expect(asked).toContain("GET /api/persons/adam"));
  vi.restoreAllMocks();
  act(() => root.unmount());
});
