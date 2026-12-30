import {
  CircleCheckIcon,
  ClockIcon,
  CloudOffIcon,
  RefreshCwIcon,
  TriangleAlertIcon,
} from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router";
import {
  holdsTheFamily,
  sendsWords,
  stillToArrive,
  useFamilyFolder,
  useSyncNow,
  waitingIn,
} from "@/api/familyFolder";
import type { FamilyFolderStatus } from "@/api/types";
import { Hint } from "@/components/Hint";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ago, daysApart, otherYear } from "@/lib/ago";
import { showError } from "@/lib/notify";
import { cn } from "@/lib/utils";
import { useDatabaseDown } from "./DatabaseWarning";

const DAY = 86_400_000;
// The window back after this long away: a round at once, rather than within the minute.
const AWAY = 2 * 60_000;

type Tone = "good" | "wait" | "busy" | "warn";

export interface InStep {
  tone: Tone;
  text: string; // at the top, short
  why: string; // in its window: what stands in the way, if anything
}

/** "today at 14:02", "yesterday at 09:15", "Tue 1 Oct at 18:40", or, in another year,
 *  "1 Oct 2025 at 18:40". */
export function at(iso: string, now: number = Date.now()): string {
  const when = new Date(iso);
  const time = when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const days = daysApart(when, new Date(now));
  if (days === 0) return `today at ${time}`;
  if (days === 1) return `yesterday at ${time}`;
  const year = otherYear(when, now);
  const day = when.toLocaleDateString("en-GB", {
    weekday: year ? undefined : "short",
    day: "numeric",
    month: "short",
    year,
  });
  return `${day} at ${time}`;
}

/** How the family stands with its family folder, as the top of the window says it (0.4.0,
 *  D47): in step and when; keeping in step; offline; not in step for a day; or what's in the
 *  way. Null with no family folder. */
export function inStep(
  status: FamilyFolderStatus | undefined,
  now: number = Date.now(),
): InStep | null {
  if (!status?.setup) return null;
  const since = status.last_sync;
  const long = since !== null && since !== undefined && now - new Date(since).getTime() > DAY;
  if (status.broken || status.replaced) {
    return { tone: "warn", text: "Not keeping in step", why: status.problem };
  }
  if (!status.available) {
    return {
      tone: "warn",
      text: "Needs its Google project",
      why: "Give the family's Google project, in Settings → You and your family → Family folder.",
    };
  }
  if (!status.email) {
    return {
      tone: "warn",
      text: "Sign in to Google",
      why: status.problem || "The sign-in to Google has ended: sign in again.",
    };
  }
  if (status.moving) {
    // Not in the account it moves to until it's rebuilt there: not one that's gone.
    return {
      tone: "wait",
      text: "Moving the family folder",
      why: "Rebuild the family folder in its new place: the button is in the family folder's settings.",
    };
  }
  if (status.role === "removed") {
    // Its rounds go through, to hear so: "In step", with a tick, was never true of the family.
    return { tone: "warn", text: "Removed from the family", why: status.problem || REMOVED };
  }
  if (status.syncing) return { tone: "busy", text: "Keeping in step…", why: "" };
  if (status.role === "waiting" && status.through && !long) {
    return {
      tone: "wait",
      text: "Waiting to be let in",
      why:
        status.problem ||
        "Read the code to your family's keeper: it's in the family folder's settings.",
    };
  }
  if ((stillToArrive(status) || status.coming_back) && status.through && !long) {
    const from = status.coming_back ? "its family folder" : "its keeper";
    return {
      tone: "wait",
      text: "On its way here",
      why: status.problem || `The family is on its way here, from ${from}.`,
    };
  }
  if (status.trouble === "files") {
    // Nothing of anyone's was taken out for it; but this computer hasn't all of the family.
    return { tone: "warn", text: "Photos or stories missing here", why: status.problem };
  }
  if (status.trouble === "behind") {
    // Its rounds go through too, but the family's record went on without it.
    return { tone: "warn", text: "Not in step", why: status.problem };
  }
  if (status.through && !long) {
    return {
      tone: "good",
      text: `In step · ${ago(since ?? new Date(now).toISOString(), now)}`,
      why: status.problem,
    };
  }
  if (long && since) {
    return {
      tone: "warn",
      text: `Not in step since ${at(since, now).replace(/ at .*/, "")}`,
      why: status.problem,
    };
  }
  if (status.trouble === "offline") {
    return {
      tone: "warn",
      text: since && holdsTheFamily(status) ? `Offline · in step ${ago(since, now)}` : "Offline",
      why: status.problem,
    };
  }
  if (status.trouble) {
    return {
      tone: "warn",
      text:
        status.trouble === "foreign"
          ? "Family folder to rebuild"
          : status.lost
            ? "Family folder gone"
            : "Not in step",
      why: status.problem,
    };
  }
  if (!since) return { tone: "busy", text: "Not in step yet", why: "" };
  return { tone: "good", text: `In step · ${ago(since, now)}`, why: status.problem };
}

const REMOVED = "This computer was removed from the family: nothing new reaches it.";

const ICONS: Record<Tone, typeof CircleCheckIcon> = {
  good: CircleCheckIcon,
  wait: ClockIcon,
  busy: RefreshCwIcon,
  warn: TriangleAlertIcon,
};

const ROLE_NAMES: Record<string, string> = {
  trusted: "Trusted",
  contributor: "Contributor",
  viewer: "Viewer",
};

/** What waits, said plainly: for the keeper, computers asking and changes to look at; for a
 *  relative, a role the keeper changed, the family offered to it or handed over by it as
 *  the keeper, and its own changes waiting for the keeper. */
export function waits(status: FamilyFolderStatus): string[] {
  const lines: string[] = [];
  const role = status.role_changed?.role;
  if (role) lines.push(`Your keeper changed what this computer may do: now ${ROLE_NAMES[role]}`);
  if (status.offer_here) lines.push(`${status.offer_here.keeper} asks you to keep the family`);
  if (status.handed) lines.push(`You handed the family to ${status.handed.to}`);
  const { asking, changes } = waitingIn(status);
  if (asking) lines.push(`${asking} ${asking === 1 ? "computer asks" : "computers ask"} to join`);
  if (changes)
    lines.push(
      `${changes} ${changes === 1 ? "relative's changes wait" : "relatives' changes wait"} for you`,
    );
  const pending = status.pending ?? 0;
  if (pending) {
    // A viewer's computer sends its words about people alone.
    const what = sendsWords(status)
      ? `Your words about ${pending === 1 ? "1 person" : `${pending} people`}`
      : `Your changes to ${pending === 1 ? "1 person or link" : `${pending} people and links`}`;
    lines.push(
      `${what} wait for the keeper${status.sent_at ? `, sent ${ago(status.sent_at)}` : ""}`,
    );
  }
  return lines;
}

/**
 * The family folder's state at the top of the window (0.4.0, D47), on every computer in a
 * family folder; its window says when the family was last in step, when it arrived or was
 * published, what waits, and has Sync now. Coming back to the window after a while starts a
 * round at once.
 */
export function SyncIndicator() {
  const status = useFamilyFolder().data;
  const sync = useSyncNow();
  const tried = status?.tried;
  const setup = status?.setup;
  useEffect(() => {
    if (!setup) return;
    const back = () => {
      if (document.visibilityState !== "visible") return;
      if (tried && Date.now() - new Date(tried).getTime() < AWAY) return;
      sync.mutate(undefined, { onError: () => {} });
    };
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, [setup, tried, sync]);
  // With the engine or its database not answering, what's here is what was last heard: a tick
  // beside "Can't reach the database" would say what nobody can know.
  const down = useDatabaseDown();
  const state = inStep(status);
  if (!status || !state || down) return null;
  const Icon =
    state.tone === "warn" && status.trouble === "offline" ? CloudOffIcon : ICONS[state.tone];
  const busy = state.tone === "busy" || sync.isPending;
  const keeper = status.setup === "keeper";
  const waiting = waits(status);
  return (
    <Popover>
      <Hint label="The family folder: how the family stands with it">
        <PopoverTrigger asChild>
          <button
            type="button"
            aria-label={`Family folder: ${state.text}`}
            className={cn(
              "flex shrink-0 items-center gap-1.5 rounded-md px-2 py-1 text-xs whitespace-nowrap transition-colors",
              state.tone === "warn"
                ? "bg-warning-soft font-medium text-warning-soft-foreground hover:bg-warning-tint"
                : "text-faint hover:bg-muted hover:text-foreground",
            )}
          >
            <Icon
              className={cn(
                "size-3.5",
                busy && "animate-spin",
                state.tone === "good" && "text-success",
              )}
            />
            <span className="max-xl:sr-only">
              {sync.isPending ? "Keeping in step…" : state.text}
            </span>
          </button>
        </PopoverTrigger>
      </Hint>
      <PopoverContent
        align="start"
        aria-label="The family folder"
        className="w-80 gap-3 p-4 text-sm"
      >
        <div className="space-y-1">
          <p className="font-medium">{status.family || "The family"}'s family folder</p>
          <p className="text-muted-foreground">
            {status.last_sync
              ? `${holdsTheFamily(status) ? "Last in step" : "Last looked"} ${at(status.last_sync)}.`
              : "Not in step yet."}{" "}
            {keeper
              ? status.published
                ? `Your last change went out ${at(status.published)}.`
                : ""
              : status.received
                ? `The family last arrived ${at(status.received)}.`
                : ""}
          </p>
        </div>
        {state.why && (
          <p
            className={cn(
              state.tone === "warn" ? "font-medium text-warning" : "text-muted-foreground",
            )}
          >
            {state.why}
          </p>
        )}
        {waiting.length > 0 && (
          <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">
            {waiting.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {status.role !== "removed" && (
          <p className="text-xs text-faint">
            AncesTree keeps in step every minute while it's on, and soon after each change here.
          </p>
        )}
        <div className="flex items-center justify-between gap-2">
          <Button
            size="sm"
            onClick={() => sync.mutate(undefined, { onError: showError })}
            disabled={busy || !status.email}
          >
            <RefreshCwIcon className={cn(busy && "animate-spin")} />
            {busy ? "Keeping in step…" : "Sync now"}
          </Button>
          <Link to="/settings/family#family-folder" className="text-link hover:underline">
            Family folder settings
          </Link>
        </div>
      </PopoverContent>
    </Popover>
  );
}
