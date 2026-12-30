import { CheckIcon, ChevronDownIcon, PlusIcon, SettingsIcon, SparklesIcon } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router";
import {
  type DesktopFamily,
  useAddExample,
  useAddFamily,
  useAddFamilyFromBackup,
  useFamilies,
  useOpenFamily,
} from "@/api/desktop";
import { ApiError } from "@/api/errors";
import { Hint } from "@/components/Hint";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAskFirst } from "@/features/person/useDiscardGuard";
import { ago } from "@/lib/ago";
import { showError } from "@/lib/notify";

const PLACES: Record<DesktopFamily["role"], string> = {
  keeper: "You keep its family folder",
  member: "From its keeper's family folder",
  waiting: "Waiting to be let in to its family folder",
  removed: "Removed from its family folder: nothing new arrives",
  "": "On this computer only",
};

/** A family's place in its family folder, and when it was last in step with it. */
export function familyPlace(family: DesktopFamily): string {
  if (family.example) return "The example family: made up, to look around in";
  const place = PLACES[family.role] ?? PLACES[""];
  // A computer waiting or removed has its rounds go through too: that isn't being in step.
  const takesPart = family.role === "keeper" || family.role === "member";
  return takesPart && family.in_step ? `${place} · in step ${ago(family.in_step)}` : place;
}

/** While AncesTree starts again on another family: the shell shows its loading page soon. */
export function Opening({ name }: { name: string }) {
  return (
    <div
      role="status"
      className="fixed inset-0 z-50 grid place-items-center bg-background/90 text-foreground backdrop-blur-sm"
    >
      <p className="text-lg">Opening {name}…</p>
    </div>
  );
}

/** Open another family (0.4.0): the open one keeps in step a last time, then AncesTree starts
 *  again on the other's folders. */
export function useOpenAnother() {
  const open = useOpenFamily();
  const [opening, setOpening] = useState<string | null>(null);
  const choose = (family: { id: string; name: string }) => {
    setOpening(family.name);
    open.mutate(family.id, {
      onError: (error) => {
        setOpening(null);
        showError(error);
      },
    });
  };
  return { choose, opening };
}

/** The example family: added as a family of its own, if it isn't here yet, then
 *  opened. AncesTree starts again on it, and it fills itself as it first opens. */
export function useLookAround() {
  const add = useAddExample();
  const another = useOpenAnother();
  const look = () =>
    add.mutate(undefined, {
      onError: showError,
      onSuccess: (listed) => {
        const family = listed?.families.find((found) => found.id === listed.added);
        if (family) another.choose(family);
      },
    });
  return { look, busy: add.isPending || another.opening !== null, opening: another.opening };
}

/** A new family on this computer, empty or from a backup, then opened (0.4.0); or the example
 *  family. */
export function AddFamilyDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const add = useAddFamily();
  const fromBackup = useAddFamilyFromBackup();
  const another = useOpenAnother();
  const around = useLookAround();
  const example = useFamilies().data?.families.find((family) => family.example);
  const [name, setName] = useState("");
  // A backup locked with a password, waiting for it (0.4.0).
  const [locked, setLocked] = useState<File | null>(null);
  const [password, setPassword] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const busy = add.isPending || fromBackup.isPending;
  const addFrom = (file: File, password?: string) =>
    fromBackup.mutate(
      { file, password },
      {
        onSuccess: (listed) => {
          setLocked(null);
          setPassword("");
          opened(listed);
        },
        onError: (error) => {
          if (error instanceof ApiError && error.code === "locked_backup") setLocked(file);
          else showError(error);
        },
      },
    );
  const opened = (listed: { added?: string; families: DesktopFamily[] } | null) => {
    const family = listed?.families.find((found) => found.id === listed.added);
    if (family) another.choose(family);
  };
  return (
    <>
      <AlertDialog open={open} onOpenChange={(open) => !open && onClose()}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Add a family</AlertDialogTitle>
            <AlertDialogDescription>
              Each family is kept apart, with its own database, photos, backups and family folder:
              nothing of one ever shows in another. Switch between them from the family's name at
              the top.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              add.mutate(name, { onError: showError, onSuccess: opened });
            }}
          >
            <Label htmlFor="family-name">Its name, as this computer shows it</Label>
            <Input
              id="family-name"
              placeholder="e.g. Mother's side"
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={60}
              required
            />
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button type="submit" disabled={busy || !name.trim()}>
                {add.isPending ? "Adding…" : "Add and open it"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => input.current?.click()}
              >
                {fromBackup.isPending ? "Reading it…" : "Add one from a backup…"}
              </Button>
            </div>
          </form>
          <input
            ref={input}
            type="file"
            accept=".zip,.locked,application/zip"
            className="hidden"
            aria-label="A backup to add as a family"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) addFrom(file);
            }}
          />
          <div className="space-y-2 border-t border-border pt-3 text-sm text-muted-foreground">
            <p>
              Or <strong>the example family</strong>, Keluarga Contoh: made-up people with
              portraits, life stories and places, to see what AncesTree can do. A family of its own,
              never mixed with yours.
            </p>
            <Button variant="outline" disabled={busy || around.busy} onClick={around.look}>
              <SparklesIcon />
              {example ? "Open the example family" : "The example family"}
            </Button>
          </div>
          {locked && (
            <form
              className="space-y-2"
              onSubmit={(event) => {
                event.preventDefault();
                addFrom(locked, password);
              }}
            >
              <Label htmlFor="backup-password">
                That backup is locked: the password it was locked with
              </Label>
              <div className="flex gap-2">
                <Input
                  id="backup-password"
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="off"
                  autoFocus
                />
                <Button type="submit" disabled={!password || busy}>
                  Open it
                </Button>
              </div>
            </form>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      {(another.opening ?? around.opening) && (
        <Opening name={another.opening ?? around.opening ?? ""} />
      )}
    </>
  );
}

/**
 * While the example family is open: a word that it's made up, and the way back to the
 * family of your own.
 */
export function ExampleBar() {
  const families = useFamilies().data;
  const another = useOpenAnother();
  const open = families?.families.find((family) => family.open);
  if (!open?.example) return null;
  const yours = families?.families.find((family) => !family.example);
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-warning-border bg-warning-soft px-3 py-1.5 text-sm text-warning-soft-foreground md:px-4"
    >
      <SparklesIcon className="size-4" aria-hidden />
      <span>
        This is <strong>the example family</strong>, Keluarga Contoh: its people are made up, to
        look around in. Change anything you like.
      </span>
      {yours && (
        <Button size="sm" variant="outline" onClick={() => another.choose(yours)}>
          Back to {yours.name}
        </Button>
      )}
      {another.opening && <Opening name={another.opening} />}
    </div>
  );
}

/**
 * The family's name at the top, in the desktop app (0.4.0, D44): the families on this computer,
 * each kept apart, to open one; Add a family; and Settings → You and your family → Families.
 * Nothing in a browser or a copy, which hold one family.
 */
export function FamilyMenu() {
  const families = useFamilies().data;
  const another = useOpenAnother();
  const asking = useAskFirst(); // a form on the page may have changes not saved yet
  const [adding, setAdding] = useState(false);
  if (!families) return null;
  const current = families.families.find((family) => family.open);
  // Its whole name in its hint, as a name cut short gives it.
  const hint = current
    ? `${current.name} · Families on this computer`
    : "Families on this computer";
  return (
    <>
      <DropdownMenu>
        <Hint label={hint}>
          <DropdownMenuTrigger asChild>
            <Button
              variant="ghost"
              size="sm"
              // The last to give way: its name shortened, where the top bar is short of room.
              className="max-w-48 min-w-0 shrink gap-1 px-2 text-foreground"
              data-family-menu
              aria-label={`Family: ${current?.name ?? ""}. Families on this computer`}
            >
              <span className="truncate">{current?.name}</span>
              <ChevronDownIcon />
            </Button>
          </DropdownMenuTrigger>
        </Hint>
        <DropdownMenuContent align="start" className="w-96 max-w-[calc(100vw-2rem)]">
          <DropdownMenuLabel>Families on this computer</DropdownMenuLabel>
          {families.families.map((family) => (
            <DropdownMenuItem
              key={family.id}
              disabled={family.open}
              onSelect={() => asking.first(() => another.choose(family))}
              // The open one has nothing to choose, but is read: ticked, never greyed.
              className="items-start data-disabled:opacity-100"
            >
              {family.open ? (
                <CheckIcon className="mt-0.5" />
              ) : (
                <span className="size-4 shrink-0" />
              )}
              <span className="min-w-0">
                <span className="block truncate">{family.name}</span>
                <span className="block text-xs text-faint">{familyPlace(family)}</span>
              </span>
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
          {!families.single && (
            <DropdownMenuItem onSelect={() => asking.first(() => setAdding(true))}>
              <PlusIcon />
              Add a family…
            </DropdownMenuItem>
          )}
          <DropdownMenuItem asChild>
            <Link to="/settings/family#families">
              <SettingsIcon />
              Manage families…
            </Link>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <AddFamilyDialog open={adding} onClose={() => setAdding(false)} />
      {asking.question}
      {another.opening && <Opening name={another.opening} />}
    </>
  );
}
