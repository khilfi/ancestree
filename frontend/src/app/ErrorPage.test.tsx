// @vitest-environment jsdom
/** What's shown instead of a page: an address AncesTree hasn't got isn't a page that broke. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";
import { expect, it, vi } from "vitest";
import { until } from "@/viewer/looking";
import { ErrorPage } from "./ErrorPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function Broken(): never {
  throw new Error("something of the page's own");
}

it("says an address isn't one of AncesTree's, not that the page stopped working", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const routes = [
    {
      path: "/",
      errorElement: <ErrorPage />,
      children: [
        { path: "tree", element: <p>The tree itself</p> },
        { path: "broken", element: <Broken /> },
      ],
    },
  ];
  const router = createMemoryRouter(routes, { initialEntries: ["/nowhere"] });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<RouterProvider router={router} />));

  await until("There's no page here");
  expect(document.body.textContent).not.toContain("stopped working");
  expect(document.body.textContent).not.toContain("404");
  const back = [...document.querySelectorAll("button")].find((each) =>
    each.textContent?.includes("Back to the tree"),
  );
  await act(async () => back?.click());
  await until("The tree itself");

  await act(async () => void router.navigate("/broken"));
  await until("This page stopped working");
  expect(document.body.textContent).toContain("something of the page's own");
  act(() => root.unmount());
  vi.restoreAllMocks();
});
