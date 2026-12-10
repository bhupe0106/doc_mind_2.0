import { afterEach, describe, expect, it, vi } from "vitest";
import { formatBytes } from "@/lib/api";
import { formatDate, initials, relativeTime, truncate } from "@/lib/utils";

describe("formatBytes", () => {
  it("handles zero and invalid values", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(-10)).toBe("0 B");
    expect(formatBytes(Number.NaN)).toBe("0 B");
  });

  it("formats bytes, kilobytes and megabytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(5527)).toBe("5.4 KB");
    expect(formatBytes(2 * 1024 * 1024)).toBe("2.0 MB");
  });
});

describe("relativeTime", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("treats naive timestamps as UTC", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-09T12:00:00Z"));
    // Naive string representing 60 seconds earlier in UTC.
    expect(relativeTime("2026-12-09T11:59:00")).toBe("1m ago");
  });

  it("returns a placeholder for missing or invalid values", () => {
    expect(relativeTime(null)).toBe("—");
    expect(relativeTime("not-a-date")).toBe("—");
  });

  it("shows 'just now' for the current instant", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-09T12:00:00Z"));
    expect(relativeTime("2026-12-09T12:00:00")).toBe("just now");
  });
});

describe("formatDate", () => {
  it("returns a placeholder for invalid input", () => {
    expect(formatDate(null)).toBe("—");
    expect(formatDate("nope")).toBe("—");
  });

  it("formats a valid ISO timestamp", () => {
    expect(formatDate("2026-12-09T00:00:00Z")).toMatch(/2026/);
  });
});

describe("misc utils", () => {
  it("builds initials from a name", () => {
    expect(initials("Ada Lovelace")).toBe("AL");
    expect(initials("Prince")).toBe("P");
  });

  it("truncates long strings", () => {
    expect(truncate("abcdefghij", 4)).toBe("abc…");
    expect(truncate("ab", 4)).toBe("ab");
  });
});
