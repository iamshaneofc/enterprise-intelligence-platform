import { API_BASE_URL, getAuthToken, request } from "./api";

export interface ConnectorCatalogItem {
  order: number;
  provider: string;
  display_name: string;
  feature_flag: string;
  feature_enabled: boolean;
  mock_mode: boolean;
  connection: {
    id: string;
    name: string;
    status: string;
    is_enabled: boolean;
    auth_mode: string;
    has_credentials: boolean;
    token_preview: string;
    sync_cursor?: string | null;
    config_json: Record<string, any>;
    last_sync_at?: string | null;
    last_error?: string | null;
  } | null;
}

export interface ConnectorSyncRunItem {
  id: string;
  connection_id: string;
  provider: string;
  status: string;
  cursor_before?: string | null;
  cursor_after?: string | null;
  items_fetched: number;
  items_upserted: number;
  items_deleted: number;
  acl_updates: number;
  retries_attempted: number;
  error_message?: string | null;
  started_at: string;
  finished_at?: string | null;
}

export interface WorkspaceUserAdminItem {
  id: string;
  email: string;
  full_name: string;
  role: string;
  workspace_role: string;
  is_active: boolean;
  acl_groups: string[];
  auth_provider: string;
}

export interface AuditLogItem {
  id: string;
  user_id?: string | null;
  user_email: string;
  action: string;
  query_text?: string | null;
  accessed_document_ids: string[];
  denied_document_ids: string[];
  admin_acl_bypass: boolean;
  metadata: Record<string, any>;
  created_at: string;
}

export const adminService = {
  async listConnectors(workspaceId: string): Promise<{
    workspace_id: string;
    allow_admin_acl_bypass: boolean;
    connectors: ConnectorCatalogItem[];
  }> {
    return request(`/api/v1/workspaces/${workspaceId}/connectors`, { method: "GET" });
  },

  async startOAuth(workspaceId: string, provider: string, configJson: Record<string, any> = {}): Promise<{
    provider: string;
    connection_id: string;
    state: string;
    authorize_url: string;
    mock_mode: boolean;
  }> {
    return request(`/api/v1/workspaces/${workspaceId}/connectors/${provider}/oauth/start`, {
      method: "POST",
      body: JSON.stringify({ config_json: configJson }),
    });
  },

  async completeOAuth(workspaceId: string, provider: string, code: string, state: string): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/connectors/${provider}/oauth/callback`, {
      method: "POST",
      body: JSON.stringify({ code, state }),
    });
  },

  async triggerSync(workspaceId: string, provider: string, simulateRateLimit = false): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/connectors/${provider}/sync`, {
      method: "POST",
      body: JSON.stringify({ simulate_rate_limit: simulateRateLimit }),
    });
  },

  async listSyncRuns(workspaceId: string): Promise<{ sync_runs: ConnectorSyncRunItem[] }> {
    return request(`/api/v1/workspaces/${workspaceId}/connectors/sync-runs`, { method: "GET" });
  },

  async listUsers(workspaceId: string): Promise<{
    allow_admin_acl_bypass: boolean;
    oidc_enabled: boolean;
    users: WorkspaceUserAdminItem[];
  }> {
    return request(`/api/v1/workspaces/${workspaceId}/admin/users`, { method: "GET" });
  },

  async updateUserAclGroups(workspaceId: string, userId: string, aclGroups: string[]): Promise<any> {
    return request(`/api/v1/workspaces/${workspaceId}/admin/users/${userId}/acl-groups`, {
      method: "PUT",
      body: JSON.stringify({ acl_groups: aclGroups }),
    });
  },

  async listAuditLogs(workspaceId: string, action?: string, userEmail?: string): Promise<{
    total: number;
    audit_logs: AuditLogItem[];
  }> {
    const qs = new URLSearchParams();
    if (action) qs.set("action", action);
    if (userEmail) qs.set("user_email", userEmail);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request(`/api/v1/workspaces/${workspaceId}/admin/audit-logs${suffix}`, { method: "GET" });
  },

  async downloadAuditLogsJsonl(workspaceId: string): Promise<void> {
    const token = getAuthToken();
    const res = await fetch(`${API_BASE_URL}/api/v1/workspaces/${workspaceId}/admin/audit-logs/export`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Failed to export audit logs");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "eip_audit_logs.jsonl";
    a.click();
    URL.revokeObjectURL(url);
  },
};
