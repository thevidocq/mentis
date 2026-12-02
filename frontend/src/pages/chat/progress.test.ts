import { describe, expect, it } from "vitest";
import { progressText, SENDING } from "./MessageView";

describe("progressText", () => {
  it("names the step the server recorded", () => {
    expect(progressText("queued", "Customer #1")).toBe("Waiting to start…");
    expect(progressText("rerank", "Customer #1")).toBe("Reading the best passages…");
    expect(progressText("more", "Customer #1")).toBe("Looking for what is missing…");
    expect(progressText("write", "Customer #1")).toBe("Writing the answer…");
    expect(progressText("check", "Customer #1")).toBe("Checking the answer against the sources…");
    expect(progressText("rewrite", "Customer #1")).toBe("Writing the answer again…");
  });
  it("shows the server's first step while the question is sent (no Searching → Waiting → Searching)", () => {
    expect(SENDING).toBe("queued");
    expect(progressText(SENDING, "Customer #1")).toBe("Waiting to start…");
  });
  it("searches by default (before the first step is known)", () => {
    expect(progressText(undefined, "Customer #1")).toBe("Searching the documentation of Customer #1…");
    expect(progressText("search", "all customers")).toBe("Searching the documentation of all customers…");
  });
});
