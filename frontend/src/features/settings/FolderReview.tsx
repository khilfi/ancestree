import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useBringIn, useFolderReview, useTurnDown } from "@/api/familyFolder";
import { LookAgainError } from "@/api/lookAgain";
import type { FolderChanges, ImportDone } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ACTION_MS, showError } from "@/lib/notify";
import { carriedOut, type Ticks, tickAll, tickedIds } from "./importTicks";
import { count, Group, LeftOut, Question, Review, SecondLook, when } from "./review";

/** "1 person added, 2 changes to details and links, 1 life story brought in": what bringing
 *  a relative's changes in did. */
function brought(done: ImportDone): string {
  const stories = done.stories ?? 0;
  const photos = done.photos ?? 0;
  const tail = [
    stories > 0 && count(stories, "life story", "life stories"),
    photos > 0 && count(photos, "photo"),
  ].filter(Boolean);
  const parts = [
    done.people > 0 && `${count(done.people, "person", "people")} added`,
    done.links > 0 && `${count(done.links, "link")} made`,
    done.changed > 0 && `${count(done.changed, "change")} to details and links`,
    done.removed > 0 && `${count(done.removed, "person", "people")} moved to the Trash`,
    tail.length > 0 && `${tail.join(" and ")} brought in`,
  ].filter(Boolean);
  return parts.join(", ") || "nothing new";
}

/** A review as far as the keeper has got with it. */
interface Begun {
  answers: Record<string, string>;
  ticks: Ticks;
  note: string;
}

/** The reviews not finished, by computer: closed to look someone up in the tree, or read anew as
 *  that computer sends more, one goes on where it was. Kept until it's brought in or turned
 *  down, while AncesTree is open. */
const unfinished = new Map<string, Begun & { proposal: number }>();

function begun({ device, proposal }: FolderChanges): Begun {
  const kept = unfinished.get(device);
  if (!kept) return { answers: {}, ticks: {}, note: "" };
  if (kept.proposal === proposal) return kept;
  // They've sent more since: what you left out stays out, and what you ticked yourself, a clash
  // or someone taken out, may not be what you ticked, so it waits for its tick again.
  const ticks = Object.fromEntries(Object.entries(kept.ticks).filter(([, ticked]) => !ticked));
  return { ...kept, ticks };
}

/**
 * The keeper's review of what a relative's computer sent through the family folder:
 * the review of M19, as it was for a copy to edit. What they changed is compared with
 * the family as your
 * record had it when they made their change, and with the tree now. A clash keeps yours unless
 * you tick theirs, look-alikes are asked about, and anything that takes something out waits for
 * its own tick. What you bring in reaches everyone; what you don't goes from their computer too,
 * and they're told, with your note.
 */
export function FolderReview({
  changes,
  onClose,
}: {
  changes: FolderChanges;
  onClose: () => void;
}) {
  const { device, proposal } = changes;
  const [start] = useState(() => begun(changes));
  const [answers, setAnswers] = useState(start.answers);
  const [ticks, setTicks] = useState(start.ticks);
  const [note, setNote] = useState(start.note);
  useEffect(() => {
    unfinished.set(device, { proposal, answers, ticks, note });
  }, [device, proposal, answers, ticks, note]);
  const review = useFolderReview(changes, answers);
  const bringIn = useBringIn();
  const turnDown = useTurnDown();
  const shown = review.isError ? undefined : review.data;
  const list = shown?.changes ?? [];
  const carried = carriedOut(list, ticks).size;
  const waiting = list.filter((change) => change.clash || change.removes);
  const busy = bringIn.isPending || turnDown.isPending;

  function finished() {
    unfinished.delete(device);
    onClose();
  }

  function bring() {
    bringIn.mutate(
      {
        changes,
        shown: list,
        body: {
          proposal: changes.proposal,
          answers,
          chosen: [...tickedIds(list, ticks)],
          note,
          sending: shown?.sending ?? "",
        },
      },
      {
        onSuccess: (done) => {
          toast.success(`Brought in from ${changes.name}: ${brought(done)}.`, {
            description: done.left_out
              ? `${count(done.left_out, "thing was", "things were")} left out: ${changes.name} hears which.`
              : "It reaches every computer in the family. Take back, under Settings → Import, undoes it.",
            duration: ACTION_MS,
          });
          finished();
        },
        onError: (error) => {
          if (error instanceof LookAgainError) setTicks((now) => error.without(now));
          showError(error);
        },
      },
    );
  }

  function down() {
    turnDown.mutate(
      { device: changes.device, proposal: changes.proposal, note },
      {
        onSuccess: () => {
          toast.success(`None of it was taken: ${changes.name} hears so.`, {
            duration: ACTION_MS,
          });
          finished();
        },
        onError: showError,
      },
    );
  }

  return (
    <div className="space-y-3 rounded-lg border border-border bg-background/60 p-4">
      <p className="text-sm">
        From <strong>{changes.name}</strong>
        {changes.email ? ` (${changes.email})` : ""}, sent {when(changes.sent_at)}.
        {changes.words_only &&
          " A viewer's computer: only what they say about people is taken from it."}
      </p>
      {review.isError ? (
        <>
          <p role="alert" className="text-sm text-destructive">
            {review.error.message}
          </p>
          <div className="max-w-xl space-y-1">
            <Label htmlFor={`note-${changes.device}`}>A note for {changes.name}, if you like</Label>
            <Textarea
              id={`note-${changes.device}`}
              rows={2}
              maxLength={2000}
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" onClick={down} disabled={busy}>
              {turnDown.isPending ? "Turning down…" : "Take none"}
            </Button>
            <Button variant="ghost" onClick={onClose} disabled={busy}>
              Not now
            </Button>
          </div>
        </>
      ) : !shown ? (
        <p className="text-sm text-faint">Comparing what they sent with your tree…</p>
      ) : (
        <>
          <p className="text-sm">
            {list.length === 0 ? (
              "Nothing new: everything they changed is in your tree already."
            ) : (
              <>
                <strong>{count(list.length, "change")}</strong> to review, {carried} ticked.
              </>
            )}
          </p>
          <Group title="To check" items={shown.questions.length} open tone="attention">
            <ul className="divide-y divide-border">
              {shown.questions.map((question) => (
                <Question
                  key={question.id}
                  question={question}
                  onAnswer={(option) => setAnswers((now) => ({ ...now, [question.id]: option }))}
                />
              ))}
            </ul>
          </Group>
          {list.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Button variant="outline" size="sm" onClick={() => setTicks(tickAll(list, true))}>
                Tick all
              </Button>
              <Button variant="outline" size="sm" onClick={() => setTicks(tickAll(list, false))}>
                Untick all
              </Button>
              {waiting.length > 0 && (
                <span className="text-xs text-faint">
                  Tick all leaves what takes something out, and the clashes, to their own ticks.
                </span>
              )}
            </div>
          )}
          <Review changes={list} ticks={ticks} source="computer" onTicks={setTicks} />
          <LeftOut items={shown.left_out} />
          <SecondLook items={shown.second_look} />
          <div className="max-w-xl space-y-1">
            <Label htmlFor={`note-${changes.device}`}>
              A note for {changes.name}, if you like: it goes with what isn't taken
            </Label>
            <Textarea
              id={`note-${changes.device}`}
              rows={2}
              maxLength={2000}
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={bring} disabled={carried === 0 || review.isFetching || busy}>
              {bringIn.isPending ? "Bringing in…" : `Bring in ${count(carried, "change")}`}
            </Button>
            <Button variant="outline" onClick={down} disabled={busy}>
              {turnDown.isPending ? "Turning down…" : "Take none"}
            </Button>
            <Button variant="ghost" onClick={onClose} disabled={busy}>
              Not now
            </Button>
            {review.isFetching && <span className="text-sm text-faint">Checking your answer…</span>}
          </div>
          <p className="text-xs text-faint">
            A backup is made first. The people, details and links are then one step for Undo; Take
            back, under Settings → Import, undoes all of it, life stories and photos too. What you
            bring in reaches every computer in the family.
          </p>
        </>
      )}
    </div>
  );
}
