import { PlusIcon } from "lucide-react";
import { Link, useSearchParams } from "react-router";
import { useFamilyFolder } from "@/api/familyFolder";
import { useBackups } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { withView } from "@/features/tree/filters";
import { CanEdit, useCopy } from "./copy";

/** An empty family's page, with how to begin, and the bar's Add person. On a relative's
 *  computer there's nothing to begin: the family comes from its keeper, once they've been read
 *  the code while it waits to be let in (as Settings → Family folder has it). Where a backup has
 *  people, the database may have been lost and made anew: it says so, before anyone begins again
 *  in an empty tree. Nor is there while the family's on its way back to its keeper, as the bar at
 *  the top says: it takes the place of whoever was added. */
export function NoOneYet({ begin }: { begin: string }) {
  const inTheApp = useCopy() === null;
  const folder = useFamilyFolder(inTheApp);
  const backups = useBackups(inTheApp).data?.backups;
  const [params] = useSearchParams();
  const status = folder.data;
  if (folder.isLoading) return null; // whose computer this is comes in a moment
  if (status?.setup === "member" && status.role === "waiting") {
    return (
      <>
        <p className="font-medium text-foreground">Waiting to be let in</p>
        <p className="text-sm">
          Read this code to your family's keeper, by phone or message. Once they let this computer
          in, the family arrives here by itself.
        </p>
        <p className="font-mono text-2xl tracking-wider text-foreground">{status.code}</p>
      </>
    );
  }
  const theirs = status?.setup === "member";
  const back = status?.setup === "keeper" && status.coming_back;
  let how = begin;
  if (back) how = "The family is on its way back here, from its family folder.";
  else if (theirs && status.role === "removed")
    how = "This computer was removed from the family: nothing new reaches it.";
  else if (theirs) how = "The family arrives here by itself, from its keeper.";
  const had = theirs ? undefined : backups?.find((backup) => backup.people > 0);
  return (
    <>
      <p className="font-medium text-foreground">{had ? "No one is here." : "No one here yet."}</p>
      {had ? (
        <p className="text-sm">
          The backup of{" "}
          {new Date(had.made_at).toLocaleDateString("en-GB", {
            day: "numeric",
            month: "long",
            year: "numeric",
          })}{" "}
          has {had.people === 1 ? "1 person" : `${had.people} people`}. If you didn't take everyone
          out yourself, don't begin again:{" "}
          {status?.setup === "keeper" ? (
            "the family comes back by itself from the family folder, once this computer is online."
          ) : (
            <>
              restore it in{" "}
              <Link to="/settings/backups" className="text-link hover:underline">
                Settings → Backups
              </Link>
              .
            </>
          )}
        </p>
      ) : (
        <p className="text-sm">{how}</p>
      )}
      {!theirs && !back && (
        <CanEdit>
          <Button asChild size="lg" className="mt-2">
            <Link to={{ pathname: "/tree", search: `?${withView(params, { new: "1" })}` }}>
              <PlusIcon />
              Add person
            </Link>
          </Button>
        </CanEdit>
      )}
    </>
  );
}
