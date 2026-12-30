import { request } from "./api";
import { CitationSnippet } from "./intelligenceService";

export interface RiskHeatmapResponse {
  workspace_id: string;
  weeks: string[];
  services: {
    service: string;
    total_risk: number;
    total_incidents: number;
    weeks: Record<
      string,
      { incident_count: number; risk_score: number; max_severity: string; citations: CitationSnippet[] } | null
    >;
  }[];
  summary: { services_tracked: number; total_incidents: number; hottest_service: string | null };
}

export interface RecurrenceRadarResponse {
  workspace_id: string;
  clusters: {
    cluster_id: string;
    root_cause: string;
    count: number;
    services: string[];
    is_repeat: boolean;
    examples: (CitationSnippet & { service: string; severity: string })[];
  }[];
  summary: { total_clusters: number; repeat_patterns: number; top_root_cause: string | null };
}

export interface ActionTrackerItem {
  id: string;
  document_id: string;
  document_title: string;
  chunk_id: string | null;
  service: string | null;
  title: string;
  owner: string;
  due_date: string | null;
  status: "open" | "in_progress" | "done";
  is_overdue: boolean;
  excerpt: string;
}

export interface ActionTrackerResponse {
  workspace_id: string;
  summary: { total: number; open: number; in_progress: number; done: number; overdue: number };
  actions: ActionTrackerItem[];
}

export interface ComparisonMatrixResponse {
  workspace_id: string;
  documents: { id: string; title: string }[];
  rows: {
    question: string;
    cells: Record<string, { has_evidence: boolean; answer: string; score: number; citation: CitationSnippet | null }>;
  }[];
  exported_text?: string;
}

export interface ExecutiveBriefResponse {
  workspace_id: string;
  workspace_name: string;
  generated_at: string;
  top_risks: RiskHeatmapResponse["services"];
  repeat_incidents: RecurrenceRadarResponse["clusters"];
  mttr_trend: { avg_minutes: number | null; sample_count: number; status: string };
  overdue_actions: ActionTrackerItem[];
  stale_docs: { document_id: string; title: string; owner: string; severity: string; reason: string }[];
  unanswered_questions: { id: string; question: string; reason: string | null }[];
}

export const phase4Service = {
  getRiskHeatmap(wsId: string): Promise<RiskHeatmapResponse> {
    return request(`/api/v1/workspaces/${wsId}/visuals/risk-heatmap`);
  },
  getRecurrenceRadar(wsId: string): Promise<RecurrenceRadarResponse> {
    return request(`/api/v1/workspaces/${wsId}/visuals/recurrence-radar`);
  },
  listActions(wsId: string): Promise<ActionTrackerResponse> {
    return request(`/api/v1/workspaces/${wsId}/visuals/actions`);
  },
  updateAction(wsId: string, actionId: string, status: "open" | "in_progress" | "done", owner?: string): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/visuals/actions/${actionId}`, {
      method: "PATCH",
      body: JSON.stringify({ status, owner }),
    });
  },
  buildMatrix(
    wsId: string,
    documentIds: string[],
    questions: string[],
    exportFormat?: "csv" | "markdown"
  ): Promise<ComparisonMatrixResponse> {
    return request(`/api/v1/workspaces/${wsId}/visuals/comparison-matrix`, {
      method: "POST",
      body: JSON.stringify({ document_ids: documentIds, questions, export_format: exportFormat }),
    });
  },
  getExecutiveBrief(wsId: string): Promise<ExecutiveBriefResponse> {
    return request(`/api/v1/workspaces/${wsId}/visuals/executive-brief`);
  },
  shareExecutiveBrief(wsId: string): Promise<{ share_token: string; share_path: string; expires_at: string | null }> {
    return request(`/api/v1/workspaces/${wsId}/visuals/executive-brief/share`, { method: "POST" });
  },

  // Signature features
  getIncidentReplay(wsId: string, query?: string): Promise<{
    document_id: string | null;
    document_title: string | null;
    total_duration_minutes: number;
    frames: {
      id: string;
      step: number;
      timestamp: string;
      offset_minutes: number;
      kind: string;
      stage: string;
      summary: string;
      citation: CitationSnippet;
    }[];
  }> {
    const qs = query ? `?query=${encodeURIComponent(query)}` : "";
    return request(`/api/v1/workspaces/${wsId}/signature/replay${qs}`);
  },
  runWarRoom(wsId: string, incidentQuery: string, service?: string): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/signature/war-room`, {
      method: "POST",
      body: JSON.stringify({ incident_query: incidentQuery, service: service || null }),
    });
  },
  runChangeRisk(wsId: string, changeTitle: string, diffText: string, touchedFiles: string[], service?: string): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/signature/change-risk`, {
      method: "POST",
      body: JSON.stringify({
        change_title: changeTitle,
        diff_text: diffText,
        touched_files: touchedFiles,
        service: service || null,
      }),
    });
  },
  runPreMortem(wsId: string, launchDescription: string, service?: string): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/signature/pre-mortem`, {
      method: "POST",
      body: JSON.stringify({ launch_description: launchDescription, service: service || null }),
    });
  },
  getDecisionLedger(wsId: string, query?: string): Promise<{ decisions: any[] }> {
    const qs = query ? `?query=${encodeURIComponent(query)}` : "";
    return request(`/api/v1/workspaces/${wsId}/signature/decisions${qs}`);
  },
  translateImpact(wsId: string, incidentQuery: string, audience: string): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/signature/impact-translator`, {
      method: "POST",
      body: JSON.stringify({ incident_query: incidentQuery, audience }),
    });
  },
  estimateCost(wsId: string, service: string, durationMinutes: number): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/signature/cost-estimator`, {
      method: "POST",
      body: JSON.stringify({ service, duration_minutes: durationMinutes }),
    });
  },
  findExperts(wsId: string, query: string, service?: string): Promise<{ experts: any[] }> {
    const qs = new URLSearchParams({ query });
    if (service) qs.set("service", service);
    return request(`/api/v1/workspaces/${wsId}/signature/experts?${qs.toString()}`);
  },

  // Verified Answers & API Keys
  listVerifiedAnswers(wsId: string): Promise<{ verified_answers: any[] }> {
    return request(`/api/v1/workspaces/${wsId}/verified-answers`);
  },
  createVerifiedAnswer(wsId: string, payload: { question_pattern: string; answer_text: string; citations?: any[] }): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/verified-answers`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  listApiKeys(wsId: string): Promise<{ api_keys: any[] }> {
    return request(`/api/v1/workspaces/${wsId}/admin/api-keys`);
  },
  createApiKey(wsId: string, name: string, aclGroups: string[]): Promise<any> {
    return request(`/api/v1/workspaces/${wsId}/admin/api-keys`, {
      method: "POST",
      body: JSON.stringify({ name, acl_groups: aclGroups }),
    });
  },
};
