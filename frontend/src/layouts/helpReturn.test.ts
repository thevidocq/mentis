// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { helpReturn, rememberHelpReturn } from "./helpReturn";

// Bug of 2 Dec: Help opened from a chat, "Back to Mentis" went to Documents (the Tenant Admin's home).
describe("Back to Mentis from Help", () => {
  beforeEach(() => sessionStorage.clear());

  it("returns to the page Help was opened from", () => {
    rememberHelpReturn("/chat/eb94959c-b534-4ace-97b1-3541d2e85671");
    expect(helpReturn()).toBe("/chat/eb94959c-b534-4ace-97b1-3541d2e85671");
  });

  it("keeps the query of that page", () => {
    rememberHelpReturn("/tenant/documents?doc=1");
    expect(helpReturn()).toBe("/tenant/documents?doc=1");
  });

  it("goes home when nothing was remembered", () => {
    expect(helpReturn()).toBeNull();
  });

  it("never remembers Help itself", () => {
    rememberHelpReturn("/chat");
    rememberHelpReturn("/help?topic=user%2F02-chat");
    expect(helpReturn()).toBe("/chat");
  });

  it("never goes to another site", () => {
    sessionStorage.setItem("mentis.help.return", "//evil.example/x");
    expect(helpReturn()).toBeNull();
    sessionStorage.setItem("mentis.help.return", "https://evil.example/");
    expect(helpReturn()).toBeNull();
  });
});
