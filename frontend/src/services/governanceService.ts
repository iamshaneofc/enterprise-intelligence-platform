import { request } from "./api";

export interface IngestionJobItem {
  id: string;
  manifest_id?: string | null;
  filename: string;
  file_hash: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  document_id?: string | null;
  dlp_findings_count: number;
  dlp_redacted_types: string[];
  error_message?: string | null;
  created_at: string;
}

export interface IngestionManifestItem {
  id: string;
  run_type: string;
  total_items: number;
  succeeded_items: number;
  failed_items: number;
  dead_letter_items: number;
  dlp_redactions: number;
  created_at: string;
}

export interface GovernancePolicy {
  workspace_id: string;
  workspace_slug: string;
  retention_days: number;
  data_residency: string;
  valid_residencies: string[];
  freshness_sla_days: number;
  dlp_enabled: boolean;
}

export interface FreshnessReport {
  workspace_id: string;
  freshness_sla_days: number;
  counts: {
    total: number;
    healthy: number;
    expiring_soon: number;
    stale: number;
    superseded: number;
    missing_owner: number;
  };
  alerts: {
    document_id: string;
    title: string;
    owner: string;
    severity: string;
    reason: string;
  }[];
}

export const governanceService = {
  async listJobs(workspaceId: string): Promise<{ jobs: IngestionJobItem[]; counts: Record<string, number> }> {
    return request(`/api/v1/workspaces/${workspaceId}/ingestion/jobs`);
  },
  async listManifests(workspaceId: string): Promise<{ manifests: IngestionManifestItem[] }> {
    return request(`/api/v1/workspaces/${workspaceId}/ingestion/manifests`);
  },
  async enqueueBatch(workspaceId: string, items: { filename: string; content: string; always_fail?: boolean }[]): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/ingestion/jobs`, {
      method: "POST",
      body: JSON.stringify({ run_type: "admin_batch", process_immediately: true, items }),
    });
  },
  async retryJob(workspaceId: string, jobId: string): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/ingestion/jobs/${jobId}/retry`, {
      method: "POST",
      body: JSON.stringify({ clear_simulated_failure: true }),
    });
  },
  async getFreshness(workspaceId: string): Promise<FreshnessReport> {
    return request(`/api/v1/workspaces/${workspaceId}/governance/freshness`);
  },
  async acknowledgeFreshness(workspaceId: string, documentId: string): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/governance/freshness/${documentId}/acknowledge`, {
      method: "POST",
      body: JSON.stringify({ notes: "Reviewed in Admin Console" }),
    });
  },
  async getPolicies(workspaceId: string): Promise<GovernancePolicy> {
    return request(`/api/v1/workspaces/${workspaceId}/governance/policies`);
  },
  async updatePolicies(workspaceId: string, payload: Partial<GovernancePolicy>): Promise<GovernancePolicy> {
    return request(`/api/v1/workspaces/${workspaceId}/governance/policies`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
  async enforceRetention(workspaceId: string, dryRun = true): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/governance/retention/enforce`, {
      method: "POST",
      body: JSON.stringify({ dry_run: dryRun }),
    });
  },
  async exportTenantData(workspaceId: string): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/governance/tenant/export`);
  },
};
