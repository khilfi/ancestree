import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "./client";
import { unwrap } from "./errors";
import { changedSince, LookAgainError } from "./lookAgain";
import { useTold } from "./told";
import type {
  Admit,
  BringIn,
  ChangeRole,
  FamilyFolderStatus,
  FolderChanges,
  Helper,
  ImportChange,
  JoinFamily,
  OfferFamily,
  Recover,
  StartFamily,
} from "./types";

export const FAMILY_FOLDER = ["family-folder"] as const;
const SHARED = ["family-folder", "shared"] as const;

/** Where this computer stands with its family's folder. Asked every two seconds while
 *  a sign-in waits for Google, and every 20 otherwise, so a relative asking to join, or a
 *  family newly arrived, shows soon. Not asked in a copy, which has no family folder. */
export function useFamilyFolder(enabled = true) {
  return useQuery({
    queryKey: FAMILY_FOLDER,
    queryFn: () => unwrap(api.GET("/api/family-folder")),
    refetchInterval: (query) => (query.state.data?.signing_in ? 2_000 : 20_000),
    retry: false,
    enabled,
  });
}

/** What waits in Settings → You and your family → Family folder: for the keeper,
 *  computers asking to join and relatives' changes; for a relative, the keeper's answers,
 *  unread, a role the keeper changed since, the family offered to it, or the one it
 *  handed over, until seen. */
export function waitingIn(status: FamilyFolderStatus | undefined) {
  const asking = status?.asking?.length ?? 0;
  const changes = status?.changes?.length ?? 0;
  const notes = [status?.role_changed, status?.offer_here, status?.handed].filter(Boolean).length;
  const answered = (status?.answers?.length ?? 0) + notes;
  return { asking, changes, all: asking + changes + answered };
}

/** The same in words, for the hint on Settings' own list: each as itself, not all of them as the
 *  keeper's answer. */
export function waitingInWords(status: FamilyFolderStatus | undefined): string {
  const { asking, changes } = waitingIn(status);
  return [
    asking > 0 && `${asking} asking to join`,
    changes > 0 && `${changes} with changes waiting`,
    (status?.answers ?? []).length > 0 && "the keeper has answered",
    status?.role_changed && "your keeper changed what this computer may do",
    status?.offer_here && "you're asked to keep the family",
    status?.handed && "you handed the family over",
  ]
    .filter(Boolean)
    .join(", ");
}

// A relative's computer with one of these roles sends its changes to the keeper.
const SENDS = new Set(["contributor", "trusted"]);

/** Whether the family here is kept by its keeper and nothing in it changes: on a relative's
 *  computer that doesn't send changes (a viewer's, one not let in yet, or one removed), or
 *  where the family is still to arrive; and on the keeper's while it offers the family to
 *  another computer. */
export function useKeptByTheKeeper(enabled = true): boolean {
  const status = useFamilyFolder(enabled).data;
  // Until it's answered: as the desktop app's engine said with the page (`data-kept`), so
  // nothing shows for a moment that isn't offered here.
  if (enabled && !status) return document.documentElement.dataset.kept === "yes";
  if (status?.setup === "keeper") return Boolean(status.offer_made);
  return status?.setup === "member" && (!SENDS.has(status.role ?? "") || stillToArrive(status));
}

/** Whether a relative's computer let in has yet to receive the family. Its first arrival takes
 *  the place of what's here, which goes to a backup: anyone added meanwhile would go from the
 *  tree, and never reach the keeper. */
export function stillToArrive(status: FamilyFolderStatus | undefined): boolean {
  return (sendsToTheKeeper(status) || sendsWords(status)) && status?.received === null;
}

/** Whether a relative's computer has the family, but gets nothing new of it until its owner does
 *  something: its family folder is gone, or the family's record went on without it. */
export function nothingNewReaches(status: FamilyFolderStatus): boolean {
  return status.setup === "member" && (status.lost || status.trouble === "behind");
}

/** Whether this computer holds the family, so a round gone through means it's in step: not one
 *  waiting to be let in, nor one removed, nor where the family is still to arrive, or to come
 *  back to its keeper. */
export function holdsTheFamily(status: FamilyFolderStatus): boolean {
  if (status.role === "waiting" || status.role === "removed") return false;
  return !stillToArrive(status) && !status.coming_back;
}

/** Whether what only the family's keeper sets is another computer's to set: the relationship
 *  kinds, the places put on the map by hand, a spreadsheet brought in and a backup restored. So
 *  on every relative's computer, even one that sends its changes: "keeper"; and on the
 *  keeper's while it offers the family to another, as the bar at the top says: "offered".
 *  The engine refuses them there. Null where they can be changed. */
export function useKeepersAlone(enabled = true): "keeper" | "offered" | null {
  const status = useFamilyFolder(enabled).data;
  if (status?.setup === "member") return "keeper";
  return status?.offer_made ? "offered" : null;
}

/** Whether this is a relative's computer that sends its changes to the keeper: people,
 *  links, stories and photos change here, and wait for the keeper. */
export function sendsToTheKeeper(status: FamilyFolderStatus | undefined): boolean {
  return status?.setup === "member" && SENDS.has(status.role ?? "");
}

/** Whether this is a viewer's computer, which sends its words about people alone, for the
 *  keeper to look at first. */
export function sendsWords(status: FamilyFolderStatus | undefined): boolean {
  return status?.setup === "member" && status.role === "viewer";
}

function useFolderAction<T>(send: (input: T) => Promise<FamilyFolderStatus>) {
  const client = useQueryClient();
  return useTold(
    useMutation({
      mutationFn: send,
      onSuccess: (status) => client.setQueryData(FAMILY_FOLDER, status),
    }),
  );
}

/** Start signing in: Google's page opens in the browser (the desktop app sends it there). */
export function useSignInToGoogle() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { url } = await unwrap(api.POST("/api/family-folder/sign-in"));
      window.open(url, "_blank", "noopener");
      return url;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: FAMILY_FOLDER }),
  });
}

export const useSignOutOfGoogle = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/sign-out")));

/** The family's own Google project (0.4.0), from the file Google's console gives for its
 *  client: the keeper's, or for a computer starting a family folder. `moving`: the keeper
 *  moving the family folder into this other project, rebuilt next. */
export const useFamilyProject = () =>
  useFolderAction(({ client, moving = false }: { client: string; moving?: boolean }) =>
    unwrap(api.POST("/api/family-folder/project", { body: { client, moving } })),
  );

/** The keeper moving the family folder to another Google account (0.4.0): signed out, and a
 *  sign-in started in the browser that may be another account's; then the rebuild. */
export function useMoveAccount() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { url } = await unwrap(api.POST("/api/family-folder/move-account"));
      window.open(url, "_blank", "noopener");
      return url;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: FAMILY_FOLDER }),
  });
}

/** The family folder made again in Drive from the keeper's computer (0.4.0): when it's lost,
 *  or to move it to the account signed in, or the project given. Relatives' computers follow. */
export const useRebuild = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/rebuild")));

/** The keeper's word that the old family folder, left in Drive after a move, is deleted. */
export const useOldFolderDeleted = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/old-folder-deleted")));

/** A keeper's invitation, pasted on a relative's computer (0.4.0): the family's Google project,
 *  to sign in through, and the family to ask to join. */
/** `confirm`: moving a computer already in the family to the project the invitation names,
 *  once it's been shown (0.4.2). */
export const useTakeInvitation = () =>
  useFolderAction(({ invitation, confirm = false }: { invitation: string; confirm?: boolean }) =>
    unwrap(api.POST("/api/family-folder/invitation", { body: { invitation, confirm } })),
  );

/** The family's invitation, for its keeper to send (0.4.0). */
export function useInvitation(enabled: boolean) {
  return useQuery({
    queryKey: ["family-folder", "invitation"],
    queryFn: () => unwrap(api.GET("/api/family-folder/invitation")),
    enabled,
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
  });
}
export const useStartFamily = () =>
  useFolderAction((body: StartFamily) => unwrap(api.POST("/api/family-folder/start", { body })));
export const useRecoverySeen = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/recovery-seen")));
export const useJoinFamily = () =>
  useFolderAction((body: JoinFamily) => unwrap(api.POST("/api/family-folder/join", { body })));
export const useRecoverFamily = () =>
  useFolderAction((body: Recover) => unwrap(api.POST("/api/family-folder/recover", { body })));
export const useInvite = () =>
  useFolderAction((email: string) =>
    unwrap(api.POST("/api/family-folder/invite", { body: { email } })),
  );
export const useAdmit = () =>
  useFolderAction((body: Admit) => unwrap(api.POST("/api/family-folder/admit", { body })));
export const useRefuse = () =>
  useFolderAction((device: string) =>
    unwrap(api.POST("/api/family-folder/refuse", { body: { device } })),
  );
export const useRemoveComputer = () =>
  useFolderAction((device: string) =>
    unwrap(api.POST("/api/family-folder/remove", { body: { device } })),
  );
/** Another role for a computer let in already: held while its changes wait for review. */
export const useChangeRole = () =>
  useFolderAction((body: ChangeRole) => unwrap(api.POST("/api/family-folder/role", { body })));
/** Another of the keeper's own computers allowed to invite and let in for it, or no
 *  longer: the keeper's, for a computer on its own Google account. */
export const useAllowHelper = () =>
  useFolderAction((body: Helper) => unwrap(api.POST("/api/family-folder/helper", { body })));
/** The note that the keeper changed this computer's role, read: a relative's. */
export const useRoleSeen = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/role-seen")));
/** The family offered to another of its computers: this one keeps nothing meanwhile. */
export const useOfferFamily = () =>
  useFolderAction((body: OfferFamily) => unwrap(api.POST("/api/family-folder/offer", { body })));
export const useWithdrawOffer = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/offer/withdraw")));
/** On the computer it's offered to: keep the family, or turn it down. */
export const useAcceptOffer = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/offer/accept")));
export const useDeclineOffer = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/offer/decline")));
export const useSyncNow = () => useFolderAction(() => unwrap(api.POST("/api/family-folder/sync")));
export const useAnswersSeen = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/answers-seen")));
/** A new recovery code, for one lost or seen by someone else (0.3.1): shown until it's kept. */
export const useNewRecoveryCode = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/new-recovery-code")));
/** This computer out of its family folder (0.3.1): it keeps the family as it is. */
export const useLeaveFamilyFolder = () =>
  useFolderAction(() => unwrap(api.POST("/api/family-folder/leave")));

function compared({ device, proposal }: FolderChanges, answers: Record<string, string>) {
  return unwrap(
    api.POST("/api/family-folder/changes/{device}/{proposal}/review", {
      params: { path: { device, proposal } },
      body: { answers },
    }),
  );
}

/** What a relative's computer sent, compared with the family it was made on and with the tree
 *  now, for the keeper to tick, as changes from a copy to edit were. Nothing is
 *  written. */
export function useFolderReview(changes: FolderChanges | null, answers: Record<string, string>) {
  return useQuery({
    queryKey: ["family-folder", "review", changes?.device, changes?.proposal, answers],
    queryFn: () => compared(changes as FolderChanges, answers),
    enabled: changes !== null,
    placeholderData: keepPreviousData, // answering a question keeps the review on screen
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
    retry: false,
  });
}

/** Bring in what's ticked of a relative's computer's changes: a backup first, one Undo
 *  step, and Take back later. Everything shown is asked for again. They're compared with the tree
 *  once more first, as it may have changed since they were `shown`: by a trusted computer's
 *  changes, or in another window. */
export function useBringIn() {
  const client = useQueryClient();
  return useTold(
    useMutation({
      mutationFn: async ({
        changes,
        shown,
        body,
      }: {
        changes: FolderChanges;
        shown: ImportChange[];
        body: BringIn & { chosen: string[] };
      }) => {
        const now = await compared(changes, body.answers ?? {});
        const since = changedSince(shown, now.changes, body.chosen);
        if (since.length > 0) throw new LookAgainError(since);
        return unwrap(
          api.POST("/api/family-folder/changes/{device}/bring-in", {
            params: { path: { device: changes.device } },
            body,
          }),
        );
      },
      onSettled: () => client.invalidateQueries(),
    }),
  );
}

/** Take none of a relative's computer's changes; it hears so, with the keeper's note. */
export const useTurnDown = () =>
  useFolderAction(
    ({ device, proposal, note }: { device: string; proposal: number; note: string }) =>
      unwrap(
        api.POST("/api/family-folder/changes/{device}/turn-down", {
          params: { path: { device } },
          body: { proposal, note },
        }),
      ),
  );

/** Family folders shared with the signed-in Google account, to join. */
export function useSharedFolders(enabled: boolean) {
  return useQuery({
    queryKey: SHARED,
    queryFn: () => unwrap(api.GET("/api/family-folder/shared")),
    enabled,
    retry: false,
  });
}

/** When a family from the family folder has just replaced this one, or on the keeper's computer a
 *  trusted relative's changes have come in by themselves, everything shown is out of date: ask
 *  for all of it again. */
export function useFreshWhenReceived(status: FamilyFolderStatus | undefined) {
  const client = useQueryClient();
  const last = useRef<string | undefined>(undefined);
  const received = status && `${status.received ?? ""} ${status.came_in ?? ""}`;
  useEffect(() => {
    if (received === undefined) return;
    if (last.current !== undefined && received !== last.current) {
      void client.invalidateQueries({
        predicate: (query) => query.queryKey[0] !== "family-folder",
      });
    }
    last.current = received;
  }, [client, received]);
}
