import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import config from "../../vite.config";
import cases from "./sealed-cases.json";
import { openCopy, readSealed, WrongPasswordError } from "./snapshot";

afterEach(() => {
  vi.unstubAllGlobals();
});

// Sealed by the backend (exchange/copies.py), whose tests unseal the same cases.
describe("opening a copy's family", () => {
  it("opens what the backend sealed", async () => {
    expect(await openCopy(cases.open)).toEqual(cases.snapshot);
  });

  it("opens a locked copy with its password", async () => {
    expect(await openCopy(cases.locked, cases.password)).toEqual(cases.snapshot);
  });

  it("says so when the password is wrong or missing", async () => {
    await expect(openCopy(cases.locked, "kunci")).rejects.toThrow(WrongPasswordError);
    await expect(openCopy(cases.locked)).rejects.toThrow(WrongPasswordError);
  });

  it("says a copy without its family is damaged", async () => {
    await expect(openCopy({ format: 1 })).rejects.toThrow("damaged");
  });

  it("says so too when part of it changed on the way", async () => {
    const { gzip } = cases.open;
    const middle = gzip.length / 2;
    const changed = `${gzip.slice(0, middle)}AAAAAAAA${gzip.slice(middle + 8)}`;

    await expect(openCopy({ format: 1, gzip: changed })).rejects.toThrow("damaged");
    await expect(openCopy({ format: 1, gzip: gzip.slice(0, middle) })).rejects.toThrow("damaged");
    const garbled = `${gzip.slice(0, middle)}<&>${gzip.slice(middle + 3)}`;
    await expect(openCopy({ format: 1, gzip: garbled })).rejects.toThrow("damaged");
  });

  it("finds no family in a file cut short, rather than stopping on it", () => {
    const cut = JSON.stringify(cases.open).slice(0, 60);
    vi.stubGlobal("document", { getElementById: () => ({ textContent: cut }) });

    expect(readSealed()).toBeNull();
  });

  it("opens a locked copy where the browser keeps WebCrypto from the page", async () => {
    vi.stubGlobal("crypto", {}); // as Chrome on Android may, for a file from a chat app

    expect(await openCopy(cases.locked, cases.password)).toEqual(cases.snapshot);
    await expect(openCopy(cases.locked, "kunci")).rejects.toThrow(WrongPasswordError);
  });
});

describe("a copy's page, as it's built", () => {
  it("makes room for a phone's keyboard, rather than lie under it", () => {
    expect(built()).toContain("interactive-widget=resizes-content");
  });

  /** The page once the build has put the app in it, given what Vite hands over. */
  function built(): string {
    const page = {
      type: "asset",
      fileName: "viewer.html",
      source: readFileSync(new URL("../../viewer.html", import.meta.url), "utf8")
        .replace(/<script type="module".*<\/script>/, "")
        .replace(
          "</head>",
          '<script type="module" crossorigin src="./assets/a.js"></script></head>',
        ),
    };
    const settings = config({ mode: "viewer", command: "build" });
    const oneFile = (settings.plugins ?? [])
      .flat()
      .find(
        (each) => each && "name" in each && each.name === "ancestree-copy-one-file",
      ) as unknown as {
      generateBundle: { handler: (options: unknown, bundle: unknown) => void };
    };
    oneFile.generateBundle.handler.call(
      { error: (message: string) => expect.fail(message) } as never,
      {},
      { "viewer.html": page, "assets/a.js": { type: "chunk", code: "theApp()" } },
    );
    return page.source;
  }

  it("says it's opening first, then the app, and the family last, in case the file is cut", () => {
    const page = built();
    const at = ["Opening the family tree…", "theApp()", "<!--ANCESTREE-COPY-->"].map((part) =>
      page.indexOf(part),
    );

    expect(at.every((each) => each > 0)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
  });
});
