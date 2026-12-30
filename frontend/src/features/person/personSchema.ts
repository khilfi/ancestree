import type { PersonDetail, PersonInput, Place } from "@/api/types";
import { z } from "@/lib/schema";
import { dateInput, datePartsSchema, partsOf } from "./DatePicker";

// A place as the form holds it: the address in one line, and the rest it's filled in
// with, every part optional; where it is and how exactly, from a suggestion chosen.
const place = z.object({
  address: z.string(),
  town: z.string(),
  district: z.string(),
  state: z.string(),
  postcode: z.string(),
  country: z.string(),
  lat: z.number().nullable(),
  lon: z.number().nullable(),
  exact: z.enum(["spot", "street", "postcode", "town", "hand"]).nullable(),
});

/** Someone's name: needed, and with something in it to see, as the backend has it too. */
export const nameField = z
  .string()
  .trim()
  .regex(/[^\p{Cc}\p{Cf}\s]/u, "A name is needed.");

/** The form mirrors the backend's PersonInput; the backend has the final say (dates, blanks). */
export const personSchema = z.object({
  full_name: nameField,
  nickname: z.string(),
  title: z.string(),
  name_jawi: z.string(),
  gender: z.enum(["male", "female", "unknown"]),
  birth_date: datePartsSchema,
  birth_place: place,
  death_date: datePartsSchema,
  death_place: place,
  burial_place: z.string(),
  residence: place,
  // With no place of their own: their parents' (""), their mother's, their father's, or
  // elsewhere.
  lives_with: z.enum(["", "mother", "father", "elsewhere"]),
  living: z.enum(["auto", "living", "deceased"]),
  occupation: z.string(),
  notes: z
    .string()
    .max(5000, "Keep notes under 5,000 characters; the life story is for longer text."),
});

export type PersonFormValues = z.infer<typeof personSchema>;

export function placeValues(value: Place | null | undefined): PersonFormValues["residence"] {
  return {
    address: value?.address ?? "",
    town: value?.town ?? "",
    district: value?.district ?? "",
    state: value?.state ?? "",
    postcode: value?.postcode ?? "",
    country: value?.country ?? "Malaysia",
    lat: value?.lat ?? null,
    lon: value?.lon ?? null,
    exact: value?.exact ?? null,
  };
}

export function formValues(person?: PersonDetail): PersonFormValues {
  return {
    full_name: person?.full_name ?? "",
    nickname: person?.nickname ?? "",
    title: person?.title ?? "",
    name_jawi: person?.name_jawi ?? "",
    gender: person?.gender ?? "unknown",
    birth_date: partsOf(person?.birth_date?.value),
    birth_place: placeValues(person?.birth_place),
    death_date: partsOf(person?.death_date?.value),
    death_place: placeValues(person?.death_place),
    burial_place: person?.burial_place ?? "",
    residence: placeValues(person?.residence),
    lives_with: person?.lives_with ?? "",
    living: person?.living == null ? "auto" : person.living ? "living" : "deceased",
    occupation: person?.occupation ?? "",
    notes: person?.notes ?? "",
  };
}

function same(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || !a || !b) return false;
  const [one, other] = [a as Record<string, unknown>, b as Record<string, unknown>];
  return Object.keys({ ...one, ...other }).every((key) => same(one[key], other[key]));
}

/** What the form changed since it opened, over the person as they are now; the rest as it is
 *  now. A date or a place is taken whole. */
export function changedOver(
  values: PersonFormValues,
  opened: PersonFormValues,
  now: PersonFormValues,
): PersonFormValues {
  const changed = Object.entries(values).filter(
    ([field, value]) => !same(value, opened[field as keyof PersonFormValues]),
  );
  return { ...now, ...Object.fromEntries(changed) };
}

/** Blank fields go as "" and places as typed: the backend turns both into "unknown". Dates go
 *  as their parts. */
export function toInput(values: PersonFormValues): PersonInput {
  return {
    ...values,
    birth_date: dateInput(values.birth_date),
    death_date: dateInput(values.death_date),
    living: values.living === "auto" ? null : values.living === "living",
    lives_with: values.lives_with || null,
  };
}
