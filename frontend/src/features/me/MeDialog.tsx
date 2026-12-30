import { useState } from "react";
import { toast } from "sonner";
import { useSetMe } from "@/api/queries";
import { useCopy } from "@/app/copy";
import { PersonAvatar } from "@/components/PersonAvatar";
import {
  Command,
  CommandEmpty,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { showError } from "@/lib/notify";
import { lifeYears } from "@/lib/people";
import { useFindPeople } from "@/lib/useFindPeople";

/**
 * "Which person are you?": the first thing "Me" asks. Nothing says "your" until
 * you've chosen yourself here.
 */
export function MeDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [text, setText] = useState("");
  const copy = useCopy(); // a view-only copy: each viewer's own choice
  const { people, results, list } = useFindPeople(text, (person) => person.placeholder);
  const setMe = useSetMe();

  function choose(id: string, name: string) {
    setMe.mutate(id, {
      onSuccess: () => {
        toast.success(`You're ${name}.`, {
          description: "Every panel now says what that person is to you.",
        });
        setText("");
        onOpenChange(false);
      },
      onError: showError,
    });
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Which person are you?</DialogTitle>
          <DialogDescription>
            Choose yourself in the family. Every panel then says what that person is to you, like
            "your pak long", and the tree can colour everyone by how close they are to you.{" "}
            {copy
              ? "It's kept in this browser only, and Me changes it any time."
              : "Me, at the top right, changes or forgets it any time."}
          </DialogDescription>
        </DialogHeader>
        <Command shouldFilter={false} className="rounded-lg border" {...list}>
          <CommandInput
            autoFocus
            aria-label="Search for yourself"
            placeholder="Type your name…"
            value={text}
            onValueChange={setText}
          />
          <CommandList label="People">
            <CommandEmpty>
              {results.isFetching ? "Searching…" : "No one by that name."}
            </CommandEmpty>
            {people.map((person) => (
              <CommandItem
                key={person.id}
                value={person.id}
                disabled={setMe.isPending}
                onSelect={() => choose(person.id, person.nickname || person.full_name)}
              >
                <PersonAvatar person={person} size="sm" />
                <span className="min-w-0 flex-1 truncate">
                  {person.full_name}
                  {person.nickname && <span className="text-faint"> “{person.nickname}”</span>}
                </span>
                <span className="text-xs text-faint">{lifeYears(person)}</span>
              </CommandItem>
            ))}
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
