import { useLayoutEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { useMergePeople, useMergePreview, useSearchPeople } from "@/api/queries";
import type { MergePreview, PersonDetail } from "@/api/types";
import { Failed } from "@/components/Failed";
import { PersonAvatar } from "@/components/PersonAvatar";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ACTION_MS, showError } from "@/lib/notify";
import { lifeYears } from "@/lib/people";
import { useDebounced } from "@/lib/useDebounced";

const OUTCOMES: Record<MergePreview["links"][number]["outcome"], string> = {
  moved: "moves across",
  already: "is there already",
  between: "goes: it joined the two of them",
  left_out: "stays with them, in the Trash",
};

function Files({ preview }: { preview: MergePreview }) {
  const notes = [
    preview.photo === "taken" && `${preview.keep_name} takes their photo.`,
    preview.photo === "kept" && `${preview.keep_name}'s photo stays; theirs goes with them.`,
    preview.story === "taken" && `${preview.keep_name} takes their life story.`,
    preview.story === "both" &&
      `${preview.keep_name}'s life story stays; theirs goes with them, to copy from before the Trash empties.`,
  ].filter(Boolean);
  if (notes.length === 0) return null;
  return (
    <ul className="list-disc space-y-0.5 pl-5 text-sm text-muted-foreground">
      {notes.map((note) => (
        <li key={String(note)}>{note}</li>
      ))}
    </ul>
  );
}

function Preview({ preview }: { preview: MergePreview }) {
  return (
    <div className="space-y-3 text-sm">
      {preview.details.length > 0 && (
        <div className="space-y-1">
          <h3 className="font-medium">Details</h3>
          <ul className="space-y-0.5">
            {preview.details.map((detail) => (
              <li key={detail.label}>
                <span className="text-faint">{detail.label}: </span>
                {detail.taken ? (
                  <>
                    <strong>{detail.other}</strong> <span className="text-faint">(theirs)</span>
                  </>
                ) : (
                  <>
                    {detail.keep}
                    {detail.keep !== detail.other && (
                      <span className="text-faint"> stays; theirs was {detail.other}</span>
                    )}
                  </>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {preview.links.length > 0 && (
        <div className="space-y-1">
          <h3 className="font-medium">Their links</h3>
          <ul className="space-y-0.5">
            {preview.links.map((item) => (
              <li key={item.description}>
                {item.description}{" "}
                <span className={item.outcome === "left_out" ? "text-warning" : "text-faint"}>
                  {OUTCOMES[item.outcome]}
                  {item.why ? `: ${item.why}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Files preview={preview} />
    </div>
  );
}

/**
 * Same person as…, merging: someone entered twice made one with this person.
 * Where this person has nothing, they take the other's detail, photo and story; the other's
 * links move across through the app's rules; the other then goes to the Trash. One step for
 * Undo, photos and stories too, and the Trash keeps the other 30 days. `other`: the one
 * already chosen, from a warning or What's missing.
 */
export function MergeDialog({
  person,
  other: chosen = null,
  open,
  onOpenChange,
}: {
  person: PersonDetail;
  other?: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [text, setText] = useState("");
  const [other, setOther] = useState<string | null>(chosen);
  const results = useSearchPeople(useDebounced(text.trim(), 150));
  const preview = useMergePreview(person.id, other);
  const merge = useMergePeople();
  const [params, setParams] = useSearchParams();
  const here = useRef(false); // closed while they're made one, nothing here goes anywhere
  useLayoutEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  const people = (results.data ?? []).filter((p) => !p.placeholder && p.id !== person.id);

  function close(next: boolean) {
    if (!next) {
      setText("");
      setOther(null);
    }
    onOpenChange(next);
  }

  function run() {
    if (!other || !preview.data) return;
    const name = preview.data.other_name;
    merge.mutate(
      { keep: person.id, other },
      {
        onSuccess: () => {
          toast.success(`${name} and ${person.full_name} are one person now.`, {
            description:
              "Undo puts them back as two, photos and stories too, and the Trash keeps the other for 30 days.",
            duration: ACTION_MS,
          });
          if (!here.current) return;
          // The one gone was open, as after the warning on adding them: the one kept is now.
          if (params.get("person") === other) {
            setParams(
              (now) => {
                const next = new URLSearchParams(now);
                next.set("person", person.id);
                return next;
              },
              { replace: true },
            );
          }
          close(false);
        },
        onError: showError,
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Is {person.full_name} in the tree twice?</DialogTitle>
          <DialogDescription>
            Two records of one person become one, as when two relatives each added them.{" "}
            {person.full_name} keeps everything they have, and takes the other's details, photo and
            life story where they have none; the other's links move across, and the other goes to
            the Trash. Undo takes all of it back.
          </DialogDescription>
        </DialogHeader>
        {other === null ? (
          <>
            <Input
              aria-label="Search for the same person"
              placeholder="Who's the same person? Type their name…"
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
            <ul className="max-h-72 space-y-0.5 overflow-y-auto" aria-label="People">
              {people.map((found) => (
                <li key={found.id}>
                  <button
                    type="button"
                    onClick={() => setOther(found.id)}
                    className="flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left hover:bg-muted"
                  >
                    <PersonAvatar person={found} size="sm" />
                    <span className="min-w-0 flex-1 truncate">
                      {found.full_name}
                      {found.nickname && <span className="text-faint"> “{found.nickname}”</span>}
                    </span>
                    <span className="text-xs text-faint">{lifeYears(found)}</span>
                  </button>
                </li>
              ))}
              {text.trim() && results.isFetched && people.length === 0 && (
                <li className="px-2 py-1.5 text-sm text-faint">No one else by that name.</li>
              )}
            </ul>
          </>
        ) : preview.isError ? (
          <Failed
            error={preview.error}
            onRetry={() => void preview.refetch()}
            className="text-sm text-destructive"
          />
        ) : !preview.data ? (
          <p className="text-sm text-faint">Working out what would change…</p>
        ) : (
          <Preview preview={preview.data} />
        )}
        <DialogFooter>
          {other !== null && (
            <Button variant="ghost" onClick={() => setOther(null)} disabled={merge.isPending}>
              Choose someone else
            </Button>
          )}
          <Button onClick={run} disabled={other === null || !preview.data || merge.isPending}>
            {merge.isPending ? "Making them one…" : "Make them one person"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
