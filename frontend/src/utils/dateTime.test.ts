import { describe, expect, it } from "vitest";
import { formatLocalTimestamp } from "./dateTime";

describe("formatLocalTimestamp", () => {
  it.each([
    ["UTC", "Jan 1, 2026", "12:30 AM"],
    ["America/Vancouver", "Dec 31, 2025", "4:30 PM"],
    ["Europe/Berlin", "Jan 1, 2026", "1:30 AM"],
    ["Asia/Tehran", "Jan 1, 2026", "4:00 AM"],
  ])("renders an instant in %s using the supplied timezone", (timeZone, expectedDate, expectedTime) => {
    const formatted = formatLocalTimestamp("2026-01-01T00:30:00Z", "en-US", timeZone);
    expect(formatted).toContain(expectedDate);
    expect(formatted).toContain(expectedTime);
  });

  it("moves a timestamp across the previous local calendar day near midnight UTC", () => {
    expect(formatLocalTimestamp("2026-01-01T00:30:00Z", "en-US", "America/Vancouver"))
      .toContain("Dec 31, 2025");
  });

  it("labels invalid timestamps without throwing", () => {
    expect(formatLocalTimestamp("not a timestamp", "en-US", "UTC")).toBe("Unknown date");
  });
});
