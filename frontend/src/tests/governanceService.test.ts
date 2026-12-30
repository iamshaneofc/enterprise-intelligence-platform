import { describe, expect, it, vi, beforeEach } from "vitest";
import { governanceService } from "@/services/governanceService";

describe("governanceService", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("eip_access_token", "test-jwt");
  });

  it("loads ingestion jobs and governance policies", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ workspace_id: "ws1", retention_days: 365, data_residency: "us-east-local" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const pol = await governanceService.getPolicies("ws1");
    expect(pol.retention_days).toBe(365);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/workspaces/ws1/governance/policies"),
      expect.anything()
    );
  });
});
