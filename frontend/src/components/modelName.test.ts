import { describe, expect, it } from "vitest";
import { modelName } from "./modelName";

// 0.10.2: the chat shows the model that wrote the answer, not the provider entry's label.
describe("modelName", () => {
  it("names Claude models from their ids", () => {
    expect(modelName("claude-sonnet-5-5", "Claude Haiku")).toBe("Claude Sonnet 5.5");
    expect(modelName("claude-haiku-5-5")).toBe("Claude Haiku 5.5");
    expect(modelName("claude-opus-4-1-20250805")).toBe("Claude Opus 4.1");
    expect(modelName("claude-3-5-sonnet-latest")).toBe("Claude Sonnet 3.5");
    expect(modelName("eu.anthropic.claude-sonnet-5-5-v1:0")).toBe("Claude Sonnet 5.5");
  });
  it("keeps other ids, and the label only without a model", () => {
    expect(modelName("gpt-4o", "OpenAI")).toBe("gpt-4o");
    expect(modelName("llama3.1:8b")).toBe("llama3.1:8b");
    expect(modelName(null, "Claude")).toBe("Claude");
  });
});
