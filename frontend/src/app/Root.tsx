import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type CSSProperties, StrictMode } from "react";
import { type createBrowserRouter, RouterProvider } from "react-router";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useNotesPlace } from "@/lib/notesBeside";
import { watchNotes } from "@/lib/notesBox";
import { type CopyAbout, CopyProvider } from "./copy";

// The engine is on this computer, and a copy answers itself, so reading and saving never wait for
// the internet: left as it comes, everything asked and saved is held back, with nothing said, from
// when the Wi-Fi drops until it's back. Once it's back, what's on screen is still read again.
const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, retry: 1, networkMode: "always", refetchOnReconnect: true },
    mutations: { networkMode: "always" },
  },
});

/** The notes in the corner, at the bottom right; while someone's panel is open beside a view, at
 *  the foot of the view beside it, clear of the panel, a note narrowed to the view where that's
 *  narrower (D103). Sonner's own rules for a phone-wide window are left as they are. */
export function Notes() {
  const place = useNotesPlace();
  return (
    <Toaster
      ref={watchNotes}
      theme="light"
      position="bottom-right"
      closeButton
      offset={place ? { right: place.right } : undefined}
      style={place ? ({ "--width": `${place.width}px` } as CSSProperties) : undefined}
    />
  );
}

/** Everything around the pages, for the app (main.tsx) and a copy (viewer/main.tsx), which
 *  says what copy it is. */
export function Root({
  router,
  copy = null,
}: {
  router: ReturnType<typeof createBrowserRouter>;
  copy?: CopyAbout | null;
}) {
  return (
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <CopyProvider value={copy}>
          <TooltipProvider>
            <RouterProvider router={router} />
            <Notes />
          </TooltipProvider>
        </CopyProvider>
      </QueryClientProvider>
    </StrictMode>
  );
}
