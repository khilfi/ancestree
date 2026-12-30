import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** The licences of the packages in the pages, each of which asks to go along with its code: a
 *  file beside the pages in the app, and inside the page of a view-only copy. */
const LICENCES = "licences.md";
/** Where a copy's page takes the family (backend/src/ancestree/exchange/copies.py, MARKER). */
const FAMILY = "<!--ANCESTREE-COPY-->";

/**
 * A view-only copy's app is one HTML file: pages opened straight from
 * the disk can't load scripts or styles beside them, so both go inside the page. The app goes
 * after the words the page opens with, which then show while a phone reads 3 MB of it; and before
 * the family, so a file that didn't arrive whole still has the app, to say so.
 */
function oneFile(): Plugin {
  return {
    name: "ancestree-copy-one-file",
    apply: "build",
    enforce: "post",
    generateBundle: {
      // Last: Vite finishes the chunks in this hook too (e.g. filling in __VITE_PRELOAD__).
      order: "post",
      handler(_, bundle) {
        const page = Object.values(bundle).find(
          (item) => item.type === "asset" && item.fileName.endsWith(".html"),
        );
        if (page?.type !== "asset") return;
        let html = String(page.source);
        for (const [name, item] of Object.entries(bundle)) {
          const file = name.split("/").pop() ?? name;
          if (item.type === "chunk") {
            // "</script" or "<!--" in the code would end or confuse the script element.
            const code = item.code
              .replaceAll("</script", "<\\/script")
              .replaceAll("<!--", "<\\!--");
            html = html
              .replace(
                new RegExp(`<script type="module"[^>]*src="[^"]*${file}"[^>]*></script>`),
                "",
              )
              .replace(FAMILY, () => `<script type="module">${code}</script>\n    ${FAMILY}`);
            delete bundle[name];
          } else if (name.endsWith(".css")) {
            const css = String(item.source).replaceAll("</style", "<\\/style");
            html = html.replace(
              new RegExp(`<link rel="stylesheet"[^>]*href="[^"]*${file}"[^>]*>`),
              () => `<style>${css}</style>`,
            );
            delete bundle[name];
          } else if (name === LICENCES) {
            // Words for whoever opens the file's source: a script of this kind is never run.
            const words = String(item.source).replaceAll("</script", "<\\/script");
            html = html.replace(
              "</body>",
              () => `<script type="text/plain" id="licences">\n${words}</script>\n  </body>`,
            );
            delete bundle[name];
          }
        }
        if (html.includes("__VITE_PRELOAD__")) {
          this.error("The copy's app still has Vite's preload placeholders in it");
        }
        if (html.indexOf('<script type="module">') < html.indexOf('<div id="root">')) {
          this.error("The copy's app isn't after the words its page opens with");
        }
        page.source = html;
      },
    },
  };
}

/**
 * The user guide's folder: `public/` here, and the root of the public repository, where
 * the publish puts `GUIDE.md` and `guide/` and from where its Release workflow builds the app.
 * The app reads the guide from there as it is, so the app and GitHub show one file.
 */
function guideFolder(): string {
  const folder = [new URL("../public/", import.meta.url), new URL("../", import.meta.url)]
    .map((url) => fileURLToPath(url))
    .find((each) => existsSync(join(each, "GUIDE.md")));
  if (!folder) throw new Error("GUIDE.md isn't in public/ or beside frontend/");
  return folder;
}

export default defineConfig(({ mode }) => {
  const viewer = mode === "viewer";
  const guide = guideFolder();
  return {
    plugins: [react(), tailwindcss(), ...(viewer ? [oneFile()] : [])],
    resolve: {
      alias: { "@": fileURLToPath(new URL("./src", import.meta.url)), "@guide": guide },
    },
    // Local only: listen on 127.0.0.1 and forward /api to the backend.
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: { "/api": "http://127.0.0.1:8000" },
      fs: { allow: [".", guide] }, // the guide, outside frontend/
    },
    preview: { host: "127.0.0.1" },
    build: viewer
      ? {
          // The copy's app (pnpm build:viewer): one file, everything inside, fonts included.
          outDir: "dist-viewer",
          emptyOutDir: true,
          assetsInlineLimit: () => true,
          cssCodeSplit: false,
          modulePreload: false,
          chunkSizeWarningLimit: 4000,
          license: { fileName: LICENCES },
          rolldownOptions: {
            input: fileURLToPath(new URL("./viewer.html", import.meta.url)),
            output: { codeSplitting: false },
          },
        }
      : // The story editor (MDXEditor, ~590 kB) is its own chunk, loaded when a story is first
        // opened; so is MapLibre, about 1 MB, when the map is first drawn from its packs;
        // and Mermaid, in its own chunks, when the guide first shows a diagram.
        { chunkSizeWarningLimit: 1100, license: { fileName: LICENCES } },
    test: {
      environment: "node",
      // With the journeys' own, such as what their pages may reach.
      include: ["src/**/*.test.{ts,tsx}", "journeys/**/*.test.ts"],
      // Room for a computer busy with other work: these tests check what's shown, with the
      // engine's answers made up, never how fast (0.8.7).
      testTimeout: 15_000,
    },
  };
});
