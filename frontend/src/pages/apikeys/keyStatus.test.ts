import { describe, expect, it } from "vitest";
import type { ApiKey } from "../../api/types";
import { customersLabel, keyStatus, lastUsed } from "./keyStatus";

const DAY = 24 * 3600 * 1000;
const now = new Date("2026-12-06T18:00:00").getTime();
const key = (over: Partial<ApiKey>): ApiKey => ({
  id: "k", name: "SOAR", prefix: "mts_abc", kind: "tenant", scopes: ["chat:ask"], all_customers: false, customers: [{ id: "a", name: "Alfa" }],
  allowed_ips: [], created_at: "", created_by: null, expires_at: new Date(now + 90 * DAY).toISOString(), last_used_at: null, last_used_ip: null,
  status: "active", ...over,
});

describe("API key status", () => {
  it("warns two weeks before expiry", () => {
    expect(keyStatus(key({}), now)).toEqual({ label: "Active", tone: "ok" });
    expect(keyStatus(key({ expires_at: new Date(now + 10 * DAY).toISOString() }), now)).toEqual({ label: "Expires in 10 days", tone: "warn" });
    expect(keyStatus(key({ status: "revoked" }), now).tone).toBe("danger");
    expect(keyStatus(key({ status: "suspended" }), now).label).toBe("Suspended");
  });
  it("says when it was last used and what it reaches", () => {
    expect(lastUsed(null)).toBe("Never");
    expect(lastUsed(new Date(now - DAY).toISOString(), new Date(now))).toBe("Yesterday");
    expect(customersLabel(key({ all_customers: true }))).toBe("All customers, also future");
    expect(customersLabel(key({ kind: "platform" }))).toBe("Platform");
  });
});
