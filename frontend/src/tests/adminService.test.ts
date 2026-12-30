import { describe, expect, it, vi, beforeEach } from "vitest";
import { adminService } from "@/services/adminService";

describe("adminService", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("eip_auth_token", "test-jwt");
  });

  it("fetches connectors catalog and sync runs", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ workspace_id: "ws1", allow_admin_acl_bypass: false, connectors: [] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await adminService.listConnectors("ws1");
    expect(res.allow_admin_acl_bypass).toBe(false);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/workspaces/ws1/connectors"),
      expect.objectContaining({ method: "GET" })
    );
  });

  it("queries audit logs with action and user filters", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ total: 1, audit_logs: [] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await adminService.listAuditLogs("ws1", "acl_denied", "bob@acme.io");
    expect(res.total).toBe(1);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("action=acl_denied&user_email=bob%40acme.io"),
      expect.anything()
    );
  });
});
