import type { UseFormRegister, UseFormReturn } from "react-hook-form";
import type { PersonFormValues } from "./personSchema";

/** What ties a box to the words beneath it, for a screen reader, when something's wrong. */
export function tied(id: string, message: string | undefined) {
  return message ? { "aria-invalid": true, "aria-describedby": `${id}-error` } : {};
}

/** The words beneath a box, read out as they appear. */
export function BoxError({ id, message }: { id: string; message: string | undefined }) {
  if (!message) return null;
  return (
    <p id={`${id}-error`} role="alert" className="text-xs text-destructive">
      {message}
    </p>
  );
}

/** The person form's `register`, each box tied to what's said of it. A place's boxes share the
 *  words beneath their place. */
export function tiedRegister({
  register,
  getFieldState,
  formState,
}: UseFormReturn<PersonFormValues>): UseFormRegister<PersonFormValues> {
  return (name, options) => ({
    ...register(name, options),
    ...tied(name.split(".")[0] ?? name, getFieldState(name, formState).error?.message),
  });
}
