import { request } from "./api";

export interface OpsUsageMetrics {
  total_requests: number;
  total_tokens: number;
  estimated_cost_usd: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  error_rate: number;
  not_helpful_feedback_rate: number;
}

export interface OpsBudgetSettings {
  monthly_token_limit: number;
  monthly_cost_limit_usd: number;
  alert_threshold_pct: number;
  p95_latency_threshold_ms: number;
  max_error_rate: number;
  cost_utilization_pct: number;
  token_utilization_pct: number;
}

export interface OpsAlertItem {
  rule: string;
  severity: "warning" | "high" | "critical";
  message: string;
}

export interface OpsObservabilityResponse {
  workspace_id: string;
  usage: OpsUsageMetrics;
  budget: OpsBudgetSettings;
  alerts: OpsAlertItem[];
}

export interface BudgetUpdatePayload {
  monthly_token_limit?: number;
  monthly_cost_limit_usd?: number;
  alert_threshold_pct?: number;
  p95_latency_threshold_ms?: number;
  max_error_rate?: number;
  simulated_tokens_used?: number;
  simulated_cost_usd?: number;
  simulated_p95_latency_ms?: number;
}

export interface PricingTier {
  id: string;
  name: string;
  price_label: string;
  seats: string;
  sources: string;
  highlights: string[];
  status_note: string;
}

export interface PricingFeatureRow {
  feature: string;
  status: string;
}

export interface PricingCatalogResponse {
  positioning: string;
  pilot_offer: {
    name: string;
    duration: string;
    sources_included: string;
    deliverables: string[];
  };
  tiers: PricingTier[];
  feature_matrix: PricingFeatureRow[];
}

export const opsService = {
  async getObservability(workspaceId: string): Promise<OpsObservabilityResponse> {
    return request<OpsObservabilityResponse>(`/api/v1/workspaces/${workspaceId}/ops/observability`);
  },

  async updateBudget(
    workspaceId: string,
    payload: BudgetUpdatePayload
  ): Promise<OpsObservabilityResponse> {
    return request<OpsObservabilityResponse>(`/api/v1/workspaces/${workspaceId}/ops/budget`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  async getPricingCatalog(): Promise<PricingCatalogResponse> {
    return request<PricingCatalogResponse>("/api/v1/public/pricing");
  },
};
