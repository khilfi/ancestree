import type { UseMutationResult } from "@tanstack/react-query";
import { useCallback } from "react";

type Told<Output> = {
  onSuccess?: (answer: Output) => void;
  onError?: (error: Error) => void;
  onSettled?: () => void;
};

/** A change whose answer is told even once what asked for it has gone. A link removed takes its
 *  row with it as the family is read again, before the change counts as done, and TanStack Query
 *  tells nothing to what's no longer shown: its note never came. */
export function useTold<Output, Input>(mutation: UseMutationResult<Output, Error, Input>) {
  const { mutateAsync } = mutation;
  const mutate = useCallback(
    (input: Input, told: Told<Output> = {}) => {
      void mutateAsync(input)
        .then(told.onSuccess, told.onError ?? (() => {}))
        .finally(told.onSettled);
    },
    [mutateAsync],
  );
  return { ...mutation, mutate };
}
