import { type KeyboardEvent, useEffect, useState } from "react";
import { useSearchPeople } from "@/api/queries";
import { useDebounced } from "./useDebounced";

type Found = NonNullable<ReturnType<typeof useSearchPeople>["data"]>[number];

/**
 * People looked for by name as it's typed, for a `Command`'s list, which is given `list`: the
 * first found is pointed at, so Enter picks them. Until what's typed has been answered, Enter
 * picks no one: the list still shows whom fewer letters found. Nor held down, as when it opened
 * the list. `leaveOut`: who isn't offered.
 */
export function useFindPeople(text: string, leaveOut?: (person: Found) => boolean) {
  const typed = text.trim();
  const asked = useDebounced(typed, 150);
  const results = useSearchPeople(asked);
  const people = (results.data ?? []).filter((person) => !leaveOut?.(person));
  const answered = typed === asked && !results.isPlaceholderData;
  // Results arrive after typing, so point at the first one ourselves.
  const first = answered ? (people[0]?.id ?? "") : "";
  const [pointed, setPointed] = useState("");
  useEffect(() => setPointed(first), [first]);
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Enter" && (!answered || event.repeat)) event.preventDefault();
  };
  return { people, results, list: { value: pointed, onValueChange: setPointed, onKeyDown } };
}
