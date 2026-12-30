/** When something last happened, as it's said beside it: across midnight, the clocks' change
 *  and New Year, and with a clock that was wrong. */
import { afterEach, describe, expect, it } from "vitest";
import { at } from "@/app/SyncIndicator";
import { ago } from "./ago";

const own = process.env.TZ; // Node's time zone, which these tests change

/** `then` and `now` are each a time on the wall in that place. */
function said(zone: string, then: string, now: string): string {
  process.env.TZ = zone;
  return at(new Date(then).toISOString(), new Date(now).getTime());
}

afterEach(() => {
  if (own === undefined) delete process.env.TZ;
  else process.env.TZ = own;
});

describe("the day something last happened", () => {
  it("is right the morning after the clocks change", () => {
    const uk = "Europe/London";
    // Forward on 28 March 2027, a day of 23 hours; back on 31 October, one of 25.
    expect(said(uk, "2027-03-28T18:40", "2027-03-29T09:00")).toBe("yesterday at 18:40");
    expect(said(uk, "2027-03-27T18:40", "2027-03-29T09:00")).toBe("Sat 27 Mar at 18:40");
    expect(said(uk, "2027-10-31T18:40", "2027-11-01T09:00")).toBe("yesterday at 18:40");
    expect(said(uk, "2027-10-31T00:30", "2027-10-31T23:30")).toBe("today at 00:30");
  });

  it("turns at midnight here, wherever here is", () => {
    for (const zone of ["Asia/Kuala_Lumpur", "America/New_York", "Pacific/Kiritimati", "UTC"]) {
      expect(said(zone, "2026-12-31T23:59", "2027-01-01T00:01")).toBe("yesterday at 23:59");
      expect(said(zone, "2027-01-01T00:00", "2027-01-01T23:59")).toBe("today at 00:00");
    }
  });
});

describe("how long ago", () => {
  const now = new Date(2026, 11, 30, 10, 0).getTime();
  const later = (minutes: number) => new Date(now + minutes * 60_000).toISOString();

  it("says the day of a time still to come, not just now for as long as that takes", () => {
    expect(ago(later(400 * 24 * 60), now)).toBe("3 Feb 2028");
    expect(ago(later(24 * 60), now)).toBe("31 Dec");
  });

  it("takes another computer's clock a little fast for now", () => {
    expect(ago(later(5), now)).toBe("just now");
  });
});
