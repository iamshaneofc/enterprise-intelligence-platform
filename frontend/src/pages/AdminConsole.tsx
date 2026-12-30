import React, { useEffect, useState } from "react";
import {
  Plug,
  Activity,
  Users,
  ScrollText,
  RefreshCw,
  Download,
  Lock,
  CheckCircle2,
  AlertTriangle,
  Shield,
  Layers,
  ShieldCheck,
  Coins,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { GovernanceTabs } from "@/components/GovernanceTabs";
import { OpsObservabilityPanel } from "@/components/OpsObservabilityPanel";
import {
  adminService,
  AuditLogItem,
  ConnectorCatalogItem,
  ConnectorSyncRunItem,
  WorkspaceUserAdminItem,
} from "@/services/adminService";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

type AdminTab = "connectors" | "sync_health" | "users" | "audit" | "ingestion" | "governance" | "ops";

export const AdminConsole: React.FC = () => {
  const { currentWorkspace, user } = useAuth();
  const [activeTab, setActiveTab] = useState<AdminTab>("connectors");
  const [connectors, setConnectors] = useState<ConnectorCatalogItem[]>([]);
  const [syncRuns, setSyncRuns] = useState<ConnectorSyncRunItem[]>([]);
  const [users, setUsers] = useState<WorkspaceUserAdminItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [allowAdminBypass, setAllowAdminBypass] = useState(false);
  const [oidcEnabled, setOidcEnabled] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [busyProvider, setBusyProvider] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [auditActionFilter, setAuditActionFilter] = useState("");
  const [auditUserFilter, setAuditUserFilter] = useState("");
  const [groupDrafts, setGroupDrafts] = useState<Record<string, string>>({});

  const loadAll = async () => {
    if (!currentWorkspace) return;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const [connRes, runRes] = await Promise.all([
        adminService.listConnectors(currentWorkspace.id),
        adminService.listSyncRuns(currentWorkspace.id),
      ]);
      setConnectors(connRes.connectors || []);
      setAllowAdminBypass(connRes.allow_admin_acl_bypass);
      setSyncRuns(runRes.sync_runs || []);

      if (user?.role === "admin") {
        const [uRes, aRes] = await Promise.all([
          adminService.listUsers(currentWorkspace.id),
          adminService.listAuditLogs(currentWorkspace.id, auditActionFilter || undefined, auditUserFilter || undefined),
        ]);
        setUsers(uRes.users || []);
        setOidcEnabled(uRes.oidc_enabled);
        const drafts: Record<string, string> = {};
        for (const u of uRes.users || []) drafts[u.id] = (u.acl_groups || []).join(", ");
        setGroupDrafts(drafts);
        setAuditLogs(aRes.audit_logs || []);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load Admin Console data.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, [currentWorkspace?.id]);

  const handleConnectMockOAuth = async (provider: string) => {
    if (!currentWorkspace) return;
    setBusyProvider(provider);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const started = await adminService.startOAuth(currentWorkspace.id, provider);
      await adminService.completeOAuth(
        currentWorkspace.id,
        provider,
        `mock-${provider}-auth-code`,
        started.state
      );
      setStatusMsg(`Connected ${provider} using encrypted-at-rest token storage.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || `Unable to connect ${provider}`);
    } finally {
      setBusyProvider(null);
    }
  };

  const handleSyncNow = async (provider: string) => {
    if (!currentWorkspace) return;
    setBusyProvider(provider);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await adminService.triggerSync(currentWorkspace.id, provider);
      setStatusMsg(
        `Synced ${provider}: fetched ${res.items_fetched}, upserted ${res.items_upserted}, deleted ${res.items_deleted}, ACL updates ${res.acl_updates}.`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || `Sync failed for ${provider}`);
    } finally {
      setBusyProvider(null);
    }
  };

  const handleSaveUserGroups = async (targetUserId: string) => {
    if (!currentWorkspace) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const groups = (groupDrafts[targetUserId] || "")
        .split(",")
        .map((g) => g.trim().toLowerCase())
        .filter(Boolean);
      await adminService.updateUserAclGroups(currentWorkspace.id, targetUserId, groups);
      setStatusMsg("Updated user ACL groups. Changes enforce immediately on next search/chat.");
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update ACL groups.");
    }
  };

  const handleFilterAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentWorkspace) return;
    try {
      const res = await adminService.listAuditLogs(
        currentWorkspace.id,
        auditActionFilter || undefined,
        auditUserFilter || undefined
      );
      setAuditLogs(res.audit_logs || []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to filter audit logs.");
    }
  };

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <Shield className="w-5 h-5 text-blue-600" />
            Admin Console: Connectors, ACLs & Audit
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            Workspace source connectors, pre-retrieval document ACL groups, sync health, and security audit trail.
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <Badge variant={allowAdminBypass ? "warning" : "success"} size="sm">
            {allowAdminBypass ? "Admin ACL Bypass: ON" : "Admin ACL Bypass: OFF (Strict Source ACLs)"}
          </Badge>
          <Badge variant={oidcEnabled ? "primary" : "neutral"} size="sm">
            {oidcEnabled ? "OIDC SSO: Enabled" : "OIDC SSO: Off"}
          </Badge>
          <Button variant="secondary" size="sm" onClick={loadAll} disabled={isLoading}>
            <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
            Refresh
          </Button>
        </div>
      </div>

      {errorMsg && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-200 pb-2 overflow-x-auto">
        {[
          { id: "connectors", label: "Connectors", icon: Plug },
          { id: "sync_health", label: "Sync Health", icon: Activity },
          { id: "users", label: "Users & ACL Groups", icon: Users },
          { id: "audit", label: "Audit Log", icon: ScrollText },
          { id: "ingestion", label: "Ingestion & DLQ", icon: Layers },
          { id: "governance", label: "Freshness & Policy", icon: ShieldCheck },
          { id: "ops", label: "Ops & Cost", icon: Coins },
        ].map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              onClick={() => setActiveTab(t.id as AdminTab)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors ${
                active
                  ? "bg-navy-950 text-white"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      {/* Tab 1: Connectors */}
      {activeTab === "connectors" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {connectors.map((c) => (
            <Card key={c.provider}>
              <CardHeader className="pb-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">{c.display_name}</h3>
                    <p className="text-[11px] font-mono text-slate-400 mt-0.5">{c.feature_flag}</p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge variant={c.feature_enabled ? "success" : "neutral"} size="sm">
                      {c.feature_enabled ? "Flag ON" : "Flag OFF"}
                    </Badge>
                    <Badge variant={c.connection?.status === "connected" ? "primary" : "neutral"} size="sm">
                      {c.connection?.status || "disconnected"}
                    </Badge>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-slate-600">
                <div className="grid grid-cols-2 gap-2 bg-slate-50 p-2.5 rounded-lg border border-slate-100">
                  <div>
                    <span className="text-[10px] uppercase text-slate-400 block">Credentials</span>
                    <span className="font-mono text-slate-800 flex items-center gap-1">
                      <Lock className="w-3 h-3 text-emerald-600" />
                      {c.connection?.has_credentials ? `Encrypted (${c.connection.token_preview})` : "Not connected"}
                    </span>
                  </div>
                  <div>
                    <span className="text-[10px] uppercase text-slate-400 block">Sync Cursor</span>
                    <span className="font-mono text-slate-800">{c.connection?.sync_cursor || "initial"}</span>
                  </div>
                </div>

                {c.connection?.last_error && (
                  <p className="text-[11px] text-rose-600 bg-rose-50 p-2 rounded border border-rose-100">
                    Last Error: {c.connection.last_error}
                  </p>
                )}

                <div className="flex items-center gap-2 pt-1">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!c.feature_enabled || busyProvider === c.provider}
                    onClick={() => handleConnectMockOAuth(c.provider)}
                  >
                    Connect OAuth ({c.mock_mode ? "Mock" : "Live"})
                  </Button>
                  <Button
                    size="sm"
                    disabled={!c.feature_enabled || !c.connection?.has_credentials || busyProvider === c.provider}
                    onClick={() => handleSyncNow(c.provider)}
                  >
                    Sync Now
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Tab 2: Sync Health */}
      {activeTab === "sync_health" && (
        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold text-slate-900">Connector Sync Runs</h2>
          </CardHeader>
          <CardContent className="p-0">
            {syncRuns.length === 0 ? (
              <p className="p-6 text-xs text-slate-500">No connector sync runs recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                    <tr>
                      <th className="px-4 py-3">Provider</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Cursor</th>
                      <th className="px-4 py-3">Fetched / Upserted / Deleted</th>
                      <th className="px-4 py-3">ACL Updates</th>
                      <th className="px-4 py-3">Retries</th>
                      <th className="px-4 py-3">Started</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {syncRuns.map((r) => (
                      <tr key={r.id}>
                        <td className="px-4 py-3 font-mono font-semibold text-slate-900">{r.provider}</td>
                        <td className="px-4 py-3">
                          <Badge variant={r.status === "completed" ? "success" : "danger"} size="sm">
                            {r.status}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 font-mono text-slate-500">
                          {r.cursor_before || "init"} -&gt; {r.cursor_after || "-"}
                        </td>
                        <td className="px-4 py-3 font-mono">
                          {r.items_fetched} / {r.items_upserted} / {r.items_deleted}
                        </td>
                        <td className="px-4 py-3 font-mono">{r.acl_updates}</td>
                        <td className="px-4 py-3 font-mono">{r.retries_attempted}</td>
                        <td className="px-4 py-3 text-slate-500">
                          {new Date(r.started_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Tab 3: Users & ACL Groups */}
      {activeTab === "users" && (
        <Card>
          <CardHeader>
            <h2 className="text-sm font-semibold text-slate-900">Workspace Users & Source ACL Group Mapping</h2>
          </CardHeader>
          <CardContent className="p-0">
            {user?.role !== "admin" ? (
              <p className="p-6 text-xs text-slate-500">Admin role required to view and edit user ACL groups.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                    <tr>
                      <th className="px-4 py-3">User</th>
                      <th className="px-4 py-3">Role / Provider</th>
                      <th className="px-4 py-3">Mapped ACL Groups (comma-separated)</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {users.map((u) => (
                      <tr key={u.id}>
                        <td className="px-4 py-3">
                          <div className="font-semibold text-slate-900">{u.full_name}</div>
                          <div className="text-[11px] font-mono text-slate-400">{u.email}</div>
                        </td>
                        <td className="px-4 py-3">
                          <Badge variant="neutral" size="sm">
                            {u.role} · {u.auth_provider}
                          </Badge>
                        </td>
                        <td className="px-4 py-3">
                          <input
                            type="text"
                            value={groupDrafts[u.id] ?? ""}
                            onChange={(e) => setGroupDrafts({ ...groupDrafts, [u.id]: e.target.value })}
                            placeholder="sre-oncall, payments-eng"
                            className="w-full max-w-sm px-2.5 py-1.5 border border-slate-200 rounded-md text-xs font-mono"
                          />
                        </td>
                        <td className="px-4 py-3 text-right">
                          <Button size="sm" variant="secondary" onClick={() => handleSaveUserGroups(u.id)}>
                            Save Groups
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Tab 4: Audit Log */}
      {activeTab === "audit" && (
        <Card>
          <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-slate-900">Security & RAG Access Audit Log</h2>
            <div className="flex items-center gap-2 flex-wrap">
              <form onSubmit={handleFilterAudit} className="flex items-center gap-2">
                <Input
                  placeholder="Filter action (e.g. acl_denied)"
                  value={auditActionFilter}
                  onChange={(e) => setAuditActionFilter(e.target.value)}
                  className="h-8 text-xs w-44"
                />
                <Input
                  placeholder="User email"
                  value={auditUserFilter}
                  onChange={(e) => setAuditUserFilter(e.target.value)}
                  className="h-8 text-xs w-40"
                />
                <Button type="submit" size="sm" variant="secondary">
                  Filter
                </Button>
              </form>
              {currentWorkspace && (
                <Button
                  size="sm"
                  onClick={() => adminService.downloadAuditLogsJsonl(currentWorkspace.id)}
                >
                  <Download className="w-3.5 h-3.5 mr-1.5" />
                  Export JSONL
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {auditLogs.length === 0 ? (
              <p className="p-6 text-xs text-slate-500">No audit events matched.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                    <tr>
                      <th className="px-4 py-3">Time</th>
                      <th className="px-4 py-3">Actor</th>
                      <th className="px-4 py-3">Action</th>
                      <th className="px-4 py-3">Query / Event</th>
                      <th className="px-4 py-3">Docs Informed / Denied</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {auditLogs.map((a) => (
                      <tr key={a.id}>
                        <td className="px-4 py-3 text-slate-500 whitespace-nowrap">
                          {new Date(a.created_at).toLocaleString()}
                        </td>
                        <td className="px-4 py-3 font-mono text-slate-800">{a.user_email}</td>
                        <td className="px-4 py-3">
                          <Badge variant={a.action === "acl_denied" ? "danger" : "primary"} size="sm">
                            {a.action}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-slate-700 max-w-xs truncate">
                          {a.query_text || JSON.stringify(a.metadata)}
                        </td>
                        <td className="px-4 py-3 font-mono text-slate-600">
                          accessed: {a.accessed_document_ids.length}
                          {a.denied_document_ids.length > 0 && ` | denied: ${a.denied_document_ids.length}`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {activeTab === "ingestion" && currentWorkspace && (
        <GovernanceTabs workspaceId={currentWorkspace.id} mode="ingestion" />
      )}

      {activeTab === "governance" && currentWorkspace && (
        <GovernanceTabs workspaceId={currentWorkspace.id} mode="governance" />
      )}

      {activeTab === "ops" && currentWorkspace && (
        <OpsObservabilityPanel workspaceId={currentWorkspace.id} />
      )}
    </div>
  );
};
