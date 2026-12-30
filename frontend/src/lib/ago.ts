/** The year, for a day in another year than this one: "14 Dec" alone reads as the last one. */
export function otherYear(when: Date, now: number): "numeric" | undefined {
  return when.getFullYear() === new Date(now).getFullYear() ? undefined : "numeric";
}

/** How many midnights lie between two times, here: 1 for yesterday and today. By the calendar,
 *  as a day in which the clocks change has 23 hours or 25. */
export function daysApart(then: Date, now: Date): number {
  const day = (at: Date) => Date.UTC(at.getFullYear(), at.getMonth(), at.getDate());
  return (day(now) - day(then)) / 86_400_000;
}

/** "just now", "3 minutes ago", "2 hours ago", or the day: when something last happened. The
 *  day too for a time over an hour to come, noted while a clock was wrong: "just now" would
 *  stand until then. */
export function ago(iso: string, now: number = Date.now()): string {
  const when = new Date(iso);
  const seconds = (now - when.getTime()) / 1000;
  if (seconds > -3600) {
    if (seconds < 60) return "just now";
    if (seconds < 3600) return `${Math.round(seconds / 60)} minute${seconds < 90 ? "" : "s"} ago`;
    if (seconds < 86_400)
      return `${Math.round(seconds / 3600)} hour${seconds < 5400 ? "" : "s"} ago`;
  }
  return when.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: otherYear(when, now),
  });
}
