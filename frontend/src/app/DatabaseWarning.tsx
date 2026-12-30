import { TriangleAlertIcon } from "lucide-react";
import { Link } from "react-router";
import { useHealth } from "@/api/queries";
import { cn } from "@/lib/utils";

/** Can the app reach its server and the database? Checked every 15 seconds. */
export function useDatabaseDown(): boolean {
  const health = useHealth();
  return health.isError || health.data?.database === "down";
}

/** Only when something's wrong: too important to leave in Settings → About. At the top of
 *  the window, or, where that has no room for it, `across`: a line of its own under it. */
export function DatabaseWarning({ across = false }: { across?: boolean }) {
  const down = useDatabaseDown();
  if (!down) return null;
  return (
    <Link
      to="/settings/about"
      role="alert"
      className={cn(
        "flex items-center gap-1.5 bg-destructive/10 text-sm font-medium text-destructive hover:bg-destructive/10",
        across
          ? "border-b border-border px-3 py-1.5 md:px-4 min-[1400px]:hidden"
          : "rounded-md px-2 py-1 whitespace-nowrap max-[1399px]:hidden",
      )}
    >
      <TriangleAlertIcon className="size-4 shrink-0" />
      Can't reach the database
    </Link>
  );
}
