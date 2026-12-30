import { describe, expect, it, vi, beforeEach } from "vitest";
import { phase4Service } from "@/services/phase4Service";

describe("phase4Service", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("eip_access_token", "test-jwt");
  });

  it("calls risk heatmap and executive brief endpoints", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ workspace_id: "ws1", weeks: [], services: [], summary: {} }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await phase4Service.getRiskHeatmap("ws1");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/workspaces/ws1/visuals/risk-heatmap"),
      expect.anything()
    );
  });

  it("calls signature war-room endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ likely_causes: [] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await phase4Service.runWarRoom("ws1", "db timeout");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/workspaces/ws1/signature/war-room"),
      expect.objectContaining({ method: "POST" })
    );
  });
});
