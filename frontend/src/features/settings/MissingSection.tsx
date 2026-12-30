import {
  ArrowDownIcon,
  ArrowUpIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  ExternalLinkIcon,
} from "lucide-react";
import {
  type FocusEvent,
  lazy,
  type ReactNode,
  type RefObject,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { useKeepersAlone } from "@/api/familyFolder";
import { useMapPacks } from "@/api/mapPacks";
import {
  useChildrenOrder,
  useFamilyFacts,
  useFamilyMap,
  useFillIn,
  useGraph,
  useImports,
  usePatchPerson,
  usePerson,
  useUnlink,
} from "@/api/queries";
import type {
  BirthParents,
  FactPerson,
  Graph,
  GraphPerson,
  Located,
  MapPerson,
  ParentLoop,
  Place,
} from "@/api/types";
import { CanEdit, useCanEdit } from "@/app/copy";
import { Failed } from "@/components/Failed";
import { Hint } from "@/components/Hint";
import { PersonAvatar } from "@/components/PersonAvatar";
import { Button } from "@/components/ui/button";
import { GrowingText } from "@/components/ui/growing-text";
import { pinned } from "@/features/map/levels";
import { PlaceFix } from "@/features/map/PlaceFix";
import { drawsWebGL2 } from "@/features/map/webgl";
import {
  type DateParts,
  DatePicker,
  dateInput,
  dateProblem,
  NO_DATE,
} from "@/features/person/DatePicker";
import { PhotoDialog } from "@/features/person/PhotoDialog";
import { MARK } from "@/features/person/PlaceLocation";
import { type Mixup, mixup, movedHome, placeLine } from "@/features/person/places";
import { shortName } from "@/features/tree/words";
import { describeDate } from "@/lib/dates";
import { showError } from "@/lib/notify";
import { lifeYears } from "@/lib/people";
import { askSamePerson } from "@/lib/samePerson";
import { enteredTwice } from "./twice";

const FIRST = 10; // a long list shows this many, then "Show all"

/** Who someone is, so people with the same name can be told apart: "child of Hassan & Mariam". */
function whoIs(graph: Graph, byId: Map<string, GraphPerson>) {
  const parents = new Map<string, string[]>();
  const children = new Map<string, string[]>();
  const spouses = new Map<string, string[]>();
  const add = (map: Map<string, string[]>, key: string, value: string) =>
    map.set(key, [...(map.get(key) ?? []), value]);
  for (const link of graph.links) {
    if (link.type === "spouse") {
      add(spouses, link.source, link.target);
      add(spouses, link.target, link.source);
    } else {
      add(parents, link.target, link.source);
      add(children, link.source, link.target);
    }
  }
  const names = (ids: string[] = []) =>
    ids
      .map((id) => byId.get(id))
      .filter((p): p is GraphPerson => !!p && !p.placeholder)
      .map((p) => shortName(p));
  return (id: string): string => {
    const theirParents = names(parents.get(id));
    if (theirParents.length) return `child of ${theirParents.join(" & ")}`;
    const partners = names(spouses.get(id));
    if (partners.length) return `married to ${partners.join(" & ")}`;
    const kids = names(children.get(id));
    if (kids.length) return `parent of ${kids.slice(0, 3).join(", ")}${kids.length > 3 ? "…" : ""}`;
    return "";
  };
}

/**
 * The keyboard's place in a list that shrinks as you go: a row filled in goes, and the focus with
 * it, back to the top of the window. It goes to the row that takes its place, or to the list's
 * heading after the last one.
 */
function useKeepPlace(own: RefObject<HTMLElement | null>) {
  const had = useRef<{ row: Element; at: number } | null>(null);
  const rows = () => [...(own.current?.querySelectorAll<HTMLElement>("ul > li") ?? [])];
  useEffect(() => {
    const was = had.current;
    if (!was || was.row.isConnected) return;
    had.current = null;
    if (document.activeElement && document.activeElement !== document.body) return;
    const left = rows();
    const next = left[Math.min(was.at, left.length - 1)];
    if (next) next.tabIndex = -1;
    (next ?? own.current?.querySelector("button"))?.focus({ preventScroll: true });
  });
  return {
    onFocus: (event: FocusEvent) => {
      const row = event.target.closest("ul > li");
      had.current = row ? { row, at: rows().indexOf(row as HTMLElement) } : null;
    },
    // A button switched off while its answer is on its way still had it last.
    onBlur: (event: FocusEvent) => {
      if (!event.target.matches(":disabled")) had.current = null;
    },
  };
}

function Section({
  title,
  count,
  done,
  show,
  showing = "Show on the tree",
  children,
}: {
  title: string;
  count: number;
  done: string; // what the empty list says
  show?: string; // the tree, filtered to them
  showing?: string; // what that link says
  children: ReactNode;
}) {
  // Open once there's something in it, which may be a moment after the rest: the map and the
  // family's facts answer later. Then as you leave it, saying it's done once it's emptied.
  const [chosen, setOpen] = useState<boolean | null>(null);
  if (chosen === null && count > 0) setOpen(true);
  const open = chosen === true;
  const own = useRef<HTMLElement>(null);
  const place = useKeepPlace(own);
  return (
    <section ref={own} {...place} className="rounded-xl border border-border bg-card">
      <header className="flex items-center gap-2 px-4 py-3">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((now) => !now)}
          className="flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          {open ? <ChevronDownIcon className="size-4" /> : <ChevronRightIcon className="size-4" />}
          <h2 className="font-semibold">{title}</h2>
          <span
            className={
              count
                ? "rounded-full bg-warning-tint px-2 text-xs text-warning-soft-foreground"
                : "text-success"
            }
          >
            {count ? count : <CheckIcon className="size-4" aria-label="none" />}
          </span>
        </button>
        {show && count > 0 && (
          <Link to={show} className="text-xs text-link hover:underline">
            {showing}
          </Link>
        )}
      </header>
      {open && (
        <div className="border-t border-border px-4 py-2">
          {count === 0 ? <p className="py-1 text-sm text-faint">{done}</p> : children}
        </div>
      )}
    </section>
  );
}

/** A long list: the first ten, then "Show all". */
function Rows<T>({ items, row }: { items: T[]; row: (item: T) => ReactNode }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, FIRST);
  return (
    <>
      <ul className="divide-y divide-border">{shown.map(row)}</ul>
      {items.length > FIRST && (
        <button
          type="button"
          onClick={() => setAll((now) => !now)}
          className="py-2 text-sm text-link hover:underline"
        >
          {all ? "Show fewer" : `Show all ${items.length}`}
        </button>
      )}
    </>
  );
}

function Who({ person, about }: { person: GraphPerson; about: string }) {
  const years = lifeYears(person);
  return (
    <div className="flex min-w-0 flex-1 items-center gap-2">
      <PersonAvatar person={person} size="sm" />
      <div className="min-w-0">
        <div className="truncate font-medium">{person.full_name}</div>
        <div className="truncate text-xs text-faint">
          {[years, about].filter(Boolean).join(" · ")}
        </div>
      </div>
    </div>
  );
}

function Open({ id }: { id: string }) {
  return (
    <Button asChild variant="ghost" size="sm" aria-label="Open their panel">
      <Link to={`/tree?person=${id}&focus=1`}>
        <ExternalLinkIcon />
        Open
      </Link>
    </Button>
  );
}

function GenderRow({ person, about }: { person: GraphPerson; about: string }) {
  const patch = usePatchPerson();
  const set = (gender: "male" | "female") =>
    patch.mutate({ id: person.id, body: { gender } }, { onError: showError });
  return (
    <li className="flex flex-wrap items-center gap-2 py-2">
      <Who person={person} about={about} />
      <CanEdit>
        <Button variant="outline" size="sm" disabled={patch.isPending} onClick={() => set("male")}>
          Man
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={patch.isPending}
          onClick={() => set("female")}
        >
          Woman
        </Button>
      </CanEdit>
      <Open id={person.id} />
    </li>
  );
}

function BirthRow({ person, about }: { person: GraphPerson; about: string }) {
  const patch = usePatchPerson();
  // A date written but not readable, e.g. from a spreadsheet: the picker says what it was.
  const [date, setDate] = useState<DateParts>({
    ...NO_DATE,
    original_text: person.birth_text ?? null,
  });
  const ready = date.year !== null && dateProblem(date) === null;
  const save = () =>
    patch.mutate(
      { id: person.id, body: { birth_date: dateInput(date) } },
      {
        onSuccess: () => toast.success(`${shortName(person)}: born ${describeDate(date)}.`),
        onError: showError,
      },
    );
  return (
    <li className="space-y-1.5 py-2">
      <div className="flex items-center gap-2">
        <Who person={person} about={about} />
        <Open id={person.id} />
      </div>
      <CanEdit>
        <div className="flex flex-wrap items-start gap-2 pl-10">
          <DatePicker
            id={`born-${person.id}`}
            label={`${person.full_name}'s date of birth`}
            value={date}
            onChange={setDate}
          />
          <Button size="sm" disabled={!ready || patch.isPending} onClick={save}>
            Save
          </Button>
        </div>
      </CanEdit>
    </li>
  );
}

/** An arrow with nowhere to go looks switched off, but keeps the keyboard's place: it may be the
 *  one just pressed. */
const ARROW = "aria-disabled:pointer-events-none aria-disabled:opacity-50";

function OrderGroup({
  parents,
  kids,
  unknown,
}: {
  parents: FactPerson[]; // named; none where neither is known
  kids: FactPerson[];
  unknown: string; // the unknown parent they share, where no parent is named
}) {
  const [order, setOrder] = useState(kids);
  const canEdit = useCanEdit();
  const parent = parents[0]?.id ?? unknown;
  const save = useChildrenOrder(parent);
  const move = (index: number, by: number) =>
    setOrder((now) => {
      if (index + by < 0 || index + by >= now.length) return now;
      const next = [...now];
      const [item] = next.splice(index, 1);
      if (item) next.splice(index + by, 0, item);
      return next;
    });
  return (
    <li className="space-y-2 py-2">
      <p className="text-sm">
        Children of{" "}
        <span className="font-medium">
          {parents.map((p) => p.name).join(" & ") || "unknown parents"}
        </span>
        {canEdit ? ", eldest first:" : `: ${order.map((child) => child.name).join(", ")}`}
      </p>
      <CanEdit>
        <ol className="space-y-1 pl-2">
          {order.map((child, index) => (
            <li key={child.id} className="flex items-center gap-2 text-sm">
              <span className="w-5 text-right text-faint tabular-nums">{index + 1}</span>
              <span className="min-w-0 flex-1 truncate">{child.name}</span>
              <Button
                variant="ghost"
                size="icon-xs"
                aria-label={`Move ${child.name} up`}
                aria-disabled={index === 0}
                className={ARROW}
                onClick={() => move(index, -1)}
              >
                <ArrowUpIcon />
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                aria-label={`Move ${child.name} down`}
                aria-disabled={index === order.length - 1}
                className={ARROW}
                onClick={() => move(index, 1)}
              >
                <ArrowDownIcon />
              </Button>
            </li>
          ))}
        </ol>
        <Button
          size="sm"
          disabled={!parent || save.isPending}
          onClick={() =>
            save.mutate(
              order.map((child) => child.id),
              { onSuccess: () => toast.success("Saved the birth order."), onError: showError },
            )
          }
        >
          Save this order
        </Button>
      </CanEdit>
    </li>
  );
}

/** "Ismail is Hassan's parent, Hassan is Ali's, and Ali is Ismail's": each the parent of the
 *  next, the last the first's, through the link to take out. */
export function loopSaid(loop: ParentLoop, name: (id: string) => string): string {
  const { people } = loop;
  const said = people.map((parent, index) => {
    const child = people[(index + 1) % people.length] ?? parent;
    return index === 0
      ? `${name(parent)} is ${name(child)}'s parent`
      : `${name(parent)} is ${name(child)}'s`;
  });
  if (said.length > 1) said[said.length - 1] = `and ${said[said.length - 1]}`;
  return said.join(said.length > 2 ? ", " : " ");
}

/** A loop of parents stored before 0.8.7: someone their own ancestor. The tree is drawn
 *  without its newest link, the likeliest mistake, which this takes out. */
function LoopRow({ loop, byId }: { loop: ParentLoop; byId: Map<string, GraphPerson> }) {
  const unlink = useUnlink();
  const name = (id: string) => byId.get(id)?.full_name ?? "someone";
  const child = loop.people[0] ?? "";
  const parent = loop.people[loop.people.length - 1] ?? child;
  const link = `${name(parent)} as ${name(child)}'s parent`;
  return (
    <li className="space-y-1.5 py-2">
      <p className="text-sm">{loopSaid(loop, name)}.</p>
      <div className="flex flex-wrap items-center gap-2">
        <CanEdit>
          <Button
            variant="outline"
            size="sm"
            disabled={unlink.isPending}
            onClick={() =>
              unlink.mutate(loop.link, {
                onSuccess: () => toast.success(`Taken out: ${link}.`),
                onError: showError,
              })
            }
          >
            Take out {link}
          </Button>
        </CanEdit>
        <Open id={child} />
      </div>
    </li>
  );
}

/** A child with three birth parents, stored before 0.8.7: "Ali has three birth parents:
 *  Hassan, Siti and Yusof", the last linked last, the likeliest mistake, which this takes out. */
function BirthParentsRow({ found, byId }: { found: BirthParents; byId: Map<string, GraphPerson> }) {
  const unlink = useUnlink();
  const name = (id: string) => byId.get(id)?.full_name ?? "someone";
  const many = ["three", "four", "five"][found.parents.length - 3] ?? `${found.parents.length}`;
  const listed = found.parents.map(name);
  const all = `${listed.slice(0, -1).join(", ")} and ${listed.at(-1)}`;
  const link = `${name(found.parents.at(-1) ?? "")} as ${name(found.child)}'s birth parent`;
  return (
    <li className="space-y-1.5 py-2">
      <p className="text-sm">
        {name(found.child)} has {many} birth parents: {all}.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <CanEdit>
          <Button
            variant="outline"
            size="sm"
            disabled={unlink.isPending}
            onClick={() =>
              unlink.mutate(found.link, {
                onSuccess: () => toast.success(`Taken out: ${link}.`),
                onError: showError,
              })
            }
          >
            Take out {link}
          </Button>
        </CanEdit>
        <Open id={found.child} />
      </div>
    </li>
  );
}

function UnknownRow({ id, kids }: { id: string; kids: GraphPerson[] }) {
  const fill = useFillIn(id);
  const canEdit = useCanEdit();
  const [name, setName] = useState("");
  const first = kids[0];
  const submit = () =>
    fill.mutate(
      { person: { full_name: name.trim(), gender: "unknown" }, existing: null },
      {
        onSuccess: (added) => {
          toast.success(`${added.person.full_name} is filled in.`);
          setName("");
        },
        onError: showError,
      },
    );
  return (
    <li className="flex flex-wrap items-center gap-2 py-2">
      <span className="flex size-8 items-center justify-center rounded-full border-2 border-dashed border-input text-faint">
        ?
      </span>
      <span className="min-w-0 flex-1 text-sm">
        The unknown parent of{" "}
        <span className="font-medium">
          {kids.map((kid) => shortName(kid)).join(", ") || "no one"}
        </span>
      </span>
      <CanEdit>
        <GrowingText
          aria-label="Their name"
          placeholder="Their name…"
          className="w-48"
          value={name}
          onChange={(event) => setName(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && name.trim() && !fill.isPending) submit();
          }}
        />
        <Button size="sm" disabled={!name.trim() || fill.isPending} onClick={submit}>
          Fill in
        </Button>
      </CanEdit>
      {first && (
        <Hint
          label={canEdit ? "Or choose someone already in the tree" : "Where they are on the tree"}
        >
          <Button asChild variant="ghost" size="sm">
            <Link to={`/tree?person=${first.id}&focus=1`}>On the tree</Link>
          </Button>
        </Hint>
      )}
    </li>
  );
}

function PhotoRow({ person, about }: { person: GraphPerson; about: string }) {
  const [open, setOpen] = useState(false);
  const detail = usePerson(open ? person.id : null);
  return (
    <li className="flex flex-wrap items-center gap-2 py-2">
      <Who person={person} about={about} />
      <CanEdit>
        <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
          Add a photo
        </Button>
      </CanEdit>
      {open && detail.data && (
        <PhotoDialog person={detail.data} open={open} onOpenChange={setOpen} />
      )}
    </li>
  );
}

function PlaceRow({ person, about }: { person: GraphPerson; about: string }) {
  return (
    <li className="space-y-1.5 py-2">
      <div className="flex items-center gap-2">
        <Who person={person} about={about} />
        <Open id={person.id} />
      </div>
      <CanEdit>
        <div className="pl-10">
          <PlaceFix person={person} field="residence" />
        </div>
      </CanEdit>
    </li>
  );
}

// The person form's small map, a chunk of its own; never in a copy.
const SmallMap =
  import.meta.env.MODE === "viewer" ? null : lazy(() => import("@/features/person/SmallMap"));

/** Someone with an address on the map only about there, at their postcode's area or
 *  their town: its quick fix is the small map, where the pin is dragged or clicked to where it is. */
function ExactRow({
  person,
  located,
  about,
}: {
  person: GraphPerson;
  located: Located;
  about: string;
}) {
  const [open, setOpen] = useState(false);
  const patch = usePatchPerson();
  const packs = useMapPacks(open);
  const webgl2 = useMemo(() => SmallMap !== null && drawsWebGL2(), []);
  const world = packs.data?.packs.find((pack) => pack.first);
  const regions = (packs.data?.packs ?? []).filter((pack) => !pack.first && pack.installed);
  const { place } = located;
  const where = [place.address, place.postcode].filter(Boolean).join(", ");
  // Put where it is, or confirmed where it is: kept as one placed by hand, a pin.
  const put = (point: { lat: number; lon: number }, said: string) => {
    const residence = {
      ...place,
      lat: Number(point.lat.toFixed(6)),
      lon: Number(point.lon.toFixed(6)),
      exact: "hand" as const,
    };
    patch.mutate(
      { id: person.id, body: { residence } },
      { onError: showError, onSuccess: () => toast.success(said) },
    );
  };
  const here =
    located.lat != null && located.lon != null ? { lat: located.lat, lon: located.lon } : null;
  return (
    <li className="space-y-1.5 py-2">
      <div className="flex items-center gap-2">
        <Who person={person} about={[about, where, MARK[located.exact ?? "town"]].join(" · ")} />
        <CanEdit>
          {here && (
            <Button
              variant="outline"
              size="sm"
              disabled={patch.isPending}
              onClick={() =>
                put(here, `${shortName(person)}'s place is confirmed: a pin on the map.`)
              }
            >
              Confirm
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={() => setOpen((now) => !now)}>
            Place it
          </Button>
        </CanEdit>
        <Open id={person.id} />
      </div>
      {open && located.lat != null && located.lon != null && (
        <div className="space-y-1 pl-10 text-xs text-faint">
          {webgl2 && world?.installed && SmallMap ? (
            <Suspense fallback={<div className="h-56 animate-pulse rounded-lg bg-muted" />}>
              <SmallMap
                pin={{ lat: located.lat, lon: located.lon }}
                around={{ lat: located.lat, lon: located.lon, zoom: 13 }}
                exact={located.exact ?? "town"}
                regions={regions}
                online={packs.data?.online ?? false}
                label={shortName(person)}
                onMove={(point) => put(point, `${shortName(person)}'s pin is where you put it.`)}
              />
              <p>Drag the pin, or click where they live.</p>
            </Suspense>
          ) : (
            <p>
              The small map needs the world's map, downloaded in Settings → Map. Or open their
              panel, and type where it is in their form.
            </p>
          )}
        </div>
      )}
    </li>
  );
}

/** Someone's places mixed up, as the form once made easy: a living person with a
 *  place of death, or an address where they were born and none where they live. Its quick fix
 *  moves it home in one click, one Undo step, as the form's question does. */
type Mixed = { person: GraphPerson; entry: MapPerson; wrong: Mixup };

const NO_PLACE = { town: null, address: null, postcode: null } as unknown as Place;

function MovedRow({ person, entry, wrong, about }: Mixed & { about: string }) {
  const patch = usePatchPerson();
  const places = {
    residence: (entry.at_parents ? null : entry.lives?.place) ?? NO_PLACE,
    birth_place: entry.born?.place ?? NO_PLACE,
    death_place: entry.died?.place ?? NO_PLACE,
  };
  const moved = movedHome(places, wrong, NO_PLACE);
  const what = wrong.death
    ? `place of death ${placeLine(places.death_place)}`
    : `address where they were born, ${placeLine(places.birth_place)}`;
  const move = () =>
    patch.mutate(
      {
        id: person.id,
        body: {
          ...(wrong.home ? { residence: moved.residence } : {}),
          ...(moved.birth_place !== places.birth_place ? { birth_place: moved.birth_place } : {}),
          ...(wrong.death ? { death_place: null } : {}),
        },
      },
      {
        onError: showError,
        onSuccess: () =>
          toast.success(
            wrong.home
              ? `${shortName(person)}'s address is where they live now.`
              : `${shortName(person)}'s place of death is cleared.`,
          ),
      },
    );
  return (
    <li className="py-2">
      <div className="flex items-center gap-2">
        <Who person={person} about={[about, what].filter(Boolean).join(" · ")} />
        <CanEdit>
          <Button variant="outline" size="sm" onClick={move} disabled={patch.isPending}>
            {wrong.home ? "Move it to Where they live" : "Clear the place of death"}
          </Button>
        </CanEdit>
        <Open id={person.id} />
      </div>
    </li>
  );
}

/** Who's living, with a place of death; and, of the rest living, who has an address where
 *  they were born and none where they live. As the map answers it. */
export function mixedUp(
  people: MapPerson[],
  byId: Map<string, GraphPerson>,
): { death: Mixed[]; birth: Mixed[] } {
  const death: Mixed[] = [];
  const birth: Mixed[] = [];
  for (const entry of people) {
    const person = byId.get(entry.id);
    if (!person || person.placeholder || person.is_living !== true) continue;
    const places = {
      residence: entry.at_parents ? null : (entry.lives?.place ?? null),
      birth_place: entry.born?.place ?? null,
      death_place: entry.died?.place ?? null,
    };
    const wrong = mixup(places, true);
    if (!wrong) continue;
    (wrong.death ? death : birth).push({ person, entry, wrong });
  }
  return { death, birth };
}

/** Who has an address where they live, but whose place on the map isn't confirmed:
 *  a house found, a street, a postcode's area or a town, about there; at a place of their own,
 *  not their parents'. As the map answers it, in its order. */
export function aboutThere(people: MapPerson[]): { id: string; located: Located }[] {
  return people.flatMap(({ id, lives, at_parents }) => {
    if (!lives || at_parents || !(lives.place.address || lives.place.postcode)) return [];
    return pinned({ exact: lives.exact }) ? [] : [{ id, located: lives }];
  });
}

/** Eighteen or older, by their year of birth: so a place forgotten, for someone shown at their
 *  parents', is listed to fill in. Someone of no known age isn't. */
export function grownUp(person: GraphPerson, thisYear = new Date().getFullYear()): boolean {
  const year = person.born?.year ?? person.birth_year;
  return year != null && thisYear - year >= 18;
}

function share(done: number, all: number): string {
  return `${done} of ${all}`;
}

/** The latest import that left things out: the rest of its gaps are listed below. */
function ImportNote() {
  const imports = useImports();
  const last = imports.data?.find(
    (item) => !item.taken_back_at && item.people_present > 0 && item.left_out.length > 0,
  );
  if (!last) return null;
  const day = new Date(last.imported_at).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
  const things = last.left_out.length === 1 ? "1 thing" : `${last.left_out.length} things`;
  return (
    <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-warning-soft-foreground">
      Your import of {day} ({last.file_name}) left out {things}.{" "}
      <Link to="/settings/import" className="font-medium underline">
        See them
      </Link>
    </p>
  );
}

/**
 * What's missing, Family facts' second tab since 0.9.0, no longer Settings':
 * what the family's record doesn't say yet, each gap with a quick fix. Every fix is one Undo
 * step, and the list shrinks as you go. Nothing is guessed: genders aren't suggested from bin
 * or binti (your decision of 27 Sep 2026).
 */
export function MissingSection() {
  const graph = useGraph();
  const facts = useFamilyFacts(true);
  const map = useFamilyMap();
  const canEdit = useCanEdit(); // where nothing can be changed, only what's missing is said
  const offered = useKeepersAlone() === "offered"; // the keeper's own, until it's answered
  const data = graph.data;
  const lives = map.data;
  const lists = useMemo(() => {
    if (!data) return null;
    // Where they live: only once the map has answered, so nobody is listed wrongly.
    const placed = lives ? new Set(lives.people.filter((p) => p.lives).map((p) => p.id)) : null;
    // Shown at their parents', with no place of their own.
    const atHome = lives
      ? new Set(lives.people.filter((p) => p.at_parents).map((p) => p.id))
      : null;
    const byId = new Map(data.people.map((person) => [person.id, person]));
    const real = data.people.filter((person) => !person.placeholder);
    const byName = (a: GraphPerson, b: GraphPerson) => a.full_name.localeCompare(b.full_name);
    const kidsOf = new Map<string, GraphPerson[]>();
    for (const link of data.links) {
      if (link.type !== "parent") continue;
      const kid = byId.get(link.target);
      if (kid) kidsOf.set(link.source, [...(kidsOf.get(link.source) ?? []), kid]);
    }
    const unlinked = new Set(data.layout.unlinked);
    return {
      about: whoIs(data, byId),
      real,
      gender: real.filter((p) => p.gender === "unknown").sort(byName),
      birth: real.filter((p) => (p.born?.year ?? p.birth_year) == null).sort(byName),
      photo: real.filter((p) => p.photo_version == null).sort(byName),
      place: placed ? real.filter((p) => !placed.has(p.id)).sort(byName) : [],
      grown: atHome ? real.filter((p) => atHome.has(p.id) && grownUp(p)).sort(byName) : [],
      exactly: aboutThere(lives?.people ?? [])
        .flatMap(({ id, located }) => {
          const person = byId.get(id);
          return person && !person.placeholder ? [{ person, located }] : [];
        })
        .sort((a, b) => byName(a.person, b.person)),
      mixed: mixedUp(lives?.people ?? [], byId),
      unknown: data.people
        .filter((p) => p.placeholder)
        .map((p) => ({ id: p.id, kids: kidsOf.get(p.id) ?? [] })),
      unlinked: real.filter((p) => unlinked.has(p.id)).sort(byName),
      twice: enteredTwice(real),
      byId,
      loops: data.layout.loops ?? [],
      crowded: data.layout.three_birth_parents ?? [],
    };
  }, [data, lives]);

  if (graph.isError) {
    return (
      <Failed
        error={graph.error}
        onRetry={() => void graph.refetch()}
        className="text-sm text-destructive"
      />
    );
  }
  if (graph.isPending || !lists) {
    return <p className="text-sm text-faint">Looking for what's missing…</p>;
  }

  const orders = facts.data?.to_fill_in.no_birth_order ?? [];
  const total = lists.real.length;
  return (
    <div className="space-y-4">
      <section className="space-y-1 rounded-xl border border-border bg-card p-5">
        <h2 className="font-semibold">What's missing</h2>
        <p className="max-w-2xl text-sm text-faint">
          {canEdit
            ? "What your family's record doesn't say yet, each with a quick way to fill it in. Every fix can be undone, and nothing is guessed."
            : offered
              ? "What your family's record doesn't say yet. It can't be filled in until your offer of the family is answered."
              : "What your family's record doesn't say yet. It can't be filled in on this computer: if you know any of it, tell the family's keeper."}
        </p>
        <p className="text-sm text-foreground">
          Genders {share(total - lists.gender.length, total)} · birth years{" "}
          {share(total - lists.birth.length, total)} · photos{" "}
          {share(total - lists.photo.length, total)}
          {lives && ` · where they live ${share(total - lists.place.length, total)}`}
          {orders.length > 0 &&
            ` · ${orders.length} ${orders.length === 1 ? "family" : "families"} without a birth order`}
        </p>
        <ImportNote />
      </section>

      {lists.loops.length > 0 && (
        <Section title="A loop of parents" count={lists.loops.length} done="">
          <p className="py-1 text-sm text-faint">
            Someone is recorded as their own ancestor, so one of these links is wrong. The tree is
            drawn without the newest of them, the likeliest mistake
            {canEdit && ": take it out here, or open them and put it right"}.
          </p>
          <ul className="divide-y divide-border">
            {lists.loops.map((loop) => (
              <LoopRow key={loop.link} loop={loop} byId={lists.byId} />
            ))}
          </ul>
        </Section>
      )}

      {lists.crowded.length > 0 && (
        <Section title="A child with three birth parents" count={lists.crowded.length} done="">
          <p className="py-1 text-sm text-faint">
            No one has more than two birth parents, so one of these links is wrong. The newest is
            the likeliest mistake
            {canEdit && ": take it out here, or open them and change its kind, to adoptive, say"}.
          </p>
          <ul className="divide-y divide-border">
            {lists.crowded.map((found) => (
              <BirthParentsRow key={found.link} found={found} byId={lists.byId} />
            ))}
          </ul>
        </Section>
      )}

      <Section
        title="Gender not recorded"
        count={lists.gender.length}
        done="Everyone's gender is recorded."
        show="/tree?gender=unknown"
      >
        <Rows
          items={lists.gender}
          row={(person) => (
            <GenderRow key={person.id} person={person} about={lists.about(person.id)} />
          )}
        />
      </Section>

      <Section
        title="No date of birth"
        count={lists.birth.length}
        done="Everyone has a date of birth, even if only a year."
        show="/tree?missing=year"
      >
        <Rows
          items={lists.birth}
          row={(person) => (
            <BirthRow key={person.id} person={person} about={lists.about(person.id)} />
          )}
        />
      </Section>

      <Section
        title="Birth order not known"
        count={orders.length}
        done="Every family's children are in order."
      >
        <ul className="divide-y divide-border">
          {orders.map((group) => (
            <OrderGroup
              key={group.children.map((c) => c.id).join()}
              parents={group.parents}
              kids={group.children}
              unknown={
                lists.unknown.find(({ kids }) => kids.some((k) => k.id === group.children[0]?.id))
                  ?.id ?? ""
              }
            />
          ))}
        </ul>
      </Section>

      <Section
        title="Unknown parents"
        count={lists.unknown.length}
        done="No unknown parents: everyone's parents are named or not recorded at all."
      >
        <Rows
          items={lists.unknown}
          row={(item) => <UnknownRow key={item.id} id={item.id} kids={item.kids} />}
        />
      </Section>

      <Section
        title="No photo"
        count={lists.photo.length}
        done="Everyone has a photo."
        show="/tree?missing=photo"
      >
        <Rows
          items={lists.photo}
          row={(person) => (
            <PhotoRow key={person.id} person={person} about={lists.about(person.id)} />
          )}
        />
      </Section>

      <Section
        title="Where they live not recorded"
        count={lists.place.length}
        done="Everyone has a place they live, and is on the map."
        show="/map"
        showing="Open the map"
      >
        <Rows
          items={lists.place}
          row={(person) => (
            <PlaceRow key={person.id} person={person} about={lists.about(person.id)} />
          )}
        />
      </Section>

      <Section
        title="Grown-ups shown at their parents'"
        count={lists.grown.length}
        done="No grown-up is shown at their parents' for want of a place of their own."
      >
        <Rows
          items={lists.grown}
          row={(person) => (
            <PlaceRow key={person.id} person={person} about={lists.about(person.id)} />
          )}
        />
      </Section>

      <Section
        title="Not confirmed on the map"
        count={lists.exactly.length + lists.mixed.birth.length}
        done="Everyone with an address is confirmed on the map where they live: a pin."
      >
        <Rows
          items={lists.mixed.birth}
          row={(mixed) => (
            <MovedRow key={mixed.person.id} {...mixed} about={lists.about(mixed.person.id)} />
          )}
        />
        <Rows
          items={lists.exactly}
          row={({ person, located }) => (
            <ExactRow
              key={person.id}
              person={person}
              located={located}
              about={lists.about(person.id)}
            />
          )}
        />
      </Section>

      <Section
        title="Not linked to anyone"
        count={lists.unlinked.length}
        done="Everyone is linked to someone."
      >
        <Rows
          items={lists.unlinked}
          row={(person) => (
            <li key={person.id} className="flex items-center gap-2 py-2">
              <Who person={person} about="" />
              <Open id={person.id} />
            </li>
          )}
        />
      </Section>

      <Section
        title="Possibly entered twice"
        count={lists.twice.length}
        done="No one seems to be in the tree twice."
      >
        <p className="py-1 text-sm text-faint">
          The same name, and birth years close or not known.
          {canEdit &&
            " If two are one person, Same person as… makes them one, and Undo takes it back."}
        </p>
        <Rows
          items={lists.twice}
          row={([keep, other]) => (
            <li key={`${keep.id}+${other.id}`} className="flex flex-wrap items-center gap-2 py-2">
              <Who person={keep} about={lists.about(keep.id)} />
              <Who person={other} about={lists.about(other.id)} />
              <CanEdit>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => askSamePerson(keep.id, other.id)}
                >
                  Same person as…
                </Button>
              </CanEdit>
            </li>
          )}
        />
      </Section>
    </div>
  );
}
