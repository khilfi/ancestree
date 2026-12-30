import { ChevronDownIcon, ChevronRightIcon, type LucideIcon } from "lucide-react";
import { useFormContext } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { BoxError } from "./boxError";
import { PlaceFields } from "./PlaceFields";
import type { PersonFormValues } from "./personSchema";
import { placeLine } from "./places";

export type PlaceKey = "residence" | "birth_place" | "death_place";
export type FormPlace = PersonFormValues["residence"];
const PARTS = ["address", "town", "district", "state", "postcode", "country"] as const;
/** Another place to fill this one in from, in one click: "Same as where they were born". */
export type Copy = { label: string; place: FormPlace };

/**
 * One of someone's places in their form: titled clearly,
 * with its sign, and folded to one line, "Lot 6259-C … Klang, Selangor · pinned by hand", until
 * it's opened; one is open at a time. Open, it can be filled in from another place in one
 * click, then holds the address, its suggestions and where it is.
 */
export function PlaceBlock({
  name,
  title,
  sign: Sign,
  open,
  onOpen,
  copies,
}: {
  name: PlaceKey;
  title: string;
  sign: LucideIcon;
  open: boolean;
  onOpen: () => void;
  copies: Copy[];
}) {
  const { watch, setValue, formState } = useFormContext<PersonFormValues>();
  const wrong = formState.errors[name];
  // Of the place as a whole, or of the first of its parts.
  const message = wrong?.message ?? PARTS.map((part) => wrong?.[part]?.message).find(Boolean);
  const line = placeLine(watch(name));
  const Chevron = open ? ChevronDownIcon : ChevronRightIcon;
  return (
    <div className="rounded-lg border border-border">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={`${name}-place`}
        onClick={onOpen}
        className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-muted/50"
      >
        <Sign className="size-4 shrink-0 text-faint" />
        <span className="shrink-0 text-sm font-medium text-foreground">{title}</span>
        <span className="min-w-0 flex-1 truncate text-sm text-faint">
          {line || "Not filled in"}
        </span>
        <Chevron className="size-4 shrink-0 text-faint" />
      </button>
      {open && (
        <div id={`${name}-place`} className="space-y-2 border-t border-border p-3">
          {copies.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {copies.map((copy) => (
                <Button
                  key={copy.label}
                  type="button"
                  variant="outline"
                  size="xs"
                  onClick={() => setValue(name, { ...copy.place }, { shouldDirty: true })}
                >
                  {copy.label}
                </Button>
              ))}
            </div>
          )}
          <PlaceFields name={name} label={title} />
        </div>
      )}
      {message && (
        <div className="px-3 pb-2">
          <BoxError id={name} message={message} />
        </div>
      )}
    </div>
  );
}
