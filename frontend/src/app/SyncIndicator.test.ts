/**
 * The family folder's state at the top of the window (0.4.0, D47): each state it can be in,
 * as the indicator says it, from the status the app gives.
 */
import { describe, expect, it } from "vitest";
import { waitingIn, waitingInWords } from "@/api/familyFolder";
import type { FamilyFolderStatus } from "@/api/types";
import { ago } from "@/lib/ago";
import { at, inStep, waits } from "./SyncIndicator";

const NOW = new Date("2026-10-03T14:10:00+08:00").getTime();
const minutesAgo = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();

const KEEPING: FamilyFolderStatus = {
  available: true,
  email: "keeper@example.com",
  signing_in: false,
  setup: "keeper",
  family: "Keluarga Contoh",
  role: "keeper",
  code: null,
  members: [],
  asking: [],
  last_sync: minutesAgo(2),
  received: null,
  problem: "",
  recovery_code: null,
  pending: 0,
  sent_at: null,
  answers: [],
  changes: [],
  broken: false,
  replaced: false,
  may_leave: false,
  project: "keluarga-contoh",
  project_invited: false,
  invited: false,
  syncing: false,
  tried: minutesAgo(2),
  through: true,
  trouble: "",
  lost: false,
  moving: false,
  old_folder_left: false,
  published: null,
  coming_back: false,
};

describe("the family folder's state at the top", () => {
  it("says nothing with no family folder", () => {
    expect(inStep({ ...KEEPING, setup: null }, NOW)).toBeNull();
    expect(inStep(undefined, NOW)).toBeNull();
  });

  it("says when the family was last in step", () => {
    expect(inStep(KEEPING, NOW)).toEqual({
      tone: "good",
      text: "In step · 2 minutes ago",
      why: "",
    });
  });

  it("is in step with a note, when the round went through", () => {
    const note = "Photos and stories are still arriving: the family comes when they have.";
    expect(inStep({ ...KEEPING, problem: note }, NOW)).toEqual({
      tone: "good",
      text: "In step · 2 minutes ago",
      why: note,
    });
  });

  it("is never in step while some of the family is missing on this computer", () => {
    const why = "Some photos or stories are gone from this computer.";
    const missing = inStep({ ...KEEPING, trouble: "files", problem: why }, NOW);
    expect(missing).toEqual({ tone: "warn", text: "Photos or stories missing here", why });
  });

  // Its rounds go through, so it read "In step", with a tick, over "nothing new reaches this one".
  it("is never in step where the family's record went on without this computer", () => {
    const why = "The family's record carries on from an earlier point: nothing new reaches it.";
    const behind = inStep({ ...KEEPING, trouble: "behind", problem: why }, NOW);
    expect(behind).toEqual({ tone: "warn", text: "Not in step", why });
  });

  // Signed in to the account it moves to, where the old folder isn't: it read "Family folder gone".
  it("says the family folder is moving, not that it's gone", () => {
    const moving: FamilyFolderStatus = {
      ...KEEPING,
      setup: "keeper",
      moving: true,
      through: false,
      lost: true,
      trouble: "lost",
      problem: "It can't be found.",
    };
    const state = inStep(moving, NOW);
    expect(state).toMatchObject({ tone: "wait", text: "Moving the family folder" });
    expect(state?.why).toContain("Rebuild the family folder in its new place");
  });

  it("says it's keeping in step while a round is under way", () => {
    expect(inStep({ ...KEEPING, syncing: true }, NOW)?.text).toBe("Keeping in step…");
  });

  it("says it's offline, and since when it was in step", () => {
    const offline: FamilyFolderStatus = {
      ...KEEPING,
      through: false,
      trouble: "offline",
      last_sync: minutesAgo(180),
    };
    const state = inStep({ ...offline, problem: "No internet just now." }, NOW);
    expect(state).toEqual({
      tone: "warn",
      text: "Offline · in step 3 hours ago",
      why: "No internet just now.",
    });
  });

  it("warns after a day without a round going through", () => {
    const stale: FamilyFolderStatus = {
      ...KEEPING,
      through: false,
      trouble: "offline",
      last_sync: minutesAgo(26 * 60),
    };
    expect(inStep(stale, NOW)?.text).toBe("Not in step since yesterday");
    expect(inStep({ ...stale, through: true }, NOW)?.tone).toBe("warn"); // a day is a day
  });

  it("asks to sign in once the sign-in has ended", () => {
    expect(inStep({ ...KEEPING, email: null }, NOW)).toMatchObject({
      tone: "warn",
      text: "Sign in to Google",
    });
  });

  it("says the family folder is gone, and anything else in the way", () => {
    const lost: FamilyFolderStatus = {
      ...KEEPING,
      through: false,
      trouble: "lost",
      lost: true,
      problem: "Gone.",
    };
    expect(inStep(lost, NOW)).toEqual({ tone: "warn", text: "Family folder gone", why: "Gone." });
    const other: FamilyFolderStatus = {
      ...KEEPING,
      through: false,
      trouble: "problem",
      problem: "Drive said no.",
    };
    expect(inStep(other, NOW)?.text).toBe("Not in step");
  });

  it("says what a family folder with no Google project needs", () => {
    expect(inStep({ ...KEEPING, available: false }, NOW)?.text).toBe("Needs its Google project");
  });

  it("says the day as people say it", () => {
    expect(at(minutesAgo(8), NOW)).toMatch(/^today at \d\d:\d\d$/);
    expect(at(minutesAgo(24 * 60), NOW)).toMatch(/^yesterday at /);
    expect(at(minutesAgo(3 * 24 * 60), NOW)).toMatch(/^[A-Z][a-z]{2} \d+ [A-Z][a-z]{2,3} at /);
  });

  // A computer not opened for over a year read "Not in step since Sun 28 Sept", as if a week ago.
  it("says the year of a day in another year", () => {
    const year = { ...KEEPING, through: false, last_sync: minutesAgo(370 * 24 * 60) };
    expect(inStep(year, NOW)?.text).toMatch(/^Not in step since 28 Sept? 2025$/);
    expect(at(minutesAgo(370 * 24 * 60), NOW)).toMatch(/^28 Sept? 2025 at /);
    expect(ago(minutesAgo(370 * 24 * 60), NOW)).toMatch(/^28 Sept? 2025$/);
    expect(ago(minutesAgo(3 * 24 * 60), NOW)).toMatch(/^30 Sept?$/); // this year's says none
  });

  it("says first that the keeper changed this computer's role, until it's seen", () => {
    const relative: FamilyFolderStatus = {
      ...KEEPING,
      setup: "member",
      role: "viewer",
      role_changed: { role: "viewer", backup: "" },
    };
    expect(waits(relative)).toEqual(["Your keeper changed what this computer may do: now Viewer"]);
    expect(waitingIn(relative).all).toBe(1); // Settings shows a number
    // And says which, where it said "the keeper has answered" to whatever waited.
    expect(waitingInWords(relative)).toBe("your keeper changed what this computer may do");
    expect(waits({ ...relative, role_changed: null })).toEqual([]);
  });

  // Its rounds go through, so it read "In step · 2 minutes ago", with a green tick, for ever.
  it("says a computer was removed from the family, never that it's in step", () => {
    const removed: FamilyFolderStatus = { ...KEEPING, setup: "member", role: "removed" };
    expect(inStep(removed, NOW)).toEqual({
      tone: "warn",
      text: "Removed from the family",
      why: "This computer was removed from the family: nothing new reaches it.",
    });
  });

  it("says a computer waits to be let in, while its rounds go through", () => {
    const waiting: FamilyFolderStatus = { ...KEEPING, setup: "member", role: "waiting" };
    expect(inStep(waiting, NOW)).toMatchObject({ tone: "wait", text: "Waiting to be let in" });
    const offline: FamilyFolderStatus = { ...waiting, through: false, trouble: "offline" };
    expect(inStep(offline, NOW)?.text).toBe("Offline"); // it was never in step
  });

  it("says a family still to arrive is on its way, not in step", () => {
    const let_in: FamilyFolderStatus = { ...KEEPING, setup: "member", role: "contributor" };
    expect(inStep(let_in, NOW)).toMatchObject({ tone: "wait", text: "On its way here" });
    const photos = "Photos and stories are still arriving: the family comes when they have.";
    expect(inStep({ ...let_in, problem: photos }, NOW)?.why).toBe(photos);
    expect(inStep({ ...let_in, received: minutesAgo(5) }, NOW)?.tone).toBe("good");
    // And on a new computer of the keeper's, back with the recovery code.
    const back: FamilyFolderStatus = { ...KEEPING, coming_back: true, problem: photos };
    expect(inStep(back, NOW)).toEqual({ tone: "wait", text: "On its way here", why: photos });
  });

  it("says a viewer's words wait, the only thing it can send", () => {
    const viewer: FamilyFolderStatus = { ...KEEPING, setup: "member", role: "viewer", pending: 1 };
    expect(waits(viewer)).toEqual(["Your words about 1 person wait for the keeper"]);
    expect(waits({ ...viewer, role: "contributor", pending: 2 })).toEqual([
      "Your changes to 2 people and links wait for the keeper",
    ]);
  });

  it("says the family's offered to this computer, or was handed over by it", () => {
    const made = "2026-10-10T09:00:00+00:00";
    const relative: FamilyFolderStatus = { ...KEEPING, setup: "member", role: "trusted" };
    const offered = { ...relative, offer_here: { keeper: "Home PC", made, own: false } };
    expect(waits(offered)).toEqual(["Home PC asks you to keep the family"]);
    const handed = { ...relative, handed: { to: "Mak Long's laptop", role: "trusted" as const } };
    expect(waits(handed)).toEqual(["You handed the family to Mak Long's laptop"]);
    expect(waitingIn(offered).all).toBe(1);
    expect(waitingInWords(offered)).toBe("you're asked to keep the family");
  });
});
