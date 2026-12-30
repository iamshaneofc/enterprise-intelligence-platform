import React, { useEffect, useState } from "react";
import { RefreshCw, RotateCcw, ShieldAlert, CheckCircle2, Download, Database } from "lucide-react";
import {
  FreshnessReport,
  GovernancePolicy,
  IngestionJobItem,
  IngestionManifestItem,
  governanceService,
} from "@/services/governanceService";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";

interface Props {
  workspaceId: string;
  mode: "ingestion" | "governance";
}

export const GovernanceTabs: React.FC<Props> = ({ workspaceId, mode }) => {
  const [jobs, setJobs] = useState<IngestionJobItem[]>([]);
  const [manifests, setManifests] = useState<IngestionManifestItem[]>([]);
  const [freshness, setFreshness] = useState<FreshnessReport | null>(null);
  const [policy, setPolicy] = useState<GovernancePolicy | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    setErr(null);
    try {
      if (mode === "ingestion") {
        const [j, m] = await Promise.all([
          governanceService.listJobs(workspaceId),
          governanceService.listManifests(workspaceId),
        ]);
        setJobs(j.jobs || []);
        setManifests(m.manifests || []);
      } else {
        const [f, p] = await Promise.all([
          governanceService.getFreshness(workspaceId),
          governanceService.getPolicies(workspaceId),
        ]);
        setFreshness(f);
        setPolicy(p);
      }
    } catch (e: any) {
      setErr(e?.message || "Failed to load governance data.");
    }
  };

  useEffect(() => {
    void load();
  }, [workspaceId, mode]);

  const handleRetryJob = async (jobId: string) => {
    setNotice(null);
    setErr(null);
    try {
      const updated = await governanceService.retryJob(workspaceId, jobId);
      setNotice(`Retried job ${updated.filename}: status = ${updated.status}.`);
      await load();
    } catch (e: any) {
      setErr(e?.message || "Retry failed.");
    }
  };

  const handleSavePolicies = async () => {
    if (!policy) return;
    setNotice(null);
    setErr(null);
    try {
      const updated = await governanceService.updatePolicies(workspaceId, {
        retention_days: policy.retention_days,
        data_residency: policy.data_residency,
        freshness_sla_days: policy.freshness_sla_days,
        dlp_enabled: policy.dlp_enabled,
      });
      setPolicy(updated);
      setNotice(`Saved governance policies (Residency: ${updated.data_residency}, Retention: ${updated.retention_days}d).`);
    } catch (e: any) {
      setErr(e?.message || "Failed to save policies.");
    }
  };

  const handleExportTenant = async () => {
    try {
      const data = await governanceService.exportTenantData(workspaceId);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${policy?.workspace_slug || workspaceId}-tenant-export.json`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice("Exported tenant JSON archive.");
    } catch (e: any) {
      setErr(e?.message || "Tenant export failed.");
    }
  };

  return (
    <div className="space-y-4">
      {err && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{err}</div>}
      {notice && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{notice}</div>}

      {mode === "ingestion" && (
        <>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Ingestion Queue &amp; Dead-Letter Jobs</h2>
              <Button size="sm" variant="secondary" onClick={load}>
                <RefreshCw className="w-3.5 h-3.5 mr-1.5" /> Refresh
              </Button>
            </CardHeader>
            <CardContent className="p-0">
              {jobs.length === 0 ? (
                <p className="p-6 text-xs text-slate-500">No queued ingestion jobs recorded yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                      <tr>
                        <th className="px-4 py-2.5">File</th>
                        <th className="px-4 py-2.5">Status</th>
                        <th className="px-4 py-2.5">Attempts</th>
                        <th className="px-4 py-2.5">DLP Masked</th>
                        <th className="px-4 py-2.5">Error / Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {jobs.map((j) => (
                        <tr key={j.id}>
                          <td className="px-4 py-2.5 font-mono text-slate-900">{j.filename}</td>
                          <td className="px-4 py-2.5">
                            <Badge variant={j.status === "completed" ? "success" : j.status === "dead_letter" ? "danger" : "warning"} size="sm">
                              {j.status}
                            </Badge>
                          </td>
                          <td className="px-4 py-2.5 font-mono">{j.attempt_count}/{j.max_attempts}</td>
                          <td className="px-4 py-2.5 font-mono">
                            {j.dlp_findings_count > 0 ? `${j.dlp_findings_count} (${j.dlp_redacted_types.join(", ")})` : "0"}
                          </td>
                          <td className="px-4 py-2.5">
                            {j.status === "dead_letter" ? (
                              <div className="flex items-center gap-2">
                                <span className="text-rose-600 truncate max-w-xs">{j.error_message}</span>
                                <Button size="sm" variant="secondary" onClick={() => handleRetryJob(j.id)}>
                                  <RotateCcw className="w-3 h-3 mr-1" /> Retry
                                </Button>
                              </div>
                            ) : (
                              <span className="text-slate-400">{j.error_message || "OK"}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><h2 className="text-sm font-semibold text-slate-900">Ingestion Run Manifests</h2></CardHeader>
            <CardContent className="p-0">
              {manifests.length === 0 ? (
                <p className="p-6 text-xs text-slate-500">No batch manifests recorded.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                      <tr>
                        <th className="px-4 py-2.5">Run Type</th>
                        <th className="px-4 py-2.5">Succeeded / Total</th>
                        <th className="px-4 py-2.5">Dead-Letter</th>
                        <th className="px-4 py-2.5">DLP Redactions</th>
                        <th className="px-4 py-2.5">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {manifests.map((m) => (
                        <tr key={m.id}>
                          <td className="px-4 py-2.5 font-mono">{m.run_type}</td>
                          <td className="px-4 py-2.5 font-mono">{m.succeeded_items} / {m.total_items}</td>
                          <td className="px-4 py-2.5 font-mono text-rose-600">{m.dead_letter_items}</td>
                          <td className="px-4 py-2.5 font-mono">{m.dlp_redactions}</td>
                          <td className="px-4 py-2.5 text-slate-500">{new Date(m.created_at).toLocaleString()}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}

      {mode === "governance" && (
        <>
          {policy && (
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                  <Database className="w-4 h-4 text-blue-600" /> Retention, Data Residency &amp; DLP Policy
                </h2>
                <Button size="sm" variant="secondary" onClick={handleExportTenant}>
                  <Download className="w-3.5 h-3.5 mr-1.5" /> Export Tenant Data
                </Button>
              </CardHeader>
              <CardContent className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                <div>
                  <label className="text-[11px] font-medium text-slate-600 block mb-1">Data Residency</label>
                  <select
                    value={policy.data_residency}
                    onChange={(e) => setPolicy({ ...policy, data_residency: e.target.value })}
                    className="w-full px-2.5 py-1.5 border border-slate-200 rounded-md text-xs font-mono"
                  >
                    {policy.valid_residencies.map((r) => <option key={r} value={r}>{r}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-[11px] font-medium text-slate-600 block mb-1">Retention (Days)</label>
                  <input
                    type="number"
                    min={1}
                    value={policy.retention_days}
                    onChange={(e) => setPolicy({ ...policy, retention_days: Number(e.target.value) || 365 })}
                    className="w-full px-2.5 py-1.5 border border-slate-200 rounded-md text-xs font-mono"
                  />
                </div>
                <div>
                  <label className="text-[11px] font-medium text-slate-600 block mb-1">Freshness SLA (Days)</label>
                  <input
                    type="number"
                    min={1}
                    value={policy.freshness_sla_days}
                    onChange={(e) => setPolicy({ ...policy, freshness_sla_days: Number(e.target.value) || 90 })}
                    className="w-full px-2.5 py-1.5 border border-slate-200 rounded-md text-xs font-mono"
                  />
                </div>
                <div className="flex flex-col justify-end gap-2">
                  <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                    <input
                      type="checkbox"
                      checked={policy.dlp_enabled}
                      onChange={(e) => setPolicy({ ...policy, dlp_enabled: e.target.checked })}
                    />
                    Pre-index DLP Secret/PII Masking
                  </label>
                  <Button size="sm" onClick={handleSavePolicies}>Save Governance Policy</Button>
                </div>
              </CardContent>
            </Card>
          )}

          {freshness && (
            <Card>
              <CardHeader><h2 className="text-sm font-semibold text-slate-900">Content Freshness Alerts &amp; Ownership</h2></CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                  <div className="p-2.5 bg-slate-50 rounded border border-slate-200">Total Docs: <strong className="font-mono">{freshness.counts.total}</strong></div>
                  <div className="p-2.5 bg-emerald-50 rounded border border-emerald-200 text-emerald-800">Healthy: <strong className="font-mono">{freshness.counts.healthy}</strong></div>
                  <div className="p-2.5 bg-amber-50 rounded border border-amber-200 text-amber-800">Expiring Soon: <strong className="font-mono">{freshness.counts.expiring_soon}</strong></div>
                  <div className="p-2.5 bg-rose-50 rounded border border-rose-200 text-rose-800">Stale: <strong className="font-mono">{freshness.counts.stale}</strong></div>
                  <div className="p-2.5 bg-orange-50 rounded border border-orange-200 text-orange-800">Unowned: <strong className="font-mono">{freshness.counts.missing_owner}</strong></div>
                </div>
                {freshness.alerts.length === 0 ? (
                  <p className="text-slate-500 flex items-center gap-1.5"><CheckCircle2 className="w-4 h-4 text-emerald-600" /> All documents within freshness SLA and assigned owners.</p>
                ) : (
                  <div className="space-y-2">
                    {freshness.alerts.slice(0, 12).map((a) => (
                      <div key={a.document_id} className="p-2.5 rounded border border-slate-200 flex items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                            <ShieldAlert className="w-3.5 h-3.5 text-amber-600" /> {a.title}
                          </div>
                          <div className="text-[11px] text-slate-500 font-mono">Owner: {a.owner} · {a.reason}</div>
                        </div>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={async () => {
                            await governanceService.acknowledgeFreshness(workspaceId, a.document_id);
                            setNotice(`Acknowledged freshness review for ${a.title}.`);
                            await load();
                          }}
                        >
                          Acknowledge
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
};
