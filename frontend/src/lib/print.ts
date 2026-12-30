import { toast } from "sonner";

/** Print's window, for what's on the page. On a Mac the app's window has to open it for the
 *  page, and answers whether it did: where it refuses, that's said, as nothing else would show
 *  that Print had been clicked. Everywhere else the browser opens it, and has no answer. */
export async function printPage(): Promise<void> {
  try {
    await (window.print() as unknown);
  } catch {
    toast.error("The print window couldn't be opened on this computer.");
  }
}
