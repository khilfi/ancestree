import { EyeIcon } from "lucide-react";
import { useState } from "react";
import { Hint } from "@/components/Hint";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { type CopyAbout, madeOn } from "./copy";

/** In a copy's top bar: what copy this is, and About this copy. */
export function CopyBadge({ copy }: { copy: CopyAbout }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Hint label="About this copy">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="flex min-w-0 items-center gap-1 rounded-full border border-warning-border bg-warning-soft px-2 py-0.5 text-xs text-warning-soft-foreground hover:bg-warning-tint max-md:rounded-lg"
        >
          {/* Not on the smallest phones: the date, whole, matters more there. */}
          <EyeIcon className="size-3.5 shrink-0 max-[380px]:hidden" aria-hidden />
          <span className="truncate max-md:hidden">
            {copy.title ? `${copy.title} · ` : ""}
            view-only, {madeOn(copy, "short")}
          </span>
          {/* On a phone, on two lines: whose it is, and how old. The rest is in About this copy. */}
          <span className="flex min-w-0 flex-col text-left leading-tight md:hidden">
            <span className="truncate">{copy.title || "View-only"}</span>
            <span className="truncate text-muted-foreground">{madeOn(copy, "short")}</span>
          </span>
        </button>
      </Hint>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>About this copy</DialogTitle>
            <DialogDescription>
              {copy.title ? `${copy.title}: a` : "A"} view-only copy of AncesTree, made on{" "}
              {madeOn(copy, "long")}, with {copy.people} people.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2 text-sm text-foreground">
            <p>
              Look around as you like: nothing you do here changes the family's record. What you
              choose, such as who you are (<strong>Me</strong>), the colours or the language of
              kinship words, stays in this browser.
            </p>
            <p>
              To see how any two people are related, open someone, click <strong>More</strong> under
              their name, and choose <strong>Find relationship</strong>.
            </p>
            {copy.hidden_living && (
              <p>
                Living people's day and month of birth, their places, notes and life stories are
                left out of this copy.
              </p>
            )}
            <p>
              The copy never connects to the internet. It doesn't update itself either: for a newer
              one, ask for a new copy.
            </p>
            <p>
              To add someone or correct something, use{" "}
              {/* The bar's own Export, where it has room for it (AppLayout); in More elsewhere. */}
              <strong>
                <span className="min-[1760px]:hidden">More</span>
                <span className="hidden min-[1760px]:inline">Export</span> → Import template
              </strong>
              : fill it in with Excel and send it back to whoever gave you this copy.
            </p>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
