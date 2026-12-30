// @vitest-environment jsdom
import { toast } from "sonner";
import { afterEach, expect, it, vi } from "vitest";
import { printPage } from "./print";

const raise = vi.spyOn(toast, "error").mockReturnValue(0);

afterEach(() => {
  vi.unstubAllGlobals();
  raise.mockClear();
});

it("says when the window around the page won't print, as on a Mac", async () => {
  // Tauri's own window.print on a Mac: a question to the shell, which may not be allowed.
  const print = vi.fn(() => Promise.reject("webview.print not allowed"));
  vi.stubGlobal("print", print);
  await printPage();
  expect(print).toHaveBeenCalledOnce();
  expect(raise).toHaveBeenCalledWith("The print window couldn't be opened on this computer.");
});

it("says nothing where the browser prints", async () => {
  vi.stubGlobal("print", vi.fn());
  await printPage();
  expect(raise).not.toHaveBeenCalled();
});
