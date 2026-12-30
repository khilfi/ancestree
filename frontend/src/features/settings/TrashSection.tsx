import { useNavigate } from "react-router";
import { useKeepersAlone } from "@/api/familyFolder";
import { useRestore, useTrash } from "@/api/queries";
import type { TrashEntry } from "@/api/types";
import { CanEdit, useCanEdit } from "@/app/copy";
import { Failed } from "@/components/Failed";
import { LoadingRows } from "@/components/Loading";
import { Button } from "@/components/ui/button";
import { showError, showRestored } from "@/lib/notify";

function formatDay(stamp: string): string {
  return new Date(stamp).toLocaleDateString("en-GB", { dateStyle: "medium" });
}

function daysLeft(entry: TrashEntry): number {
  return Math.max(0, Math.ceil((Date.parse(entry.restore_until) - Date.now()) / 86_400_000));
}

/** Who is in the Trash, each with Restore, in Settings. */
export function TrashList() {
  const trash = useTrash();
  const restore = useRestore();
  const navigate = useNavigate();
  const open = (id: string) => navigate(`/tree?person=${id}`);

  return (
    <>
      {trash.isPending && <LoadingRows label="Loading the Trash…" />}
      {trash.isError && (
        <Failed
          error={trash.error}
          onRetry={() => void trash.refetch()}
          className="text-sm text-destructive"
        />
      )}
      {trash.data?.length === 0 && (
        <p className="rounded-lg border border-dashed border-input p-8 text-center text-sm text-faint">
          The Trash is empty.
        </p>
      )}

      {trash.data && trash.data.length > 0 && (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {trash.data.map((entry) => (
            <li key={entry.entry} className="flex items-center gap-4 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{entry.full_name}</div>
                <div className="text-xs text-faint">
                  Deleted {formatDay(entry.deleted_at)}
                  {entry.link_count > 0 &&
                    ` · ${entry.link_count} link${entry.link_count === 1 ? "" : "s"}`}
                  {entry.damaged
                    ? " · What the Trash kept of them is damaged, so they can't be restored from it. A backup made before then still has them."
                    : `${entry.in_tree ? " · In the tree again" : ""} · ${daysLeft(entry)} days left`}
                </div>
              </div>
              {!entry.damaged && !entry.in_tree && (
                <CanEdit>
                  <Button
                    variant="outline"
                    disabled={restore.isPending}
                    onClick={() =>
                      restore.mutate(entry.entry, {
                        onSuccess: (result) => showRestored(result, open),
                        onError: showError,
                      })
                    }
                  >
                    Restore
                  </Button>
                </CanEdit>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** Settings → Trash: people moved to the Trash, restorable with their links and photo for
 *  30 days. */
export function TrashSection() {
  const canEdit = useCanEdit();
  const offered = useKeepersAlone() === "offered"; // the keeper's own, until it's answered
  return (
    <section className="space-y-4 rounded-xl border border-border bg-card p-5">
      <div className="space-y-1">
        <h2 className="font-semibold">Trash</h2>
        <p className="max-w-2xl text-sm text-faint">
          People you delete stay here for 30 days, with their links and files, then are removed for
          good.
          {!canEdit &&
            (offered
              ? " They can't be brought back until your offer of the family is answered."
              : " They can't be brought back on this computer: ask the family's keeper.")}
        </p>
      </div>
      <TrashList />
    </section>
  );
}
