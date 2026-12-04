import { describe, expect, it } from "vitest";
import { timeText } from "./MessageView";

describe("message time (0.9.13)", () => {
  const now = new Date(2026, 11, 4, 17, 55);
  it("only the time today", () => {
    expect(timeText(new Date(2026, 11, 4, 17, 43).toISOString(), now)).toMatch(/^\d{1,2}[:.]\d{2}/);
    expect(timeText(new Date(2026, 11, 4, 17, 43).toISOString(), now)).not.toMatch(/,/);
  });
  it("the day as well on another day, the year in another year", () => {
    expect(timeText(new Date(2026, 11, 3, 17, 43).toISOString(), now)).toMatch(/3.*, \d/);
    expect(timeText(new Date(2025, 11, 3, 17, 43).toISOString(), now)).toMatch(/2025/);
  });
});
