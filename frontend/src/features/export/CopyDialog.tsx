import { LockIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { downloadExport, useMakeExport } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { fileSize } from "@/lib/files";
import { ACTION_MS, showError } from "@/lib/notify";

const SHORTEST_PASSWORD = 10; // a copy can be tried offline, guess after guess

/**
 * Export → View-only copy: the app with the family inside, as one .html file to
 * give to relatives. It opens in a browser, needs nothing installed, and changes nothing.
 * Its Export offers the tree's picture and the import template.
 */
export function CopyDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [title, setTitle] = useState("");
  const [hideLiving, setHideLiving] = useState(false);
  const [locked, setLocked] = useState(false);
  const [password, setPassword] = useState("");
  const make = useMakeExport();
  const passwordProblem =
    locked && password.length < SHORTEST_PASSWORD
      ? `At least ${SHORTEST_PASSWORD} characters.`
      : null;

  function makeCopy() {
    make.mutate(
      {
        format: "copy",
        title: title.trim(),
        hide_living: hideLiving,
        password: locked ? password : null,
        archive: false, // the full archive is a backup's, never a copy's
        addresses: false, // the copy's GEDCOM and spreadsheet: addresses only in its pages
      },
      {
        onSuccess: (file) => {
          const then =
            "Send it as a file. It opens on a computer or an Android phone, not on an iPhone or iPad.";
          downloadExport(file.name, then).then((noted) => {
            if (noted) return; // where it went, said in Downloads' note
            toast.success(`Saved ${file.name} (${fileSize(file.size)}).`, {
              description: `A copy stays in ${file.folder}. ${then}`,
              duration: ACTION_MS,
            });
          });
          setPassword("");
          onOpenChange(false);
        },
        onError: showError,
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !make.isPending && onOpenChange(next)}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Make a view-only copy</DialogTitle>
          <DialogDescription>
            The whole app with your family inside, as one file for relatives. It opens in the
            browser of a computer or an Android phone, with nothing to install, and nothing in it
            can be changed. iPhones and iPads can't open it.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-5 text-sm">
          <div className="space-y-1.5">
            <Label htmlFor="copy-title">Title (optional)</Label>
            <Input
              id="copy-title"
              value={title}
              maxLength={60}
              placeholder="e.g. Keluarga Contoh"
              onChange={(event) => setTitle(event.target.value)}
            />
            <p className="text-xs text-faint">
              {locked
                ? "Shown at the top of the copy. A locked copy's file name leaves it out."
                : "Shown at the top of the copy, and in its file name."}
            </p>
          </div>

          <fieldset className="space-y-2">
            <legend className="mb-1.5 font-medium">Living people</legend>
            <RadioGroup
              value={hideLiving ? "hide" : "show"}
              onValueChange={(value) => setHideLiving(value === "hide")}
              className="gap-2"
            >
              <div className="flex items-start gap-2">
                <RadioGroupItem value="show" id="copy-show" className="mt-0.5" />
                <Label htmlFor="copy-show" className="font-normal">
                  Show everything, for close family
                </Label>
              </div>
              <div className="flex items-start gap-2">
                <RadioGroupItem value="hide" id="copy-hide" className="mt-0.5" />
                <Label htmlFor="copy-hide" className="block font-normal">
                  Hide their details: day and month of birth, places, notes and life stories.
                  <span className="block text-xs text-faint">
                    Their names, photos, birth years and links stay. For copies that go beyond close
                    family.
                  </span>
                </Label>
              </div>
            </RadioGroup>
          </fieldset>

          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Checkbox
                id="copy-lock"
                checked={locked}
                onCheckedChange={(checked) => setLocked(checked === true)}
              />
              <Label htmlFor="copy-lock" className="font-normal">
                <LockIcon className="size-3.5" aria-hidden />
                Lock the copy with a password
              </Label>
            </div>
            {locked && (
              <div className="space-y-1 pl-6">
                <Input
                  type="password"
                  aria-label="The copy's password"
                  autoComplete="new-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
                <p className={passwordProblem ? "text-xs text-warning" : "text-xs text-faint"}>
                  {passwordProblem ??
                    "Tell them the password another way, e.g. by phone. It can't be recovered: if it's forgotten, make a new copy."}
                </p>
              </div>
            )}
          </div>

          <p className="rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
            A copy shows the family as it is today. Once it's sent it can't be changed or taken
            back: to update someone, send them a new one.
          </p>
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={make.isPending}>
            Cancel
          </Button>
          <Button onClick={makeCopy} disabled={make.isPending || passwordProblem !== null}>
            {make.isPending ? "Making the copy…" : "Make the copy"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
