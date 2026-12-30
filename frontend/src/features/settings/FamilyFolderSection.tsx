import { useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { useFamilies } from "@/api/desktop";
import { ApiError } from "@/api/errors";
import {
  holdsTheFamily,
  nothingNewReaches,
  sendsToTheKeeper,
  sendsWords,
  stillToArrive,
  useAcceptOffer,
  useAdmit,
  useAllowHelper,
  useAnswersSeen,
  useChangeRole,
  useDeclineOffer,
  useFamilyFolder,
  useFamilyProject,
  useInvitation,
  useInvite,
  useJoinFamily,
  useLeaveFamilyFolder,
  useMoveAccount,
  useNewRecoveryCode,
  useOfferFamily,
  useOldFolderDeleted,
  useRebuild,
  useRecoverFamily,
  useRecoverySeen,
  useRefuse,
  useRemoveComputer,
  useRoleSeen,
  useSignInToGoogle,
  useSignOutOfGoogle,
  useStartFamily,
  useSyncNow,
  useTakeInvitation,
  useWithdrawOffer,
} from "@/api/familyFolder";
import type {
  FamilyFolderStatus,
  FolderAnswer,
  FolderAsking,
  FolderChanges,
  FolderMember,
  HandedOver,
  Helped,
  HelpingView,
  OfferHere,
  OfferMade,
} from "@/api/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { HowDoesThisWork } from "@/features/guide/HowDoesThisWork";
import { type GuidePlace, guideAt } from "@/features/guide/places";
import { ago } from "@/lib/ago";
import { showError } from "@/lib/notify";
import { printPage } from "@/lib/print";
import { FolderReview } from "./FolderReview";

const ROLES = {
  trusted: "Trusted: their changes come in unless they clash with yours or take something out",
  contributor: "Contributor: you look at each of their changes first",
  viewer: "Viewer: they receive the family, and can only add their words about people",
} as const;

/** AncesTree's guide online, for an invitation's words to someone without AncesTree yet, and
 *  its releases: the same for every family. In the app, the guide is its own. */
const GUIDE = "https://github.com/khilfi/ancestree/blob/main/GUIDE.md";
const RELEASES = "https://github.com/khilfi/ancestree/releases/latest";

const ROLE_NAMES: Record<string, string> = {
  keeper: "Keeper",
  trusted: "Trusted",
  contributor: "Contributor",
  viewer: "Viewer",
  removed: "Removed",
  waiting: "Waiting to be let in",
};

/** A part of the family folder's page, with **How does this work?** opening the guide at its
 *  section. */
function Panel({
  title,
  guide,
  children,
}: {
  title: string;
  guide?: GuidePlace;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-3 rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="text-sm font-semibold">{title}</h3>
        {guide && <HowDoesThisWork at={guide} />}
      </div>
      {children}
    </div>
  );
}

/** Where things stand: when it was last in step, or what's in the way; and Sync now. */
function InStep({ status }: { status: FamilyFolderStatus }) {
  const sync = useSyncNow();
  return (
    <div className="flex flex-wrap items-center gap-3 text-sm" role="status">
      {status.problem ? (
        <span className="font-medium text-warning">{status.problem}</span>
      ) : status.last_sync ? (
        <span className="text-muted-foreground">
          {holdsTheFamily(status) ? "In step ·" : "Last looked"} {ago(status.last_sync)}
        </span>
      ) : (
        <span className="text-faint">Not in step yet</span>
      )}
      <Button
        size="sm"
        variant="outline"
        onClick={() => sync.mutate(undefined, { onError: showError })}
        disabled={sync.isPending}
      >
        {sync.isPending ? "Keeping in step…" : "Sync now"}
      </Button>
    </div>
  );
}

function GoogleAccount({ status }: { status: FamilyFolderStatus }) {
  const signOut = useSignOutOfGoogle();
  return (
    <p className="text-xs text-faint">
      Signed in to Google as {status.email}, through{" "}
      {status.project_invited ? "your keeper's" : "the family's"} Google project,{" "}
      <span className="font-mono">{status.project}</span>.{" "}
      <button
        type="button"
        className="text-link hover:underline"
        onClick={() => signOut.mutate(undefined, { onError: showError })}
      >
        Sign out
      </button>
    </p>
  );
}

function SignIn({ status }: { status: FamilyFolderStatus }) {
  const signIn = useSignInToGoogle();
  const waiting = status.signing_in || signIn.isPending;
  return (
    <Panel title="Sign in to Google" guide="signIn">
      <p className="max-w-2xl text-sm text-muted-foreground">
        The family folder is in Google Drive, so AncesTree needs your Google account. Google asks
        whether AncesTree may see your Drive's files and change only the files it makes: tick both.
        AncesTree only ever looks in the family folder. It isn't verified by Google, so Google first
        says "Google hasn't verified this app": choose <strong>Advanced</strong>, then{" "}
        <strong>Go to AncesTree (unsafe)</strong>. Google says so of any app it hasn't checked.
      </p>
      {/* In a family folder, the line above the panel says it (`InStep`). */}
      {status.problem && (!status.setup || status.moving) && (
        <p className="text-sm font-medium text-warning">{status.problem}</p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => signIn.mutate(undefined, { onError: showError })} disabled={waiting}>
          {waiting ? "Waiting for Google…" : "Sign in with Google"}
        </Button>
        {waiting && signIn.data && (
          <span className="text-xs text-faint">
            Finish on Google's page, in your browser. No page?{" "}
            <a
              href={signIn.data}
              target="_blank"
              rel="noreferrer"
              className="text-link hover:underline"
            >
              Open it
            </a>
          </span>
        )}
      </div>
    </Panel>
  );
}

/** The family's own Google project (0.4.0): the file Google's console gives for its client.
 *  `moving`: the keeper moving the family folder into another project. */
function ChooseClientFile({
  children,
  moving = false,
}: {
  children: React.ReactNode;
  moving?: boolean;
}) {
  const project = useFamilyProject();
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button variant="outline" onClick={() => input.current?.click()} disabled={project.isPending}>
        {project.isPending ? "Reading it…" : children}
      </Button>
      <input
        ref={input}
        type="file"
        accept=".json,application/json"
        className="hidden"
        aria-label="The client's file"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          void file.text().then((text) =>
            project.mutate(
              { client: text, moving },
              {
                onError: showError,
                onSuccess: (status) =>
                  toast.success(`The family signs in to Google through ${status.project} now.`),
              },
            ),
          );
        }}
      />
    </>
  );
}

/** A keeper's invitation, pasted on a relative's computer (0.4.0). One that moves a computer
 *  already in the family to another Google project shows the project first, and asks (0.4.2). */
function PasteInvitation({ label }: { label: string }) {
  const take = useTakeInvitation();
  const [text, setText] = useState("");
  // The Google project a signed invitation would move this computer to, while it asks.
  const [moving, setMoving] = useState<string | null>(null);
  const use = (confirm: boolean) =>
    take.mutate(
      { invitation: text, confirm },
      {
        onSuccess: () => {
          setText("");
          setMoving(null);
        },
        onError: (error) => {
          if (error instanceof ApiError && error.code === "project_change") {
            const detail = error.detail as { project?: string } | undefined;
            setMoving(detail?.project ?? "");
          } else {
            setMoving(null);
            showError(error);
          }
        },
      },
    );
  return (
    <>
      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          use(false);
        }}
      >
        <Label htmlFor="invitation">{label}</Label>
        <Textarea
          id="invitation"
          className="max-w-xl font-mono text-xs"
          rows={3}
          placeholder="ATI1-…"
          value={text}
          onChange={(event) => setText(event.target.value)}
          spellCheck={false}
          required
        />
        <Button type="submit" disabled={take.isPending || !text.trim()}>
          {take.isPending ? "Reading it…" : "Use this invitation"}
        </Button>
      </form>
      <AlertDialog open={moving !== null} onOpenChange={(open) => !open && setMoving(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Move to the Google project {moving}?</AlertDialogTitle>
            <AlertDialogDescription>
              Your keeper signed this invitation. From now on, this computer signs in to Google
              through the project <strong>{moving}</strong>, and asks you to sign in again. If your
              keeper hasn't told you they're moving the family, choose Cancel, and ask them first.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => use(true)}>Move, and sign in again</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

/** Before the family has a Google project to sign in through (0.4.0): a relative pastes their
 *  keeper's invitation; a keeper gives AncesTree the project's client file. */
function NoProject() {
  return (
    <div className="space-y-4">
      <Panel title="Join your family's AncesTree" guide="join">
        <p className="max-w-2xl text-sm text-muted-foreground">
          Your family's keeper sends you an invitation: a line of text that starts with{" "}
          <span className="font-mono">ATI1-</span>. Paste it here, then sign in to Google with the
          account they invited, and ask to join.
        </p>
        <PasteInvitation label="Your keeper's invitation" />
      </Panel>
      <Panel title="Start your family's folder, as its keeper" guide="startFolder">
        <p className="max-w-2xl text-sm text-muted-foreground">
          The family folder signs in to Google through a Google Cloud project of your own family's:
          free, and set up once, in about 20 minutes.{" "}
          <Link to={guideAt("project")} className="text-link">
            The guide shows each step
          </Link>
          . Then choose the file Google gives you for its client.
        </p>
        <ChooseClientFile>Choose the client's file…</ChooseClientFile>
        <p className="max-w-2xl text-xs text-faint">
          The family's keeper on a new computer? Choose the same project's client file, sign in,
          then be the keeper again with your recovery code.
        </p>
      </Panel>
    </div>
  );
}

/** The project's client, or the invitation, changed for another before signing in. */
function OtherProject({ status }: { status: FamilyFolderStatus }) {
  return (
    <details className="rounded-lg border border-border p-4 text-sm">
      <summary className="cursor-pointer font-semibold">
        {status.project_invited ? "Another invitation?" : "Joining your family instead?"}
      </summary>
      <div className="mt-3 space-y-4">
        <PasteInvitation label="The invitation from your family's keeper" />
        {status.project_invited && (
          <div className="space-y-2">
            <p className="max-w-2xl text-muted-foreground">
              Starting your own family's folder instead? Choose your own Google project's client
              file.
            </p>
            <ChooseClientFile>Choose the client's file…</ChooseClientFile>
          </div>
        )}
      </div>
    </details>
  );
}

/** A relative's computer with an invitation pasted (0.4.0): it asks to join the family the
 *  invitation names. */
function Join() {
  const join = useJoinFamily();
  const [computer, setComputer] = useState("");
  return (
    <Panel title="Join your family's AncesTree" guide="join">
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          join.mutate({ computer }, { onError: showError });
        }}
      >
        <p className="max-w-2xl text-sm text-muted-foreground">
          Your keeper's invitation says which family to join. Asking to join puts a small folder in
          your own Google Drive, shared with your keeper, for what this computer sends them.
        </p>
        <div className="max-w-sm space-y-1">
          <Label htmlFor="join-computer">This computer's name, as the family will see it</Label>
          <Input
            id="join-computer"
            placeholder="e.g. Mak Long's laptop"
            value={computer}
            onChange={(event) => setComputer(event.target.value)}
            required
            maxLength={60}
          />
        </div>
        <Button type="submit" disabled={join.isPending || !computer.trim()}>
          {join.isPending ? "Asking…" : "Ask to join"}
        </Button>
      </form>
    </Panel>
  );
}

function Start() {
  const start = useStartFamily();
  const [family, setFamily] = useState("");
  const [computer, setComputer] = useState("");
  // This Google account's Drive holds another family folder already (0.4.0): how many.
  const [others, setOthers] = useState(0);
  const begin = (another: boolean) =>
    start.mutate(
      { family, computer, another },
      {
        onError: (error) => {
          if (error instanceof ApiError && error.code === "family_folder_exists") {
            const detail = error.detail as { count?: number } | undefined;
            setOthers(detail?.count ?? 1);
          } else {
            showError(error);
          }
        },
      },
    );
  return (
    <Panel title="Start your family's folder, as its keeper" guide="startFolder">
      <p className="max-w-2xl text-sm text-muted-foreground">
        Your family, as it is in AncesTree here, goes into a new folder in your Google Drive,
        encrypted. You then invite relatives, and let each of their computers in.
      </p>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          begin(false);
        }}
      >
        <div className="grid max-w-xl gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <Label htmlFor="start-family">The family's name</Label>
            <Input
              id="start-family"
              placeholder="e.g. Keluarga Contoh"
              value={family}
              onChange={(event) => setFamily(event.target.value)}
              required
              maxLength={60}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="start-computer">This computer's name</Label>
            <Input
              id="start-computer"
              placeholder="e.g. Home PC"
              value={computer}
              onChange={(event) => setComputer(event.target.value)}
              required
              maxLength={60}
            />
          </div>
        </div>
        <Button
          type="submit"
          variant="outline"
          disabled={start.isPending || !family.trim() || !computer.trim()}
        >
          {start.isPending ? "Starting…" : "Start the family folder"}
        </Button>
      </form>
      <AlertDialog open={others > 0} onOpenChange={(open) => !open && setOthers(0)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {others === 1
                ? "Your Google Drive holds a family folder already"
                : `Your Google Drive holds ${others} family folders already`}
            </AlertDialogTitle>
            <AlertDialogDescription>
              If one is this family's, don't start another: be its keeper again, below, with your
              recovery code. If this is another family, such as the other side of yours, start its
              own folder beside it.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => begin(true)}>
              Start another family's folder
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Panel>
  );
}

function ComeBack() {
  const recover = useRecoverFamily();
  const [code, setCode] = useState("");
  return (
    <details className="rounded-lg border border-border p-4 text-sm">
      <summary className="cursor-pointer font-semibold">
        The family's keeper, on a new computer?
      </summary>
      <form
        className="mt-3 space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          recover.mutate({ code }, { onError: showError });
        }}
      >
        <p className="max-w-2xl text-muted-foreground">
          Sign in with the Google account that holds the family folder, and type the recovery code
          from your sheet.
        </p>
        <div className="max-w-md space-y-1">
          <Label htmlFor="recovery-code">Recovery code</Label>
          <Input
            id="recovery-code"
            className="font-mono"
            value={code}
            onChange={(event) => setCode(event.target.value)}
            autoComplete="off"
            required
          />
        </div>
        <Button type="submit" variant="outline" disabled={recover.isPending || !code.trim()}>
          {recover.isPending ? "Coming back…" : "Be the keeper again"}
        </Button>
      </form>
    </details>
  );
}

/** What the keeper sends a relative (0.4.0): a few lines on installing AncesTree, and the
 *  invitation, which holds the family's Google project and says which family it is. */
function invitationMessage(invitation: string): string {
  return [
    "You're invited to our family's AncesTree.",
    `1. Install AncesTree: ${RELEASES}`,
    `   The guide shows each step: ${GUIDE}`,
    "2. In AncesTree, open Settings → You and your family → Family folder, and paste this invitation:",
    invitation,
    "3. Sign in to Google with the account I invited, and ask to join. Then read me the code it shows.",
  ].join("\n");
}

/** The family's invitation, to copy and send to a relative, or to a computer of your own. */
function InvitationDialog({ to, onClose }: { to: string | null; onClose: () => void }) {
  const invitation = useInvitation(to !== null);
  const message = invitation.data ? invitationMessage(invitation.data.invitation) : "";
  return (
    <AlertDialog open={to !== null} onOpenChange={(open) => !open && onClose()}>
      <AlertDialogContent className="data-[size=default]:sm:max-w-xl">
        <AlertDialogHeader>
          <AlertDialogTitle>The invitation to send</AlertDialogTitle>
          <AlertDialogDescription asChild>
            <div className="space-y-3 text-sm text-muted-foreground">
              <p>
                {to
                  ? `The family folder is shared with ${to}. Google doesn't tell them, so send them this, by message or email.`
                  : "Send this to a relative you've invited, or paste it on a computer of your own."}{" "}
                It holds the family's Google project, not the family: only the Google accounts you
                invite can open the folder, and you check each computer's code.
              </p>
              {invitation.isError ? (
                <p className="text-warning">{(invitation.error as Error).message}</p>
              ) : (
                <Textarea
                  readOnly
                  aria-label="The invitation, with how to use it"
                  className="font-mono text-xs wrap-anywhere"
                  rows={8}
                  value={message || "…"}
                  onFocus={(event) => event.target.select()}
                />
              )}
            </div>
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Close</AlertDialogCancel>
          <Button
            disabled={!message}
            onClick={() =>
              void navigator.clipboard.writeText(message).then(
                () => toast.success("Copied: paste it into a message or an email."),
                () => toast.error("It couldn't be copied: select the text and copy it."),
              )
            }
          >
            Copy
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function Invite() {
  const invite = useInvite();
  const [email, setEmail] = useState("");
  // Whom the invitation is for: "" for any relative, or a computer of the keeper's own.
  const [sending, setSending] = useState<string | null>(null);
  return (
    <>
      <form
        className="flex max-w-xl flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          invite.mutate(email, {
            onError: showError,
            onSuccess: () => {
              setSending(email);
              setEmail("");
            },
          });
        }}
      >
        <div className="min-w-64 flex-1 space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Label htmlFor="invite-email">Invite a relative, by their Google account</Label>
            <HowDoesThisWork at="invite" />
          </div>
          <Input
            id="invite-email"
            type="email"
            placeholder="name@gmail.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <Button type="submit" variant="outline" disabled={invite.isPending || !email.trim()}>
          Invite
        </Button>
      </form>
      <p className="max-w-xl text-xs text-faint">
        A computer of your own joins with your own Google account: no need to invite it.{" "}
        <button type="button" className="text-link hover:underline" onClick={() => setSending("")}>
          Show the invitation
        </button>{" "}
        to paste on it, or to send again. <HowDoesThisWork at="ownComputers" />
      </p>
      <InvitationDialog to={sending} onClose={() => setSending(null)} />
    </>
  );
}

/** A computer asking to join, with its code, to let in: on the keeper's computer, or on another
 *  of the keeper's own allowed to, whose `keeper` is the keeper's computer's name. That
 *  one asks the keeper's computer to let it in, and doesn't turn anyone away. */
function Asking({ ask, keeper }: { ask: FolderAsking; keeper?: string }) {
  const admit = useAdmit();
  const refuse = useRefuse();
  const [role, setRole] = useState<keyof typeof ROLES>("contributor");
  return (
    <li className="space-y-3 rounded-lg border border-warning-border bg-warning-soft/50 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <div className="font-medium">
            <bdi>{ask.name}</bdi>
          </div>
          <div className="text-xs text-faint">{ask.email || "Google account not known yet"}</div>
        </div>
        <div className="text-right">
          <div className="text-xs text-faint">Their code</div>
          <div className="font-mono text-lg tracking-wider">{ask.code}</div>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        Let them in only if they read you the same code, by phone or message.
        {keeper && ` ${keeper} lets them in at its next round.`}
      </p>
      <RadioGroup
        value={role}
        onValueChange={(value) => setRole(value as keyof typeof ROLES)}
        className="gap-1.5"
        aria-label={`${ask.name}'s role`}
      >
        {Object.entries(ROLES).map(([key, text]) => (
          <div key={key} className="flex items-center gap-2">
            <RadioGroupItem value={key} id={`role-${ask.device}-${key}`} />
            <Label htmlFor={`role-${ask.device}-${key}`} className="text-sm font-normal">
              {text}
            </Label>
          </div>
        ))}
      </RadioGroup>
      <div className="flex gap-2">
        <Button
          size="sm"
          onClick={() => admit.mutate({ device: ask.device, role }, { onError: showError })}
          disabled={admit.isPending}
        >
          Let in
        </Button>
        {!keeper && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => refuse.mutate(ask.device, { onError: showError })}
            disabled={refuse.isPending}
          >
            Not this one
          </Button>
        )}
      </div>
    </li>
  );
}

/** The keeper's choice of another role for a computer let in already. It waits while
 *  that computer's changes wait for review, so none come in, or go, unlooked at. */
function ChangeRoleDialog({
  member,
  waiting,
  onClose,
}: {
  member: FolderMember | null;
  waiting: FolderChanges | undefined;
  onClose: () => void;
}) {
  const change = useChangeRole();
  const [role, setRole] = useState<keyof typeof ROLES | null>(null);
  const chosen = role ?? (member?.role as keyof typeof ROLES | undefined) ?? "contributor";
  const count = waiting?.changed ?? 0;
  const close = () => {
    setRole(null);
    onClose();
  };
  return (
    <AlertDialog open={member !== null} onOpenChange={(open) => !open && close()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Change what {member?.name} may do</AlertDialogTitle>
          <AlertDialogDescription>
            It changes at that computer's next round with the family folder, within a minute while
            it's on. Everything already in the family stays as it is.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <RadioGroup
          value={chosen}
          onValueChange={(value) => setRole(value as keyof typeof ROLES)}
          className="gap-1.5"
          aria-label={`${member?.name}'s role`}
        >
          {Object.entries(ROLES).map(([key, text]) => (
            <div key={key} className="flex items-center gap-2">
              <RadioGroupItem value={key} id={`new-role-${key}`} />
              <Label htmlFor={`new-role-${key}`} className="text-sm font-normal">
                {text}
              </Label>
            </div>
          ))}
        </RadioGroup>
        {waiting && (
          <p className="text-sm font-medium text-warning" role="status">
            Review its {count ? `${count} ${count === 1 ? "change" : "changes"}` : "changes"} first:
            they wait for you above.
          </p>
        )}
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={waiting !== undefined || chosen === member?.role || change.isPending}
            onClick={() =>
              member &&
              change.mutate({ device: member.device, role: chosen }, { onError: showError })
            }
          >
            Change
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function Members({
  members,
  keeper,
  changes = [],
}: {
  members: FolderMember[];
  keeper: boolean;
  changes?: FolderChanges[];
}) {
  const remove = useRemoveComputer();
  const allow = useAllowHelper();
  const [leaving, setLeaving] = useState<FolderMember | null>(null);
  const [changing, setChanging] = useState<FolderMember | null>(null);
  const unseen = changes.find((waiting) => waiting.device === leaving?.device);
  return (
    <>
      <ul className="divide-y divide-border text-sm">
        {members.map((member) => (
          <li
            key={member.device}
            className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2"
          >
            <div className="min-w-0">
              <div className={member.role === "removed" ? "text-faint line-through" : ""}>
                {member.name}
                {member.you && <span className="text-faint"> · this computer</span>}
              </div>
              <div className="truncate text-xs text-faint">{member.email}</div>
              {keeper && member.own && member.role !== "removed" && (
                // Another of the keeper's own computers, on its Google account.
                <div className="mt-1 flex items-center gap-2">
                  <Switch
                    id={`helps-${member.device}`}
                    checked={member.helps}
                    disabled={allow.isPending}
                    onCheckedChange={(allowed) =>
                      allow.mutate(
                        { device: member.device, allowed },
                        {
                          onError: showError,
                          onSuccess: () =>
                            toast.success(
                              allowed
                                ? `${member.name} may invite and let in for you, within a few minutes.`
                                : `${member.name} may no longer invite and let in for you.`,
                            ),
                        },
                      )
                    }
                  />
                  <Label
                    htmlFor={`helps-${member.device}`}
                    className="text-xs font-normal text-muted-foreground"
                  >
                    May invite and let in for me
                  </Label>
                </div>
              )}
            </div>
            <div className="ml-auto flex flex-wrap items-center justify-end gap-x-3">
              <span className="text-xs text-muted-foreground">{ROLE_NAMES[member.role]}</span>
              {keeper && !member.you && member.role !== "removed" && (
                <>
                  <Button size="sm" variant="ghost" onClick={() => setChanging(member)}>
                    Change role…
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setLeaving(member)}>
                    Remove
                  </Button>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
      <ChangeRoleDialog
        member={changing}
        waiting={changes.find((waiting) => waiting.device === changing?.device)}
        onClose={() => setChanging(null)}
      />
      <AlertDialog open={leaving !== null} onOpenChange={(open) => !open && setLeaving(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Remove {leaving?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              It can't read anything the family adds after this: everyone else gets a new family
              key. It keeps what it already has.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {unseen && (
            <p className="text-sm font-medium text-warning" role="status">
              What it sent you is still waiting above, and goes unseen if you remove it now: review
              it first if you want any of it.
            </p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => leaving && remove.mutate(leaving.device, { onError: showError })}
            >
              Remove
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

/** The recovery code, once: to print or write down. It may be found years on, by someone who has
 *  never opened AncesTree: so it says whose it is, what else it needs, and, on paper, what to do. */
function RecoverySheet({ code, status }: { code: string; status: FamilyFolderStatus }) {
  const seen = useRecoverySeen();
  const account = status.email ?? status.members?.find((member) => member.you)?.email;
  const today = new Date().toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
  return (
    <AlertDialog open>
      <AlertDialogContent className="recovery-sheet">
        <AlertDialogHeader>
          <AlertDialogTitle>Your recovery code</AlertDialogTitle>
          <AlertDialogDescription asChild>
            <div className="space-y-3 text-sm text-muted-foreground">
              <p>
                With this code, the Google account that holds the family folder, and the client's
                file of the family's Google project, you can be the family's keeper again on a new
                computer. Without the code, no one can keep this family folder again.
              </p>
              <p className="rounded-md bg-muted p-3 text-center font-mono text-lg tracking-wider text-foreground">
                {code}
              </p>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 [&_dd]:break-words [&_dd]:text-foreground">
                <dt>Family</dt>
                <dd>{status.family}</dd>
                <dt>Google account</dt>
                <dd>{account}</dd>
                <dt>Google project</dt>
                <dd>{status.project}</dd>
                <dt>Date</dt>
                <dd>{today}</dd>
              </dl>
              <p className="print:hidden">
                Print this, or write it all down, and keep it apart from this computer. The code
                won't be shown again.
              </p>
              <div className="hidden space-y-2 print:block">
                <p>To keep the family on another computer:</p>
                <ol className="list-decimal space-y-1 pl-5">
                  <li>Install AncesTree: {RELEASES}</li>
                  <li>
                    In Settings → You and your family → Family folder, choose the client's file, and
                    sign in with the Google account above.
                  </li>
                  <li>
                    Click "The family's keeper, on a new computer?", type the code, and click "Be
                    the keeper again".
                  </li>
                </ol>
                <p>
                  If the client's file is lost, make another client in the same Google project. If
                  the code or the Google account is lost, the family isn't lost with it: each
                  relative's computer in the family folder has all of it, and can start a family
                  folder of its own. Of two sheets for one family, only the newest code works.
                </p>
              </div>
            </div>
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <Button variant="outline" onClick={() => printPage()}>
            Print
          </Button>
          <AlertDialogAction onClick={() => seen.mutate(undefined, { onError: showError })}>
            I've kept it safe
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** A new recovery code, for the keeper who lost theirs, or fears someone saw it (0.3.1). */
function NewRecoveryCode() {
  const make = useNewRecoveryCode();
  const [asking, setAsking] = useState(false);
  return (
    <details className="rounded-lg border border-border p-4 text-sm">
      <summary className="cursor-pointer font-semibold">Lost your recovery code?</summary>
      <div className="mt-3 space-y-3">
        <p className="max-w-2xl text-muted-foreground">
          Make a new one, and keep it as you kept the old. Once it's in your Google Drive, the old
          code opens nothing. Make one too if someone else may have seen your code.
        </p>
        <Button
          variant="outline"
          size="sm"
          onClick={() => setAsking(true)}
          disabled={make.isPending}
        >
          {make.isPending ? "Making it…" : "Make a new recovery code"}
        </Button>
      </div>
      <AlertDialog open={asking} onOpenChange={setAsking}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Make a new recovery code?</AlertDialogTitle>
            <AlertDialogDescription>
              Your old code stops working. Have a pen and paper, or a printer, ready: the new code
              is shown until you say you've kept it safe.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => make.mutate(undefined, { onError: showError })}>
              Make it
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </details>
  );
}

/** This computer out of its family folder (0.3.1): it keeps the family as it is. Also offered
 *  before AncesTree is removed. */
export function Leave({ keeper }: { keeper: boolean }) {
  const leave = useLeaveFamilyFolder();
  const [asking, setAsking] = useState(false);
  return (
    <>
      <span className="inline-flex flex-wrap items-center gap-3">
        <Button
          size="sm"
          variant="outline"
          onClick={() => setAsking(true)}
          disabled={leave.isPending}
        >
          {leave.isPending ? "Leaving…" : "Leave the family folder…"}
        </Button>
        {!keeper && <HowDoesThisWork at="leave" />}
      </span>
      <AlertDialog open={asking} onOpenChange={setAsking}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Leave the family folder?</AlertDialogTitle>
            <AlertDialogDescription>
              {keeper
                ? "This computer stops keeping the family folder. The family stays here, as it is now. To be the family's keeper on this computer again, use your recovery code afterwards."
                : "The family stays here, as it is now, as this computer's own: nothing new arrives, and nothing you change goes to the keeper. Ask your keeper to remove this computer too. You can ask to join again later."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => leave.mutate(undefined, { onError: showError })}>
              Leave
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

/** When this computer can't take part as it did (0.3.1): its part can't be opened here, or
 *  another computer keeps the family now. What happened, and the way out. */
function Stuck({ status }: { status: FamilyFolderStatus }) {
  return (
    <div className="space-y-4">
      <Panel
        title={
          status.replaced
            ? "Another computer keeps the family now"
            : "This computer's part can't be opened here"
        }
      >
        <p className="max-w-2xl text-sm text-warning" role="status">
          {status.problem}
        </p>
        {status.may_leave && <Leave keeper={status.setup === "keeper"} />}
      </Panel>
      {status.email && <GoogleAccount status={status} />}
    </div>
  );
}

/** The keeper's inbox: the changes waiting from relatives' computers, each to review. */
function ChangesWaiting({ changes }: { changes: FolderChanges[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const shown = changes.find((item) => item.device === open) ?? null;
  return (
    <Panel title={`Changes waiting (${changes.length})`} guide="changesWaiting">
      <p className="max-w-2xl text-sm text-muted-foreground">
        What relatives changed on their computers, for you to look at. Nothing comes in until you
        bring it in. What you don't take goes from their computer too: they're told, with your note.
      </p>
      <ul className="space-y-2">
        {changes.map((item) => (
          <li key={item.device} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span>
              <strong>{item.name}</strong>
              {item.email && <span className="text-faint"> · {item.email}</span>}
              <span className="text-faint">
                {" "}
                · {ROLE_NAMES[item.role] ?? item.role} · sent {ago(item.sent_at)}
              </span>
            </span>
            <Button
              size="sm"
              variant={open === item.device ? "secondary" : "outline"}
              onClick={() => setOpen(open === item.device ? null : item.device)}
            >
              {open === item.device ? "Close" : "Review"}
            </Button>
          </li>
        ))}
      </ul>
      {shown && (
        <FolderReview
          key={`${shown.device}-${shown.proposal}`}
          changes={shown}
          onClose={() => setOpen(null)}
        />
      )}
    </Panel>
  );
}

/** The family folder made again in Drive from this computer (0.4.0): when it's lost, or to
 *  move it. Relatives' computers follow it by themselves. */
function RebuildButton({ label }: { label: string }) {
  const rebuild = useRebuild();
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button onClick={() => setAsking(true)} disabled={rebuild.isPending}>
        {rebuild.isPending ? "Rebuilding…" : label}
      </Button>
      <AlertDialog open={asking} onOpenChange={setAsking}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Rebuild the family folder?</AlertDialogTitle>
            <AlertDialogDescription>
              A new family folder is made in your Google Drive from this computer's copy, every file
              as it was, and shared again with each relative's Google account. Their computers find
              it and carry on by themselves: nobody joins again. If the old folder is still in
              Drive, it goes to Drive's bin.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() =>
                rebuild.mutate(undefined, {
                  onError: showError,
                  onSuccess: () =>
                    toast.success("The family folder is rebuilt: relatives' computers follow it."),
                })
              }
            >
              Rebuild it
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

/** Moving the family folder to another Google account or project (0.4.0). */
function Move({ status }: { status: FamilyFolderStatus }) {
  const move = useMoveAccount();
  if (status.moving) {
    return (
      <Panel title="Moving the family folder" guide="moveFolder">
        <p className="max-w-2xl text-sm text-muted-foreground">
          Signed in as {status.email}, through <span className="font-mono">{status.project}</span>.
          Rebuild the family folder here: relatives' computers follow it. If the family's Google
          project changed, send relatives the new invitation too, once they're asked for it. Your
          recovery code stays the same: write the new account or project on its sheet.
        </p>
        <RebuildButton label="Rebuild it here" />
      </Panel>
    );
  }
  return (
    <details className="rounded-lg border border-border p-4 text-sm">
      <summary className="cursor-pointer font-semibold">
        Move the family folder to another Google account or project?
      </summary>
      <div className="mt-3 space-y-3">
        <p className="max-w-2xl text-muted-foreground">
          The family folder is made again from this computer, in the account or project you choose,
          and relatives' computers follow it. The old one goes to Drive's bin.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            disabled={move.isPending}
            onClick={() => move.mutate(undefined, { onError: showError })}
          >
            Another Google account…
          </Button>
          <ChooseClientFile moving>Another Google project's client file…</ChooseClientFile>
        </div>
      </div>
    </details>
  );
}

/** What the computer handing the family over becomes afterwards: Trusted by default. */
const AFTERWARDS = {
  trusted: "Trusted: what you change here comes in by itself, as now",
  contributor: "Contributor: the new keeper looks at each of your changes first",
  viewer: "Viewer: the family arrives here, and you can only add your words about people",
  leave: "Leave the family: this computer keeps the family as it is, its own",
} as const;

/** Where the family's Google project is shared, said at a handover. */
function ProjectOwner({ to }: { to: string }) {
  return (
    <p className="max-w-2xl text-xs text-faint">
      Your family signs in to Google through your Google Cloud project. Add {to} as an{" "}
      <strong>Owner</strong> of it in the Google Cloud console (
      <strong>IAM &amp; Admin → IAM → Grant access</strong>), so the family no longer depends on
      your Google account. Or the new keeper moves the family into a project of their own later, and
      sends everyone the new invitation.
    </p>
  );
}

/** The keeper hands the family to another of its computers: which, and what this one
 *  becomes. The offer can't be made while anything stands in its way, and each says what. */
function HandOver({ status }: { status: FamilyFolderStatus }) {
  const offer = useOfferFamily();
  const [open, setOpen] = useState(false);
  const others = (status.members ?? []).filter(
    (member) => !member.you && member.role !== "removed" && member.role !== "keeper",
  );
  const [device, setDevice] = useState<string | null>(null);
  const [after, setAfter] = useState<keyof typeof AFTERWARDS>("trusted");
  const chosen = others.find((member) => member.device === device) ?? others[0];
  return (
    <details className="rounded-lg border border-border p-4 text-sm">
      <summary className="cursor-pointer font-semibold">Hand the family to someone else?</summary>
      <div className="mt-3 space-y-3">
        <p className="max-w-2xl text-muted-foreground">
          Another of the family's computers becomes the keeper: it reviews relatives' changes and
          lets computers in, and the family folder moves to its owner's Google Drive. They're asked
          first, on that computer.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" disabled={others.length === 0} onClick={() => setOpen(true)}>
            Hand the family to someone else…
          </Button>
          <HowDoesThisWork at="handOver" />
        </div>
        {others.length === 0 && (
          <p className="text-xs text-faint">
            Their computer joins the family first, as any relative's does.
          </p>
        )}
      </div>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Hand the family to someone else</AlertDialogTitle>
            <AlertDialogDescription>
              While the offer stands, this computer keeps nothing: it sends out nothing, reviews
              nothing, and the family can't be changed here.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="space-y-2">
            <Label className="text-sm font-semibold">Who keeps the family from now on</Label>
            <RadioGroup
              value={chosen?.device ?? ""}
              onValueChange={setDevice}
              className="gap-1.5"
              aria-label="Who keeps the family from now on"
            >
              {others.map((member) => (
                <div key={member.device} className="flex items-center gap-2">
                  <RadioGroupItem value={member.device} id={`keeper-${member.device}`} />
                  <Label htmlFor={`keeper-${member.device}`} className="text-sm font-normal">
                    {member.name}
                    {member.email && <span className="text-faint"> · {member.email}</span>}
                  </Label>
                </div>
              ))}
            </RadioGroup>
          </div>
          <div className="space-y-2">
            <Label className="text-sm font-semibold">This computer afterwards</Label>
            <RadioGroup
              value={after}
              onValueChange={(value) => setAfter(value as keyof typeof AFTERWARDS)}
              className="gap-1.5"
              aria-label="This computer afterwards"
            >
              {Object.entries(AFTERWARDS).map(([key, text]) => (
                <div key={key} className="flex items-center gap-2">
                  <RadioGroupItem value={key} id={`after-${key}`} />
                  <Label htmlFor={`after-${key}`} className="text-sm font-normal">
                    {text}
                  </Label>
                </div>
              ))}
            </RadioGroup>
          </div>
          {chosen && <ProjectOwner to={chosen.email || chosen.name} />}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={!chosen || offer.isPending}
              onClick={() =>
                chosen && offer.mutate({ device: chosen.device, after }, { onError: showError })
              }
            >
              Offer it
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </details>
  );
}

/** The keeper's offer of the family, while it stands: withdrawn here, or answered there. */
function Offered({ offer, to }: { offer: OfferMade; to: string }) {
  const withdraw = useWithdrawOffer();
  return (
    <Panel title={`Offered to ${offer.name}`} guide="handOver">
      <p className="max-w-2xl text-sm text-muted-foreground">
        Sent {ago(offer.made)}: they're asked on their computer to keep the family, or to turn it
        down. While the offer stands, this computer keeps nothing, and the family can't be changed
        here. Once it's taken, this computer carries on as{" "}
        {offer.after === "leave"
          ? "the family's own copy, out of the family folder"
          : ROLE_NAMES[offer.after]}
        .
      </p>
      <ProjectOwner to={to} />
      <Button
        variant="outline"
        disabled={withdraw.isPending}
        onClick={() => withdraw.mutate(undefined, { onError: showError })}
      >
        Withdraw the offer
      </Button>
    </Panel>
  );
}

/** The family offered to this computer by its keeper: kept here from now on, or not. */
function OfferedHere({ offer }: { offer: OfferHere }) {
  const accept = useAcceptOffer();
  const decline = useDeclineOffer();
  const busy = accept.isPending || decline.isPending;
  return (
    <Panel title={`${offer.keeper} asks you to keep the family`} guide="takeOver">
      <ul className="max-w-2xl list-disc space-y-0.5 pl-5 text-sm text-muted-foreground">
        <li>You review relatives' changes, and let computers in.</li>
        {offer.own ? (
          <li>The family folder stays where it is, in your Google Drive.</li>
        ) : (
          <li>The family folder moves to your Google Drive.</li>
        )}
        {offer.own ? (
          <li>Your recovery code stays the one you have.</li>
        ) : (
          <li>You get a recovery code, to keep safe.</li>
        )}
      </ul>
      <p className="text-xs text-faint">Asked {ago(offer.made)}. A backup is made first.</p>
      <div className="flex gap-2">
        <Button disabled={busy} onClick={() => accept.mutate(undefined, { onError: showError })}>
          {accept.isPending ? "Taking it over…" : "Accept"}
        </Button>
        <Button
          variant="outline"
          disabled={busy}
          onClick={() => decline.mutate(undefined, { onError: showError })}
        >
          Decline
        </Button>
      </div>
    </Panel>
  );
}

/** The family this computer kept, handed to another: said until its owner has seen so. */
function Handed({ handed }: { handed: HandedOver }) {
  const seen = useRoleSeen();
  return (
    <Panel title={`You handed the family to ${handed.to}`} guide="handOver">
      <p className="max-w-2xl text-sm">
        They keep it now. This computer carries on as <strong>{ROLE_NAMES[handed.role]}</strong>.{" "}
        {ROLE_HERE[handed.role] ?? ""}
      </p>
      <Button
        size="sm"
        variant="outline"
        onClick={() => seen.mutate(undefined, { onError: showError })}
        disabled={seen.isPending}
      >
        Got it
      </Button>
    </Panel>
  );
}

/** What the keeper's computer did with something one of the keeper's own other computers
 *  asked: on the keeper's computer, with which one asked and when; on that one, without. */
function HelpedLine({ helped }: { helped: Helped }) {
  const from = helped.by || "this computer";
  const when = helped.at ? ` · ${ago(helped.at)}` : "";
  if (!helped.action) {
    return (
      <li>
        Something from {from} was turned down. {helped.why}
        {when}
      </li>
    );
  }
  const invited = helped.action === "invited";
  const asked = helped.by ? (invited ? `, from ${helped.by}` : `, as ${helped.by} asked`) : "";
  return (
    <li>
      <span className="font-medium">{helped.name}</span>:{" "}
      {helped.done
        ? `${invited ? "invited" : "let in"}${asked}`
        : `${invited ? "turned down" : "not let in"}${asked}. ${helped.why}`}
      {when}
    </li>
  );
}

/** On another of the keeper's own computers allowed to invite and let in for it: the
 *  computers asking to join, with their codes, to let in; those waiting for the keeper's
 *  computer to do it, and whether it runs; what it did; and the invitation. */
function Helping({ status, helping }: { status: FamilyFolderStatus; helping: HelpingView }) {
  const asking = status.asking ?? [];
  const waiting = helping.waiting ?? [];
  const done = helping.done ?? [];
  return (
    <>
      {asking.length > 0 && (
        <Panel title={`Asking to join (${asking.length})`} guide="helpers">
          <ul className="space-y-3">
            {asking.map((ask) => (
              <Asking key={ask.device} ask={ask} keeper={helping.keeper} />
            ))}
          </ul>
        </Panel>
      )}
      <Panel title={`Inviting and letting in for ${helping.keeper}`} guide="helpers">
        <p className="max-w-2xl text-sm text-muted-foreground" role="status">
          {helping.running
            ? `${helping.keeper} lets in the computers you choose here at its next round, within a minute while it runs.`
            : `${helping.keeper} isn't running${helping.looked ? `: last heard from ${ago(helping.looked)}` : ""}. The computers you let in here wait until it runs again.`}
        </p>
        {waiting.length > 0 && (
          <ul className="space-y-2 text-sm">
            {waiting.map((name) => (
              <li key={name}>
                <div className="font-medium">{name}</div>
                <div className="text-xs text-warning">
                  Waiting for {helping.keeper} to let them in
                  {helping.running ? "" : ": it's not running"}
                </div>
              </li>
            ))}
          </ul>
        )}
        {done.length > 0 && (
          <ul className="space-y-1 text-sm text-muted-foreground">
            {done.map((helped, index) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: plain lines, and one computer can be named twice
              <HelpedLine key={index} helped={helped} />
            ))}
          </ul>
        )}
        <Invite />
      </Panel>
    </>
  );
}

function Keeper({ status }: { status: FamilyFolderStatus }) {
  const asking = status.asking ?? [];
  const helped = status.helped ?? [];
  const changes = status.changes ?? [];
  const deleted = useOldFolderDeleted();
  // While its offer of the family stands, this computer keeps nothing: nothing to act on.
  const offered = status.offer_made;
  return (
    <div className="space-y-5">
      <p className="text-sm">
        {offered ? (
          <>
            You keep <strong>{status.family}</strong> until {offered.name} answers your offer.
          </>
        ) : status.coming_back ? (
          <>
            You keep <strong>{status.family}</strong>. It's on its way back here, from its family
            folder: change nothing until it has arrived.
          </>
        ) : status.lost || status.moving ? (
          <>
            You keep <strong>{status.family}</strong>. What you change reaches the family's other
            computers once the family folder is rebuilt, or found again.
          </>
        ) : (
          <>
            You keep <strong>{status.family}</strong>. What you change reaches every computer below
            within a few minutes, while it's on.
          </>
        )}
      </p>
      {/* While it moves, the folder isn't in the account it moves to: not one that's gone. */}
      {!(status.moving && status.lost) && <InStep status={status} />}
      {offered && (
        <Offered
          offer={offered}
          to={
            (status.members ?? []).find((member) => member.device === offered.device)?.email ||
            offered.name
          }
        />
      )}
      {status.lost && !status.moving && (
        <Panel
          title={
            status.trouble === "foreign"
              ? "The family folder was made through another Google project"
              : "The family folder is gone from Google Drive"
          }
          guide="rebuild"
        >
          <p className="max-w-2xl text-sm text-muted-foreground">
            {status.trouble === "foreign"
              ? "Your family's Google project can read it, not change it. Rebuild it through your project, from this computer, which holds every one of its files: relatives' computers follow it."
              : "If it's in Drive's bin, take it out there. If it's gone for good, rebuild it from this computer, which holds every one of its files."}
          </p>
          <RebuildButton label="Rebuild the family folder" />
        </Panel>
      )}
      {status.old_folder_left && (
        <Panel title="The old family folder is still in Google Drive" guide="moveFolder">
          <p className="max-w-2xl text-sm text-muted-foreground">
            AncesTree couldn't put it in Drive's bin. Delete it in Google Drive, so relatives'
            computers move to the new one, then say so here.
          </p>
          <Button
            variant="outline"
            disabled={deleted.isPending}
            onClick={() => deleted.mutate(undefined, { onError: showError })}
          >
            I've deleted it
          </Button>
        </Panel>
      )}
      {status.moving && <Move status={status} />}
      {changes.length > 0 && <ChangesWaiting changes={changes} />}
      {asking.length > 0 && (
        <Panel title={`Asking to join (${asking.length})`} guide="letIn">
          <ul className="space-y-3">
            {asking.map((ask) => (
              <Asking key={ask.device} ask={ask} />
            ))}
          </ul>
        </Panel>
      )}
      <Panel title="The family's computers" guide="computers">
        <Members members={status.members ?? []} keeper={!offered} changes={changes} />
        {!offered && <Invite />}
      </Panel>
      {helped.length > 0 && (
        <Panel title="What your other computers asked" guide="helpers">
          <ul className="space-y-1 text-sm text-muted-foreground">
            {helped.map((done, index) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: plain lines, and one computer can be named twice
              <HelpedLine key={index} helped={done} />
            ))}
          </ul>
        </Panel>
      )}
      {!offered && <NewRecoveryCode />}
      {!status.moving && !offered && <Move status={status} />}
      {!offered && <HandOver status={status} />}
      <GoogleAccount status={status} />
    </div>
  );
}

/** The keeper's answers to what this computer sent: what wasn't taken, and their note. */
function Answers({ answers }: { answers: FolderAnswer[] }) {
  const seen = useAnswersSeen();
  return (
    <Panel title="The keeper's answer" guide="answer">
      {answers.map((answer) => (
        <div key={answer.proposal} className="space-y-1 text-sm">
          {answer.note && <p className="whitespace-pre-line">“{answer.note}”</p>}
          {answer.left_out.length > 0 && (
            <>
              <p className="text-muted-foreground">
                Not taken: here too, these are now as the keeper has them.
              </p>
              <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">
                {answer.left_out.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      ))}
      <Button
        size="sm"
        variant="outline"
        onClick={() => seen.mutate(undefined, { onError: showError })}
        disabled={seen.isPending}
      >
        Got it
      </Button>
    </Panel>
  );
}

/** What each role means for the computer that has it, as its owner reads it. */
const ROLE_HERE: Record<string, string> = {
  trusted:
    "What you change here goes to the keeper, and comes in by itself unless it clashes with theirs or takes something out.",
  contributor: "What you change here goes to the keeper, who looks at it first.",
  viewer:
    "The family arrives here. Only your words about people can be added on this computer: they go to the keeper, who looks at them first.",
};

/** The keeper gave this computer another role: said until its owner has seen so. */
function RoleNote({ status }: { status: FamilyFolderStatus }) {
  const seen = useRoleSeen();
  const changed = status.role_changed;
  if (!changed) return null;
  return (
    <Panel title="Your keeper changed what this computer may do" guide="yourComputer">
      <p className="text-sm">
        Now <strong>{ROLE_NAMES[changed.role]}</strong>. {ROLE_HERE[changed.role] ?? ""}
      </p>
      {changed.backup && (
        <p className="max-w-2xl text-sm text-muted-foreground">
          What you'd changed here is kept in a backup, <code>{changed.backup}</code>, in{" "}
          <Link to="/settings/backups" className="text-link hover:underline">
            Settings → Backups
          </Link>
          . The family here is the keeper's now.
        </p>
      )}
      <Button
        size="sm"
        variant="outline"
        onClick={() => seen.mutate(undefined, { onError: showError })}
        disabled={seen.isPending}
      >
        Got it
      </Button>
    </Panel>
  );
}

/** On a relative's computer that sends its changes: how many wait for the keeper. Also
 *  said before AncesTree is removed. */
export function Sending({ status }: { status: FamilyFolderStatus }) {
  const pending = status.pending ?? 0;
  return (
    <p className="text-sm text-muted-foreground" role="status">
      {pending === 0
        ? "Nothing of yours is waiting for the keeper."
        : sendsWords(status)
          ? `Your words about ${pending === 1 ? "1 person" : `${pending} people`} wait for the keeper${status.sent_at ? `: sent ${ago(status.sent_at)}` : ""}.`
          : `Your changes to ${pending === 1 ? "1 person or link" : `${pending} people and links`} wait for the keeper${status.sent_at ? `: sent ${ago(status.sent_at)}` : ""}.`}
    </p>
  );
}

function Relative({ status }: { status: FamilyFolderStatus }) {
  const members = status.members ?? [];
  const keeper = members.find((member) => member.role === "keeper");
  if (status.role === "waiting") {
    return (
      <div className="space-y-4">
        <Panel title="Waiting to be let in" guide="join">
          <p className="max-w-2xl text-sm text-muted-foreground">
            Read this code to your family's keeper, by phone or message. Once they let this computer
            in, the family arrives here by itself.
          </p>
          <p className="font-mono text-2xl tracking-wider">{status.code}</p>
        </Panel>
        <InStep status={status} />
        <GoogleAccount status={status} />
        {status.may_leave && (
          <div className="flex flex-wrap items-center gap-3 text-xs text-faint">
            <span>Asked the wrong family, or turned away? Leave, then ask again.</span>
            <Leave keeper={false} />
          </div>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-5">
      <p className="text-sm">
        {status.role === "removed" ? (
          <>
            This computer was removed from the family: nothing new reaches it. The family stays here
            as it was. To change it as your own, leave the family folder; to be in the family again,
            leave it, then ask your keeper for the invitation.
          </>
        ) : stillToArrive(status) ? (
          <>
            <strong>{status.family || "Your family"}</strong> is on its way here, from its keeper
            {keeper ? `, ${keeper.name}` : ""}. Leave AncesTree running until it has arrived.
            {sendsToTheKeeper(status) && " It can be changed here then."}
          </>
        ) : nothingNewReaches(status) ? (
          <>
            <strong>{status.family || "Your family"}</strong> arrived here from its keeper
            {keeper ? `, ${keeper.name}` : ""}, but nothing new reaches this computer now.
          </>
        ) : (
          <>
            <strong>{status.family || "Your family"}</strong> arrives here from its keeper
            {keeper ? `, ${keeper.name}` : ""}, and is kept in step while AncesTree is on.{" "}
            {sendsToTheKeeper(status)
              ? `${ROLE_HERE[status.role ?? ""] ?? ROLE_HERE.contributor} Until then, you see it here.`
              : sendsWords(status)
                ? "Only your words about people can be added here: they go to the keeper, who looks at them first."
                : "It can't be changed on this computer."}
          </>
        )}
      </p>
      {status.offer_here && <OfferedHere offer={status.offer_here} />}
      {status.handed && <Handed handed={status.handed} />}
      <RoleNote status={status} />
      {(sendsToTheKeeper(status) || sendsWords(status)) && <Sending status={status} />}
      {(status.answers ?? []).length > 0 && <Answers answers={status.answers ?? []} />}
      {status.role !== "removed" && <InStep status={status} />}
      {status.helping && <Helping status={status} helping={status.helping} />}
      <Panel title="The family's computers" guide="yourComputer">
        <Members members={members} keeper={false} />
      </Panel>
      <GoogleAccount status={status} />
      <details className="rounded-lg border border-border p-4 text-sm">
        <summary className="cursor-pointer font-semibold">
          Your keeper sent a new invitation?
        </summary>
        <div className="mt-3 space-y-3">
          <p className="max-w-2xl text-muted-foreground">
            When your keeper moves the family to another Google project, they send a new invitation.
            Paste it here, then sign in to Google again.
          </p>
          <PasteInvitation label="The new invitation" />
        </div>
      </details>
      {status.may_leave && <Leave keeper={false} />}
    </div>
  );
}

/** A computer in a family folder with no Google project to sign in through (0.4.0): one that
 *  kept its family folder before each family had its own project, or whose project can't be
 *  opened here. The keeper gives the project's client file; a relative pastes the invitation. */
function ProjectNeeded({ status }: { status: FamilyFolderStatus }) {
  const keeper = status.setup === "keeper";
  return (
    <div className="space-y-4">
      <Panel
        title={keeper ? "Your family's Google project" : "Your keeper's invitation"}
        guide={keeper ? "project" : "join"}
      >
        <p className="max-w-2xl text-sm text-muted-foreground">
          {keeper ? (
            <>
              Each family signs in to Google through its own Google project. Choose the file Google
              gives for your project's client, then sign in again: the family folder carries on as
              it was.{" "}
              <Link to={guideAt("project")} className="text-link">
                The guide shows how
              </Link>
              .
            </>
          ) : (
            <>
              Each family signs in to Google through its keeper's own Google project. Ask your
              keeper for the family's invitation, paste it here, then sign in again: the family
              carries on as it was.
            </>
          )}
        </p>
        {keeper ? (
          <ChooseClientFile>Choose the client's file…</ChooseClientFile>
        ) : (
          <PasteInvitation label="Your keeper's invitation" />
        )}
      </Panel>
      {status.problem && (
        <p className="text-sm font-medium text-warning" role="status">
          {status.problem}
        </p>
      )}
    </div>
  );
}

/** Settings → You and your family → Family folder: the family on invited
 *  relatives' computers, kept in step through a private folder in the keeper's Google Drive,
 *  encrypted on each computer. */
export function FamilyFolderSection() {
  const folder = useFamilyFolder();
  const status = folder.data;
  const example = useFamilies().data?.families.some((family) => family.open && family.example);
  let body: React.ReactNode;
  if (!status) {
    body = <p className="text-sm text-faint">{folder.isError ? "Can't be reached." : "…"}</p>;
  } else if (example && !status.setup) {
    // The engine refuses one in the example family: said before an invitation is pasted.
    body = (
      <p className="max-w-2xl text-sm">
        This is the example family, made up to look around in, so it has no family folder. To join
        your family's, or start one, first open a family of your own, from this one's name at the
        top.
      </p>
    );
  } else if (status.broken || status.replaced) {
    body = <Stuck status={status} />;
  } else if (!status.available) {
    body = status.setup ? <ProjectNeeded status={status} /> : <NoProject />;
  } else if (!status.email && !status.setup) {
    body = (
      <div className="space-y-4">
        <SignIn status={status} />
        <OtherProject status={status} />
      </div>
    );
  } else if (!status.email) {
    body = (
      <div className="space-y-4">
        {status.moving ? (
          <p className="max-w-2xl text-sm font-medium text-foreground">
            Moving the family folder: sign in with the Google account that's to hold it. Then
            rebuild the family folder there.
          </p>
        ) : (
          <InStep status={status} />
        )}
        <SignIn status={status} />
      </div>
    );
  } else if (!status.setup) {
    body = (
      <div className="space-y-4">
        {status.invited ? (
          <Join />
        ) : (
          !status.project_invited && (
            <>
              <Start />
              <ComeBack />
            </>
          )
        )}
        <OtherProject status={status} />
        <GoogleAccount status={status} />
      </div>
    );
  } else {
    body = status.setup === "keeper" ? <Keeper status={status} /> : <Relative status={status} />;
  }
  return (
    <section className="space-y-4 rounded-xl border border-border bg-card p-5">
      <div className="space-y-1">
        <h2 className="font-semibold">Family folder</h2>
        <p className="max-w-2xl text-sm text-faint">
          Your family's AncesTree on invited relatives' computers, kept in step through a private
          folder in the keeper's Google Drive, reached through the family's own Google project.
          Everything in it is encrypted on each computer: Google keeps the files, but can't read
          them.
        </p>
      </div>
      {body}
      {status?.recovery_code && <RecoverySheet code={status.recovery_code} status={status} />}
    </section>
  );
}
