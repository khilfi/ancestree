import type { ReactNode } from "react";
import {
  type DesktopUpdate,
  useCheckForUpdates,
  useDesktopUpdate,
  useRestartToUpdate,
  useRunByHand,
} from "@/api/desktop";
import { useHealth } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { RemoveAncesTree } from "./RemoveAncesTree";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-faint">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </>
  );
}

function Site({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="text-link hover:underline">
      {children}
    </a>
  );
}

function Folder({ path, note }: { path: string | undefined; note: string }) {
  return (
    <>
      <code className="break-all">{path ?? "…"}</code>
      <div className="text-xs text-faint">{note}</div>
    </>
  );
}

/** The desktop app's version, and its engine's (0.8.1, D76), and asking for a new one.
 *  The two are always the same, unless an update went wrong: then it says so. */
function Updates({ update, engine }: { update: DesktopUpdate; engine?: string }) {
  const check = useCheckForUpdates();
  const restart = useRestartToUpdate();
  const available = update.available;
  const checking = update.checking || check.isPending;
  const restarting = restart.isPending || restart.isSuccess;

  let status: string | null = null;
  if (checking) status = "Looking for a new version…";
  else if (available && update.problem)
    status = `Version ${available.version} is ready, but couldn't be installed: ${update.problem}`;
  else if (available) status = `Version ${available.version} is ready.`;
  else if (update.problem || check.isError)
    status = `Couldn't check for a new version: ${update.problem ?? check.error?.message}`;
  else if (update.checked_at) status = "This is the latest version.";

  return (
    <>
      Version {update.current}
      {engine && <span className="text-faint"> · its engine {engine}</span>}
      {engine && engine !== update.current && (
        <p className="mt-1 max-w-xl text-xs text-warning">
          The app and its engine should be of the same version. Quit AncesTree from its icon by the
          clock, and open it again; if it stays, install AncesTree again from its page.
        </p>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {available ? (
          <Button size="sm" onClick={() => restart.mutate()} disabled={restarting}>
            {restarting ? "Restarting…" : "Restart to update"}
          </Button>
        ) : (
          <Button size="sm" variant="outline" onClick={() => check.mutate()} disabled={checking}>
            Check for updates
          </Button>
        )}
        {status && (
          <span role="status" className="text-xs text-faint">
            {status}
          </span>
        )}
      </div>
    </>
  );
}

/** Settings → About: the database, the app's version and where the files are kept,
 *  removing AncesTree in the desktop app, and the map's credits, each with its licence
 *  (M42). */
export function AboutSection() {
  const health = useHealth();
  const about = health.data;
  const desktop = useDesktopUpdate().data;
  const byHand = useRunByHand();
  const up = about?.database === "up";
  const down = health.isError || about?.database === "down";

  let status = "Checking…";
  if (health.isError) status = "Can't reach AncesTree's server";
  else if (about?.database === "down") status = "Can't reach the database";
  else if (up) status = `Connected · schema v${about.schema_version ?? 0}`;

  return (
    <section className="space-y-4 rounded-xl border border-border bg-card p-5">
      <div className="space-y-1">
        <h2 className="font-semibold">About</h2>
        <p className="max-w-2xl text-sm text-faint">
          AncesTree runs only on this computer. This is what it's connected to, and where it keeps
          your family's files.
        </p>
      </div>

      <dl className="grid grid-cols-[9rem_1fr] gap-x-4 gap-y-3 text-sm">
        <Row label="Database">
          <span className="flex items-center gap-2" role="status">
            <span
              className={cn(
                "size-2 rounded-full",
                up ? "bg-success" : down ? "bg-destructive" : "bg-input",
              )}
            />
            <span className={down ? "font-medium text-destructive" : undefined}>{status}</span>
          </span>
          {about?.database_version && (
            <div className="text-xs text-faint">{about.database_version.replace("/", " ")}</div>
          )}
          {down && (
            <p className="mt-2 max-w-xl text-xs text-muted-foreground">
              {byHand ? (
                <>
                  Is Docker Desktop running? <code>scripts\dev.ps1</code> starts the database and
                  the app.
                </>
              ) : (
                <>Quit AncesTree from its icon by the clock, then open it again.</>
              )}{" "}
              Nothing is lost while it's stopped: your family is safe on disk.
            </p>
          )}
        </Row>
        <Row label="AncesTree">
          {desktop ? (
            <Updates update={desktop} engine={about?.version} />
          ) : about ? (
            `Version ${about.version}`
          ) : (
            "…"
          )}
        </Row>
        <Row label="Data folder">
          <Folder path={about?.data_folder} note="Photos, life stories and settings." />
        </Row>
        <Row label="Backup folder">
          <Folder path={about?.backup_folder} note="Where Settings → Backups puts new backups." />
        </Row>
        {desktop && (
          <Row label="Removing">
            <RemoveAncesTree />
          </Row>
        )}
        <Row label="The map">
          <ul className="space-y-1.5">
            <li>
              Map data © <Site href="https://www.openstreetmap.org/copyright">OpenStreetMap</Site>{" "}
              contributors, under the Open Database License, in packs cut by{" "}
              <Site href="https://protomaps.com/">Protomaps</Site>.
            </li>
            <li>
              Drawn by <Site href="https://maplibre.org/">MapLibre GL JS</Site> in Protomaps' light
              style, both under the BSD 3-Clause License; names in Noto Sans, under the SIL Open
              Font License; icons from Mapzen, under the MIT License.
            </li>
            <li>
              Places from <Site href="https://www.geonames.org/">GeoNames</Site> (CC BY 4.0);
              borders from Natural Earth (public domain); and districts from{" "}
              <Site href="https://www.geoboundaries.org/">geoBoundaries</Site>: Malaysia's from
              citypopulation.de (CC BY 3.0), Indonesia's from Statistics Indonesia (BPS), the World
              Food Programme and OCHA (CC BY 3.0 IGO).
            </li>
            <li>
              With online detail on, in Settings → Map:{" "}
              <Site href="https://openfreemap.org/">OpenFreeMap</Site>'s tiles of the same data (MIT
              License), in <Site href="https://openmaptiles.org/">OpenMapTiles</Site>' form (CC BY
              4.0).
            </li>
          </ul>
          <div className="mt-1.5 text-xs text-faint">
            The packs are fetched once and kept, and the rest comes with the app, so the map looks
            nothing up online as you use it, unless you choose online detail.
          </div>
        </Row>
      </dl>
    </section>
  );
}
