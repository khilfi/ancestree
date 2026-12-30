import { ListIcon } from "lucide-react";
import {
  lazy,
  type ReactNode,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useKeepersAlone } from "@/api/familyFolder";
import { megabytes, useFetchPack, useMapPacks } from "@/api/mapPacks";
import {
  useFamilyMap,
  useGraph,
  usePutPin,
  useRemovePin,
  useSampleGraph,
  useSampleMap,
  useTreeSettings,
} from "@/api/queries";
import type { AtParents, GraphPerson, MapTown, Place } from "@/api/types";
import { useCanEdit, useCopy } from "@/app/copy";
import { CouldNotLoad } from "@/app/StartAdvice";
import { LoadingView } from "@/components/Loading";
import { Button } from "@/components/ui/button";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { TOOL_SELECT, ViewHead, ViewToolbar } from "@/components/ViewToolbar";
import { ClosenessKey } from "@/features/me/ClosenessKey";
import { useMeId } from "@/features/me/useMeId";
import { PersonPanel } from "@/features/person/PersonPanel";
import { usePanelWidth } from "@/features/person/panelWidth";
import { useMoveToTrash } from "@/features/person/useMoveToTrash";
import { FilterChips, FilterMenu } from "@/features/tree/FilterMenu";
import { applyFilter, readView, withView, writeView } from "@/features/tree/filters";
import { colourer } from "@/features/tree/toFlow";
import { useNarrow, useTouch } from "@/lib/media";
import { holdList, listMoved } from "@/lib/notesBeside";
import { showError } from "@/lib/notify";
import { formatPlace } from "@/lib/people";
import { onPlane } from "./geo";
import { type Spot, stateOf } from "./levels";
import { MapCanvas, type MapTarget, type Move } from "./MapCanvas";
import type { PlaceField } from "./PlaceFix";
import { listBeside, WhereList } from "./WhereList";

// Which places the map shows, as its address says them: where they live by default.
const BY: Record<PlaceField, string> = { residence: "", birth_place: "born" };

import { drawnFromPacks, drawsWebGL2 } from "./webgl";

function Message({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full items-center justify-center p-8 text-center text-faint">
      <div className="max-w-md space-y-2">{children}</div>
    </div>
  );
}

const NO_TOWNS: MapTown[] = [];
// MapLibre and its map, in the app alone: a copy keeps its own light drawing, so its
// one file never carries them.
const MapLibreCanvas =
  import.meta.env.MODE === "viewer" ? null : lazy(() => import("./MapLibreCanvas"));

/**
 * The map: where the family lives, or was born, with the same side
 * panel as the tree. Which places, Moves and the tree's filters are in the address, so Back
 * undoes them. `?sample=2000` shows the made-up family, spread over real towns, in a
 * development build alone.
 */
export function MapPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const narrow = useNarrow();
  const width = usePanelWidth(); // the panel as wide as it was last
  const touch = useTouch();
  const inApp = useCopy() === null;
  const canEdit = useCanEdit();
  const pinsHere = useKeepersAlone(canEdit) === null; // put by hand by the family's keeper alone
  // A test page's, in a development build alone, as `sampleSize` reads it for the timeline.
  const sample = import.meta.env.DEV
    ? Math.min(5000, Math.max(0, Number(params.get("sample")) || 0))
    : 0;
  const realGraph = useGraph(sample === 0);
  const madeGraph = useSampleGraph(sample || 10, sample > 0);
  const realMap = useFamilyMap(sample === 0);
  const madeMap = useSampleMap(sample || 10, sample > 0);
  const graph = sample ? madeGraph : realGraph;
  const map = sample ? madeMap : realMap;
  const selectedId = sample ? null : params.get("person");
  const view = readView(params);
  const field: PlaceField = params.get("by") === "born" ? "birth_place" : "residence";
  const showMoves = params.get("moves") === "1";
  const own = useMemo(
    () => ({
      ...(field !== "residence" ? { by: BY[field] } : {}),
      ...(showMoves ? { moves: "1" } : {}),
      ...(sample ? { sample: String(sample) } : {}),
    }),
    [field, showMoves, sample],
  );
  // The map's own choices go along with every change of address; an empty one is dropped.
  const go = (next: Record<string, string>) =>
    setParams(
      withView(
        params,
        Object.fromEntries(Object.entries({ ...own, ...next }).filter(([, value]) => value)),
      ),
    );
  const select = (id: string) => go({ person: id });
  const close = () => go({});
  const moveToTrash = useMoveToTrash(close, select);
  const [listOpen, setListOpen] = useState(!narrow);
  // The place list sits beside the map where that leaves the map room enough, and otherwise
  // over the map. There, it gives way when someone's panel opens, and comes back as it
  // closes.
  const [areaWidth, setAreaWidth] = useState(0);
  const area = useCallback((element: HTMLDivElement | null) => {
    if (!element) return;
    const measure = () => setAreaWidth(element.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const beside = listBeside(areaWidth);
  const gaveWay = useRef(false);
  const panelOpen = selectedId !== null;
  useEffect(() => {
    if (!areaWidth) return;
    if (panelOpen && !beside && listOpen && !gaveWay.current) {
      gaveWay.current = true;
      setListOpen(false);
    } else if (!panelOpen && gaveWay.current) {
      gaveWay.current = false;
      setListOpen(true);
    }
  }, [panelOpen, beside, listOpen, areaWidth]);
  // The notes stand clear of the list (D103), wherever the map's area leaves it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: the area's width moves it
  useEffect(listMoved, [areaWidth]);

  const settings = useTreeSettings();
  const colours = sample ? "branch" : (settings.data?.colours ?? "branch");
  const meId = useMeId();
  const me = sample ? null : meId;
  const viewKey = writeView(view).toString();
  const family = graph.data;
  // biome-ignore lint/correctness/useExhaustiveDependencies: viewKey stands for the view
  const kept = useMemo(() => (family ? applyFilter(family, view.filter) : null), [family, viewKey]);
  const hideOthers = view.filter.others === "hidden";
  const colourOf = useMemo(
    () => (family ? colourer(family, colours, me) : () => null),
    [family, colours, me],
  );
  const people = useMemo(
    () => new Map((family?.people ?? []).map((person) => [person.id, person])),
    [family],
  );
  // Each one's generation on the rings: a bundle's eldest, among those with no birth date.
  const generationOf = useCallback((id: string) => family?.layout.seats[id]?.generation, [family]);

  // Everyone the filter shows, where their place is, and those it can't place.
  const found = useMemo(() => {
    const spots: Spot[] = [];
    const moves: Move[] = [];
    const rough: { person: GraphPerson; place: Place }[] = [];
    const missing: GraphPerson[] = [];
    const unfound: { person: GraphPerson; place: Place }[] = [];
    const atParents = new Map<string, AtParents["whose"]>(); // with no place of their own
    for (const entry of map.data?.people ?? []) {
      const person = people.get(entry.id);
      if (!person || (hideOthers && kept && !kept.has(entry.id))) continue;
      const located = field === "residence" ? entry.lives : entry.born;
      if (field === "residence" && entry.at_parents) atParents.set(entry.id, entry.at_parents);
      if (!located) {
        missing.push(person);
        continue;
      }
      if (located.lat == null || located.lon == null) {
        unfound.push({ person, place: located.place });
        continue;
      }
      const [x, y] = onPlane(located.lat, located.lon);
      // A location of its own is never rough, whatever its town is found as.
      const isRough = !located.exact && (located.found === "state" || located.found === "country");
      spots.push({
        id: entry.id,
        x,
        y,
        place: located.name ?? located.place.town ?? located.country,
        district: located.district ?? null,
        state: stateOf(located.country, located.state),
        country: located.country,
        rough: isRough,
        exact: located.exact ?? null,
        // A house's name, and a bundle's card's: only where they live.
        address: field === "residence" ? (located.place.address ?? null) : null,
      });
      if (isRough) rough.push({ person, place: located.place });
      const { lives, born } = entry;
      if (lives?.lat != null && lives.lon != null && born?.lat != null && born.lon != null) {
        const [fx, fy] = onPlane(born.lat, born.lon);
        const [tx, ty] = onPlane(lives.lat, lives.lon);
        if (Math.hypot(tx - fx, ty - fy) > 0.5) {
          moves.push({ id: entry.id, from: { x: fx, y: fy }, to: { x: tx, y: ty } });
        }
      }
    }
    missing.sort((a, b) => a.full_name.localeCompare(b.full_name));
    return { spots, moves, rough, missing, unfound, atParents };
  }, [map.data, people, field, hideOthers, kept]);

  // Brought into view: a state or town chosen in the list, or someone found by search.
  const [target, setTarget] = useState<MapTarget | null>(null);
  const show = useCallback((ids: string[]) => setTarget({ ids, nonce: Date.now() }), []);
  const focusId = params.has("focus") ? selectedId : null;
  useEffect(() => {
    if (!focusId || !map.data) return;
    show([focusId]);
    setParams(
      (now) => {
        const next = new URLSearchParams(now);
        next.delete("focus");
        return next;
      },
      { replace: true },
    );
  }, [focusId, map.data, show, setParams]);

  // The world's pack of OpenStreetMap's tiles comes the first time the map opens. A copy
  // keeps its own light drawing, and the made-up family needs none.
  const packs = useMapPacks(inApp);
  const fetchPack = useFetchPack();
  const asked = useRef(false);
  useEffect(() => {
    if (asked.current || !packs.data || sample) return;
    const wanted = packs.data.packs.filter(
      (pack) => pack.first && !pack.installed && !pack.fetching && !pack.error,
    );
    asked.current = true;
    for (const pack of wanted) fetchPack.mutate(pack.key);
  }, [packs.data, fetchPack, sample]);
  const coming = packs.data?.packs.find((pack) => pack.first && pack.fetching);
  // MapLibre draws the map from the packs once the world's is here, where the web view
  // can: WebGL 2. Elsewhere, and in a copy, today's map.
  const [cannotDraw, setCannotDraw] = useState(false);
  const canDraw = useMemo(() => drawsWebGL2(), []);
  const world = packs.data?.packs.find((pack) => pack.first);
  const detailed = drawnFromPacks({
    inCopy: !inApp,
    worldHere: world?.installed === true,
    webgl2: canDraw,
    failed: cannotDraw,
  });
  const regionKeys = (packs.data?.packs ?? [])
    .filter((pack) => !pack.first && pack.installed)
    .map((pack) => pack.key)
    .join(",");
  // biome-ignore lint/correctness/useExhaustiveDependencies: regionKeys stands for the regions here
  const regions = useMemo(
    () => (packs.data?.packs ?? []).filter((pack) => !pack.first && pack.installed),
    [regionKeys],
  );

  // Putting a place on the map by hand: click where it is.
  const [placing, setPlacing] = useState<Place | null>(null);
  const putPin = usePutPin();
  const removePin = useRemovePin();
  const place = (point: { lat: number; lon: number }) => {
    if (!placing) return;
    putPin.mutate({ ...placing, ...point }, { onError: showError });
    setPlacing(null);
  };

  let content: ReactNode;
  if (graph.isPending || map.isPending) {
    content = <LoadingView label="Loading the map…" view="map" />;
  } else if (graph.isError || map.isError) {
    content = (
      <Message>
        <CouldNotLoad
          what="the map"
          error={graph.error ?? map.error}
          onRetry={() => {
            if (graph.isError) void graph.refetch();
            if (map.isError) void map.refetch();
          }}
        />
      </Message>
    );
  } else {
    const list = (
      <WhereList
        field={field}
        spots={found.spots}
        people={people}
        rough={found.rough}
        missing={found.missing}
        unfound={found.unfound}
        atParents={found.atParents}
        pins={map.data?.pins ?? []}
        editable={canEdit && !sample}
        pinsHere={canEdit && pinsHere && !sample}
        onShow={show}
        onSelect={sample ? () => {} : select}
        onPlace={setPlacing}
        onRemovePin={(pin) => removePin.mutate(pin, { onError: showError })}
      />
    );
    // What both drawings show, and today's own.
    const drawn = {
      spots: found.spots,
      moves: showMoves ? found.moves : null,
      people,
      colourOf,
      faded: hideOthers ? null : kept,
      selectedId,
      onSelect: sample ? undefined : select,
      target,
      placing: placing ? formatPlace(placing) || placing.country : null,
      onPlace: place,
      onCancelPlace: () => setPlacing(null),
      generationOf,
    };
    const todaysMap = <MapCanvas {...drawn} towns={map.data?.towns ?? NO_TOWNS} />;
    content = (
      <div className="flex h-full flex-col bg-background">
        {/* The toolbar and the bars under it: Family facts starts below them. */}
        <ViewHead>
          <ViewToolbar label="The map's tools">
            <span className="flex items-center gap-2 text-muted-foreground">
              Show
              <Select
                value={field}
                onValueChange={(value) =>
                  go({
                    ...(selectedId ? { person: selectedId } : {}),
                    by: BY[value as PlaceField],
                  })
                }
              >
                <SelectTrigger size="sm" className={TOOL_SELECT} aria-label="Which places">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="residence">Where they live</SelectItem>
                  <SelectItem value="birth_place">Where they were born</SelectItem>
                </SelectContent>
              </Select>
            </span>
            {/* biome-ignore lint/a11y/noLabelWithoutControl: the switch inside is the control */}
            <label className="flex items-center gap-2 text-muted-foreground">
              <Switch
                checked={showMoves}
                onCheckedChange={(on) =>
                  go({ ...(selectedId ? { person: selectedId } : {}), moves: on ? "1" : "" })
                }
              />
              Moves
            </label>
            {family && (
              <FilterMenu
                graph={family}
                filter={view.filter}
                onChange={(filter) => setParams((now) => writeView({ ...view, filter }, now))}
                selectedId={selectedId}
              />
            )}
            <span className="text-xs text-faint">
              {touch ? "Pinch to zoom · drag to move" : "Scroll to zoom · drag to move"}
            </span>
            {coming && (
              <span className="text-xs text-faint" role="status">
                Fetching the map's detail: {megabytes(coming.done)} of {megabytes(coming.size)}
              </span>
            )}
            <Button
              variant={listOpen ? "secondary" : "outline"}
              size="sm"
              className="ml-auto"
              onClick={() => setListOpen((now) => !now)}
              aria-pressed={listOpen}
            >
              <ListIcon />
              {found.spots.length} placed
            </Button>
          </ViewToolbar>
          {!sample && colours === "closeness" && (
            <div className="shrink-0 border-b border-border bg-card px-3 py-1.5">
              <ClosenessKey chosen={me !== null} />
            </div>
          )}
          {family && (
            <div className="shrink-0 border-b border-border bg-card px-3 py-1.5 empty:hidden">
              <FilterChips
                graph={family}
                filter={view.filter}
                onChange={(filter) => setParams((now) => writeView({ ...view, filter }, now))}
                shown={kept ? [...kept].filter((id) => !people.get(id)?.placeholder).length : null}
              />
            </div>
          )}
        </ViewHead>
        <div ref={area} className="relative flex min-h-0 flex-1">
          <div className="relative min-w-0 flex-1">
            {detailed && MapLibreCanvas ? (
              // Today's map while MapLibre's own code comes.
              <Suspense fallback={todaysMap}>
                <MapLibreCanvas
                  {...drawn}
                  regions={regions}
                  online={packs.data?.online === true}
                  onCannotDraw={() => setCannotDraw(true)}
                />
              </Suspense>
            ) : (
              todaysMap
            )}
          </div>
          {listOpen &&
            (narrow ? (
              <div className="absolute inset-0 z-10 overflow-y-auto bg-card">{list}</div>
            ) : beside ? (
              <div
                ref={holdList}
                className="w-72 shrink-0 overflow-y-auto border-l border-border bg-card"
              >
                {list}
              </div>
            ) : (
              // Over the map, at its side, where beside it would leave the map too little.
              <div
                ref={holdList}
                className="absolute inset-y-0 right-0 z-10 w-72 max-w-full overflow-y-auto border-l border-border bg-card shadow-lg"
              >
                {list}
              </div>
            ))}
        </div>
      </div>
    );
  }

  const panel = selectedId && (
    <PersonPanel
      key={selectedId}
      personId={selectedId}
      onSelect={select}
      onClose={close}
      onDelete={moveToTrash}
      onFindRelationship={(id) =>
        navigate(`/tree?${withView(params, { person: id, relate: "pick" })}`)
      }
    />
  );

  if (narrow) {
    // A phone: the panel takes the whole screen.
    return (
      <div className="relative h-full">
        {content}
        {panel && <div className="absolute inset-0 z-20 bg-card">{panel}</div>}
      </div>
    );
  }
  return (
    <ResizablePanelGroup className="h-full" {...width.group}>
      <ResizablePanel id="map" minSize="30">
        {content}
      </ResizablePanel>
      {panel && (
        <>
          <ResizableHandle withHandle />
          <ResizablePanel id="person" {...width.panel}>
            {panel}
          </ResizablePanel>
        </>
      )}
    </ResizablePanelGroup>
  );
}
