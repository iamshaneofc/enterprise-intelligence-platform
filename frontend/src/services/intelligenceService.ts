import { request, API_BASE_URL, getAuthToken } from "./api";

export interface CitationSnippet {
  document_id: string;
  document_title: string;
  chunk_id: string;
  excerpt: string;
  is_superseded?: boolean;
  version?: string | null;
}

export interface TimelineEvent {
  id: string;
  timestamp: string;
  stage: "trigger" | "detection" | "escalation" | "mitigation" | "resolution" | string;
  description: string;
  owner: string | null;
  owner_missing: boolean;
  document_id: string;
  document_title: string;
  chunk_id: string;
  excerpt: string;
  is_superseded: boolean;
}

export interface TimelineGap {
  after_event_id: string;
  before_event_id: string;
  from_time: string;
  to_time: string;
  gap_minutes: number;
  warning: string;
}

export interface TimelineResponse {
  document_id: string | null;
  document_title: string | null;
  events: TimelineEvent[];
  gaps: TimelineGap[];
  missing_owner_count: number;
  is_demo_data: boolean;
}

export interface CausalNode {
  id: string;
  type: "cause" | "effect" | "blast_radius";
  label: string;
  evidence_strength: "strong" | "partial" | "inferred" | string;
  citation: CitationSnippet;
}

export interface CausalEdge {
  id: string;
  source: string;
  target: string;
  edge_type: "cited" | "inferred";
  label: string;
  citation: CitationSnippet;
}

export interface CausalGraphResponse {
  query: string;
  nodes: CausalNode[];
  edges: CausalEdge[];
  note?: string;
}

export interface ConfidenceClaim {
  id: string;
  text: string;
  strength: "strong" | "partial" | "contradicted" | "no_evidence";
  confidence: number;
  supporting: CitationSnippet[];
  contradicting: CitationSnippet[];
}

export interface ConfidenceBoardResponse {
  question: string;
  claims: ConfidenceClaim[];
  summary: {
    strong: number;
    partial: number;
    contradicted: number;
    no_evidence: number;
  };
}

export interface FilteredSearchParams {
  query: string;
  top_k?: number;
  mode?: "hybrid" | "dense" | "sparse";
  source?: string;
  date_from?: string;
  date_to?: string;
  service?: string;
  severity?: string;
  owner?: string;
  doc_type?: string;
  include_superseded?: boolean;
  enable_reranker?: boolean;
  enable_query_rewrite?: boolean;
}

export interface FilteredSearchResult {
  chunk_id: string;
  document_id: string;
  document_title: string;
  content: string;
  score: number;
  rrf_score: number;
  rerank_score: number;
  freshness_boost: number;
  is_superseded: boolean;
  version: string | null;
  metadata: Record<string, unknown>;
  reranker_provider: string;
}

export interface FilteredSearchResponse {
  query: string;
  trace: {
    query_plan: {
      original_query: string;
      normalized_query: string;
      sub_queries: string[];
      expanded_terms: string[];
      is_multi_hop: boolean;
    };
    allowed_docs_count: number;
    total_docs_count: number;
    reranker_provider: string;
    reranker_enabled: boolean;
    candidate_count?: number;
  };
  results: FilteredSearchResult[];
}

export interface FeedbackItem {
  id: string;
  question: string;
  answer_preview: string;
  rating: "helpful" | "not_helpful";
  reason: string | null;
  source_surface: string;
  citations: CitationSnippet[];
  created_at: string;
}

export interface CoverageCell {
  count: number;
  is_gap: boolean;
  stale_count: number;
  citation: CitationSnippet | null;
}

export interface CoverageMapResponse {
  workspace_id: string;
  doc_types: string[];
  services: {
    service: string;
    total_docs: number;
    coverage_pct: number;
    cells: Record<string, CoverageCell>;
  }[];
  summary: {
    total_accessible_docs: number;
    service_count: number;
    coverage_gaps: number;
  };
}

export interface DecayForecastItem {
  document_id: string;
  title: string;
  owner: string | null;
  owner_missing: boolean;
  service: string | null;
  version: string | null;
  effective_date: string;
  age_days: number;
  days_until_stale: number;
  status: "healthy" | "expiring_soon" | "stale" | "superseded" | string;
  horizon: string;
  citation: CitationSnippet | null;
}

export interface DecayForecastResponse {
  workspace_id: string;
  freshness_sla_days: number;
  buckets: {
    stale_now: number;
    decay_30d: number;
    decay_60d: number;
    healthy_90d_plus: number;
    superseded: number;
  };
  alerts_count: number;
  items: DecayForecastItem[];
}

export interface ContradictionItem {
  id: string;
  service: string;
  metric: string;
  kind: "active_conflict" | "version_supersession" | string;
  severity: "high" | "medium" | string;
  summary: string;
  source_a: CitationSnippet & { value: string; version: string };
  source_b: CitationSnippet & { value: string; version: string };
}

export interface ContradictionMapResponse {
  workspace_id: string;
  summary: {
    total_conflicts: number;
    active_conflicts: number;
    version_mismatches: number;
  };
  contradictions: ContradictionItem[];
}

export const intelligenceService = {
  async search(workspaceId: string, params: FilteredSearchParams): Promise<FilteredSearchResponse> {
    return request<FilteredSearchResponse>(`/api/v1/workspaces/${workspaceId}/search/filtered`, {
      method: "POST",
      body: JSON.stringify(params),
    });
  },

  async getTimeline(workspaceId: string, query?: string): Promise<TimelineResponse> {
    const qs = query ? `?query=${encodeURIComponent(query)}` : "";
    return request<TimelineResponse>(`/api/v1/workspaces/${workspaceId}/visuals/timeline${qs}`);
  },

  async getCausalGraph(workspaceId: string, query: string): Promise<CausalGraphResponse> {
    return request<CausalGraphResponse>(
      `/api/v1/workspaces/${workspaceId}/visuals/causal-graph?query=${encodeURIComponent(query)}`
    );
  },

  async getConfidenceBoard(workspaceId: string, question: string, answer: string): Promise<ConfidenceBoardResponse> {
    return request<ConfidenceBoardResponse>(`/api/v1/workspaces/${workspaceId}/visuals/confidence-board`, {
      method: "POST",
      body: JSON.stringify({ question, answer }),
    });
  },

  async submitFeedback(
    workspaceId: string,
    payload: {
      question: string;
      answer_preview: string;
      rating: "helpful" | "not_helpful";
      reason?: string;
      source_surface?: "chat" | "agent";
      citations?: CitationSnippet[];
    }
  ): Promise<{ id: string; rating: string }> {
    return request(`/api/v1/workspaces/${workspaceId}/feedback`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async listFeedback(workspaceId: string): Promise<{
    items: FeedbackItem[];
    counts: { total: number; helpful: number; not_helpful: number };
  }> {
    return request(`/api/v1/workspaces/${workspaceId}/feedback`);
  },

  async exportFeedbackJsonl(workspaceId: string): Promise<string> {
    const token = getAuthToken();
    const res = await fetch(`${API_BASE_URL}/api/v1/workspaces/${workspaceId}/feedback/export`, {
      method: "GET",
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
    if (!res.ok) {
      throw new Error(`Export failed with status ${res.status}`);
    }
    return res.text();
  },

  async getCoverageMap(workspaceId: string): Promise<CoverageMapResponse> {
    return request<CoverageMapResponse>(`/api/v1/workspaces/${workspaceId}/visuals/coverage-map`);
  },

  async getDecayForecast(workspaceId: string): Promise<DecayForecastResponse> {
    return request<DecayForecastResponse>(`/api/v1/workspaces/${workspaceId}/visuals/decay-forecast`);
  },

  async getContradictionMap(workspaceId: string): Promise<ContradictionMapResponse> {
    return request<ContradictionMapResponse>(`/api/v1/workspaces/${workspaceId}/visuals/contradiction-map`);
  },
};
