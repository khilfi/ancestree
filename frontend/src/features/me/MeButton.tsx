import { ChevronDownIcon, UserRoundIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import {
  TREE_DEFAULTS,
  useMe,
  usePerson,
  useSaveTreeSettings,
  useSetMe,
  useTreeSettings,
} from "@/api/queries";
import type { TreeSettings } from "@/api/types";
import { Hint } from "@/components/Hint";
import { PersonAvatar } from "@/components/PersonAvatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { withView } from "@/features/tree/filters";
import { shortName } from "@/features/tree/words";
import { showError } from "@/lib/notify";
import { MeDialog } from "./MeDialog";

type Colours = TreeSettings["colours"];
const BEFORE = "ancestree:colours-before-closeness";

/** The tree's colours before closeness, to give back as it's unticked, or by branch where none
 *  are known: this browser's own, as folds are. */
function coloursBefore(): Colours {
  try {
    const kept = window.localStorage.getItem(BEFORE);
    return (["branch", "generation", "off"] as const).find((each) => each === kept) ?? "branch";
  } catch {
    return "branch"; // private windows and blocked storage: the default will do
  }
}

function keepColours(colours: Colours): void {
  try {
    window.localStorage.setItem(BEFORE, colours);
  } catch {
    // Not remembered this time; nothing else depends on it.
  }
}

/**
 * "Me" in the top bar, Me's one place. Until you've chosen who you are,
 * it asks; then it shows your name, and its menu opens your panel, asks how someone is related
 * to you, colours the tree by how close everyone is to you, chooses again, and forgets who you
 * are. Someone chosen who is in the Trash now is said, with the same two last.
 */
export function MeButton() {
  const me = useMe().data?.person ?? null;
  const person = usePerson(me);
  const setMe = useSetMe();
  const [choosing, setChoosing] = useState(false);
  const navigate = useNavigate();
  const params = new URLSearchParams(useLocation().search);
  const settings = useTreeSettings();
  const save = useSaveTreeSettings();
  const current: TreeSettings = settings.data ?? TREE_DEFAULTS;
  // Chosen here or in the tree's own Colour by, to go back to from closeness.
  const chosen = settings.data?.colours;
  useEffect(() => {
    if (chosen && chosen !== "closeness") keepColours(chosen);
  }, [chosen]);

  // The button is another once you've chosen, or forgotten: the focus, gone with the one that was
  // pressed, goes to it. Not as the app opens, when nothing here was pressed.
  const button = useRef<HTMLButtonElement>(null);
  const pressed = useRef(false);
  const shown = person.data ? me : null;
  // biome-ignore lint/correctness/useExhaustiveDependencies: looked for again as who you are changes
  useEffect(() => {
    if (!pressed.current) return;
    pressed.current = false;
    // Once more for the dialog you chose in, still closing.
    const looks = [0, 400].map((ms) =>
      setTimeout(() => {
        const now = document.activeElement;
        if (!now || now === document.body) button.current?.focus();
      }, ms),
    );
    return () => looks.forEach(clearTimeout);
  }, [shown]);
  const choose = () => {
    pressed.current = true;
    setChoosing(true);
  };

  const forget = () => {
    pressed.current = true;
    setMe.mutate(null, {
      onSuccess: () => toast.success("Forgotten. Nothing says “your” now."),
      onError: showError,
    });
  };
  const again = (
    <>
      <DropdownMenuSeparator />
      <DropdownMenuItem onSelect={choose}>I'm someone else…</DropdownMenuItem>
      <DropdownMenuItem disabled={setMe.isPending} onSelect={forget}>
        Forget who I am
      </DropdownMenuItem>
    </>
  );

  if (me && person.isError) {
    // The person chosen isn't in the tree any more: "Me" is off until they're back.
    return (
      <>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              ref={button}
              variant="ghost"
              size="sm"
              aria-label="Me: not in the tree any more"
            >
              <UserRoundIcon />
              Me
              <ChevronDownIcon className="max-md:hidden" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-64">
            <DropdownMenuLabel className="font-normal text-warning">
              The person you chose isn't in the tree any more, perhaps in the Trash. "Me" is off
              until they're back or you choose again.
            </DropdownMenuLabel>
            {again}
          </DropdownMenuContent>
        </DropdownMenu>
        <MeDialog open={choosing} onOpenChange={setChoosing} />
      </>
    );
  }

  if (!me || !person.data) {
    return (
      <>
        <Hint label={"Choose which person you are: panels then say what everyone is to you"}>
          <Button ref={button} variant="ghost" size="sm" onClick={choose}>
            <UserRoundIcon />
            Me
          </Button>
        </Hint>
        <MeDialog open={choosing} onOpenChange={setChoosing} />
      </>
    );
  }

  const you = person.data;
  const go = (next: Record<string, string>) => navigate(`/tree?${withView(params, next)}`);
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            ref={button}
            variant="ghost"
            size="sm"
            // Below 1024 pixels, no wider than leaves the family's name its first letters beside
            // In step, at 800 too: a longer name is shortened, whole in its own name.
            className="max-w-36 max-lg:max-w-28"
            aria-label={`Me: ${you.full_name}`}
          >
            <PersonAvatar person={you} size="sm" className="size-5 text-xs" />
            {/* On a phone, the photo circle alone. */}
            <span className="truncate max-md:hidden">{shortName(you)}</span>
            <ChevronDownIcon className="max-md:hidden" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-64">
          <DropdownMenuLabel className="font-normal text-faint">
            You're <span className="font-medium text-foreground">{you.full_name}</span>
          </DropdownMenuLabel>
          <DropdownMenuItem onSelect={() => go({ person: me, focus: "1" })}>
            Open my panel
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => go({ person: me, relate: "pick" })}>
            How is someone related to me?
          </DropdownMenuItem>
          <DropdownMenuCheckboxItem
            checked={current.colours === "closeness"}
            onCheckedChange={(on) =>
              save.mutate({ colours: on ? "closeness" : coloursBefore() }, { onError: showError })
            }
          >
            Colour by closeness to me
          </DropdownMenuCheckboxItem>
          {again}
        </DropdownMenuContent>
      </DropdownMenu>
      <MeDialog open={choosing} onOpenChange={setChoosing} />
    </>
  );
}
