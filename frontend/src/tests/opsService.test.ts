import { describe, it, expect, vi, beforeEach } from "vitest";
import { opsService } from "@/services/opsService";
import * as api from "@/services/api";

describe("opsService", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("fetches workspace ops observability metrics and budget alerts", async () => {
    const spy = vi.spyOn(api, "request").mockResolvedValueOnce({
      workspace_id: "ws-1",
      usage: {
        total_requests: 12,
        total_tokens: 4500,
        estimated_cost_usd: 0.12,
        p50_latency_ms: 42,
        p95_latency_ms: 110,
        error_rate: 0,
        not_helpful_feedback_rate: 0,
      },
      budget: {
        monthly_token_limit: 500000,
        monthly_cost_limit_usd: 50,
        alert_threshold_pct: 80,
        p95_latency_threshold_ms: 800,
        max_error_rate: 0.05,
        cost_utilization_pct: 0.2,
        token_utilization_pct: 0.9,
      },
      alerts: [],
    });

    const res = await opsService.getObservability("ws-1");
    expect(spy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/ops/observability");
    expect(res.budget.monthly_cost_limit_usd).toBe(50);
    expect(res.alerts).toEqual([]);
  });

  it("updates workspace budget thresholds via PUT", async () => {
    const spy = vi.spyOn(api, "request").mockResolvedValueOnce({
      workspace_id: "ws-1",
      usage: {
        total_requests: 0,
        total_tokens: 450000,
        estimated_cost_usd: 55,
        p50_latency_ms: 0,
        p95_latency_ms: 950,
        error_rate: 0,
        not_helpful_feedback_rate: 0,
      },
      budget: {
        monthly_token_limit: 500000,
        monthly_cost_limit_usd: 50,
        alert_threshold_pct: 80,
        p95_latency_threshold_ms: 800,
        max_error_rate: 0.05,
        cost_utilization_pct: 110,
        token_utilization_pct: 90,
      },
      alerts: [
        { rule: "budget_exceeded", severity: "critical", message: "Exceeded" },
        { rule: "latency_slo_breach", severity: "high", message: "p95 breach" },
      ],
    });

    const res = await opsService.updateBudget("ws-1", {
      simulated_cost_usd: 55,
      simulated_p95_latency_ms: 950,
    });
    expect(spy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/ops/budget", {
      method: "PUT",
      body: JSON.stringify({ simulated_cost_usd: 55, simulated_p95_latency_ms: 950 }),
    });
    expect(res.alerts).toHaveLength(2);
  });

  it("loads public pricing catalog", async () => {
    const spy = vi.spyOn(api, "request").mockResolvedValueOnce({
      positioning: "Engineering Incident Intelligence",
      pilot_offer: { name: "6-10 Week Pilot", duration: "6-10 weeks", sources_included: "1-2", deliverables: [] },
      tiers: [],
      feature_matrix: [],
    });

    const res = await opsService.getPricingCatalog();
    expect(spy).toHaveBeenCalledWith("/api/v1/public/pricing");
    expect(res.pilot_offer.duration).toBe("6-10 weeks");
  });
});
