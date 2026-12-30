import { useState } from "react";
import { Link, useLocation } from "react-router";
import { useDesktopUpdate } from "@/api/desktop";
import {
  nothingNewReaches,
  sendsToTheKeeper,
  sendsWords,
  stillToArrive,
  useFamilyFolder,
  useFreshWhenReceived,
  useSyncNow,
} from "@/api/familyFolder";
import { useGraph } from "@/api/queries";
import type { FamilyFolderStatus } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Opening, useLookAround } from "@/features/families/FamilyMenu";
import { showError } from "@/lib/notify";

const NOT_NOW = "ancestree.family-folder.not-now";

function saidNotNow(): boolean {
  try {
    return localStorage.getItem(NOT_NOW) === "yes";
  } catch {
    return false;
  }
}

/** What a relative's computer says about its family. */
function onARelatives(status: FamilyFolderStatus): string {
  const family = status.family || "This family";
  if (status.broken) {
    return `${status.family || "The family"} isn't keeping in step on this computer, and can't be changed here. To see why, and what to do:`;
  }
  if (status.role === "waiting") return "Waiting for the family's keeper to let this computer in.";
  if (status.role === "removed") {
    return `This computer was removed from ${status.family || "the family"}: nothing new reaches it, and the family can't be changed here.`;
  }
  if (stillToArrive(status)) {
    const once = sendsWords(status) ? "" : " It can be changed here once it has arrived.";
    return `The family is on its way here, from its keeper.${once}`;
  }
  if (nothingNewReaches(status)) {
    return `Nothing new reaches ${status.family || "the family"} on this computer. To see why, and what to do:`;
  }
  const pending = status.pending ?? 0;
  if (sendsWords(status)) {
    if (pending === 0) {
      return `${family} arrives here from its keeper. Only your words about people can be added here: they go to the keeper first.`;
    }
    const whom = pending === 1 ? "1 person" : `${pending} people`;
    return `${family} arrives here from its keeper. Your words about ${whom} wait for them.`;
  }
  if (!sendsToTheKeeper(status)) {
    return `${family} arrives here from its keeper, so it can't be changed on this computer.`;
  }
  const answered = (status.answers ?? []).length > 0 ? " The keeper has answered." : "";
  if (pending === 0) {
    return status.role === "trusted"
      ? `${family} arrives here from its keeper. What you change goes to them, and comes in by itself.${answered}`
      : `${family} arrives here from its keeper. What you change goes to them first.${answered}`;
  }
  const what = pending === 1 ? "1 person or link" : `${pending} people and links`;
  return `${family} arrives here from its keeper. Your changes to ${what} wait for them.${answered}`;
}

/** The family folder's word, across the top. The way to its page ends the sentence, and a button
 *  stays beside it: neither takes a line of its own from the tree in a narrow window. */
function Bar({ children, button }: { children: React.ReactNode; button?: React.ReactNode }) {
  return (
    <div
      role="status"
      className="flex items-center gap-x-3 border-b border-border bg-background px-3 py-1.5 text-sm text-foreground md:px-4"
    >
      <span>
        {children}{" "}
        <Link
          to="/settings/family#family-folder"
          className="whitespace-nowrap text-link hover:underline"
        >
          Family folder
        </Link>
      </span>
      {button}
    </div>
  );
}

/**
 * The family folder's word at the top of the app. On a relative's computer: that the
 * family arrives from its keeper; and either that it can't be changed here, or what of its own
 * waits for the keeper, with Send now. On a new desktop install with no family yet: the
 * first thing it asks, whether to join the family's AncesTree or start one. When a family has
 * just arrived from the folder, or a trusted relative's changes, everything shown is asked for
 * again.
 */
export function FamilyFolderBar() {
  const status = useFamilyFolder().data;
  useFreshWhenReceived(status);
  const desktop = useDesktopUpdate().data; // only the desktop app answers this
  const people = useGraph().data?.people.length;
  const [notNow, setNotNow] = useState(saidNotNow);
  const sync = useSyncNow();
  const around = useLookAround();
  const path = useLocation().pathname;
  if (!status) return null;

  if (status.setup === "keeper" && status.offer_made) {
    // Offered to another computer: nothing changes here until it's answered.
    return (
      <Bar>
        The family is offered to {status.offer_made.name}: it can't be changed here until they
        answer.
      </Bar>
    );
  }

  if (status.setup === "keeper" && status.coming_back) {
    return (
      <Bar>
        The family is on its way back here, from its family folder. Change nothing until it has
        arrived: it takes the place of what's here, which goes to a backup.
      </Bar>
    );
  }

  if (status.setup === "member") {
    const waits = (sendsToTheKeeper(status) || sendsWords(status)) && (status.pending ?? 0) > 0;
    return (
      <Bar
        button={
          waits && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => sync.mutate(undefined, { onError: showError })}
              disabled={sync.isPending}
            >
              {sync.isPending ? "Sending…" : "Send now"}
            </Button>
          )
        }
      >
        {onARelatives(status)}
      </Bar>
    );
  }

  const newInstall = desktop && !status.setup && people === 0;
  // Not over the page Join or start leads to, where they're answering it.
  if (!newInstall || notNow || path === "/settings/family") return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-highlight-border bg-highlight-soft px-3 py-1.5 text-sm text-highlight-soft-foreground md:px-4"
    >
      <span>
        Welcome to AncesTree. Has your family's keeper sent you an invitation? Join with it, or
        start your family's own. Or look around a made-up family first.
      </span>
      <Button size="sm" className="ml-auto" asChild>
        <Link to="/settings/family#family-folder">Join or start</Link>
      </Button>
      <Button size="sm" variant="outline" disabled={around.busy} onClick={around.look}>
        Look around first
      </Button>
      <Button
        size="sm"
        variant="ghost"
        onClick={() => {
          try {
            localStorage.setItem(NOT_NOW, "yes");
          } catch {
            // Only for this visit, then.
          }
          setNotNow(true);
        }}
      >
        Not now
      </Button>
      {around.opening && <Opening name={around.opening} />}
    </div>
  );
}
