import React, { useEffect, useState } from "react";
import { Share2, Download, CheckCircle2, AlertTriangle, RefreshCw } from "lucide-react";
import { CitationSnippet } from "@/services/intelligenceService";
import {
  ActionTrackerResponse,
  ComparisonMatrixResponse,
  ExecutiveBriefResponse,
  phase4Service,
  RecurrenceRadarResponse,
  RiskHeatmapResponse,
} from "@/services/phase4Service";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

export type Phase4VisualTab = "heatmap" | "radar" | "actions" | "matrix" | "brief";

interface Props {
  workspaceId: string;
  tab: Phase4VisualTab;
  onSelectCitation: (c: CitationSnippet) => void;
}

export const Phase4VisualTabs: React.FC<Props> = ({ workspaceId, tab, onSelectCitation }) => {
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [heatmap, setHeatmap] = useState<RiskHeatmapResponse | null>(null);
  const [radar, setRadar] = useState<RecurrenceRadarResponse | null>(null);
  const [actionsResp, setActionsResp] = useState<ActionTrackerResponse | null>(null);
  const [matrixQuestions, setMatrixQuestions] = useState(
    "What triggered the outage?\nHow was mitigation performed?"
  );
  const [matrix, setMatrix] = useState<ComparisonMatrixResponse | null>(null);
  const [brief, setBrief] = useState<ExecutiveBriefResponse | null>(null);
  const [shareUrl, setShareUrl] = useState<string | null>(null);

  const loadTab = async () => {
    setLoading(true);
    setErr(null);
    try {
      if (tab === "heatmap") setHeatmap(await phase4Service.getRiskHeatmap(workspaceId));
      if (tab === "radar") setRadar(await phase4Service.getRecurrenceRadar(workspaceId));
      if (tab === "actions") setActionsResp(await phase4Service.listActions(workspaceId));
      if (tab === "matrix") {
        const qs = matrixQuestions.split("\n").map((s) => s.trim()).filter(Boolean);
        setMatrix(await phase4Service.buildMatrix(workspaceId, [], qs));
      }
      if (tab === "brief") setBrief(await phase4Service.getExecutiveBrief(workspaceId));
    } catch (e: any) {
      setErr(e?.message || "Failed to load Phase 4 visual.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadTab();
  }, [workspaceId, tab]);

  return (
    <div className="space-y-4">
      {err && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{err}</div>}

      {tab === "heatmap" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Service Risk Heatmap (Frequency x Severity x Recency)</h2>
              <p className="text-xs text-slate-500">Click any hot cell to open underlying cited incident sources.</p>
            </div>
            <Button size="sm" variant="secondary" onClick={loadTab} isLoading={loading}>
              <RefreshCw className="w-3.5 h-3.5 mr-1.5" /> Refresh
            </Button>
          </div>
          {heatmap && (
            <div className="overflow-x-auto">
              {heatmap.services.length === 0 ? (
                <p className="text-xs text-slate-500">No incident records in accessible documents yet.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                      <th className="px-3 py-2">Service</th>
                      <th className="px-3 py-2">Risk Score</th>
                      {heatmap.weeks.map((wk) => (
                        <th key={wk} className="px-3 py-2 font-mono">{wk}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {heatmap.services.map((svc) => (
                      <tr key={svc.service}>
                        <td className="px-3 py-2 font-mono font-semibold text-slate-900">{svc.service}</td>
                        <td className="px-3 py-2 font-mono font-bold text-rose-700">{svc.total_risk}</td>
                        {heatmap.weeks.map((wk) => {
                          const cell = svc.weeks[wk];
                          if (!cell) return <td key={wk} className="px-3 py-2 text-slate-300">-</td>;
                          const cls =
                            cell.risk_score >= 4
                              ? "bg-rose-100 text-rose-800 border-rose-300"
                              : cell.risk_score >= 2
                              ? "bg-amber-100 text-amber-800 border-amber-200"
                              : "bg-blue-50 text-blue-700 border-blue-200";
                          return (
                            <td key={wk} className="px-3 py-2">
                              <button
                                type="button"
                                onClick={() => cell.citations[0] && onSelectCitation(cell.citations[0])}
                                className={`px-2 py-1 rounded border font-mono text-[11px] ${cls}`}
                              >
                                {cell.incident_count} ({cell.max_severity})
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "radar" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Recurrence Radar (Clustered Repeat Root Causes)</h2>
              <p className="text-xs text-slate-500">Groups repeating failure modes across ACL-visible incident logs.</p>
            </div>
            <Button size="sm" variant="secondary" onClick={loadTab} isLoading={loading}>Refresh</Button>
          </div>
          {radar && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {radar.clusters.map((c) => (
                <div key={c.cluster_id} className="p-3.5 rounded-lg border border-slate-200 bg-slate-50/50 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{c.root_cause}</span>
                    <span className={`px-2 py-0.5 rounded font-mono text-[11px] ${c.is_repeat ? "bg-rose-100 text-rose-800" : "bg-slate-200 text-slate-700"}`}>
                      {c.count} match{c.count > 1 ? "es" : ""} {c.is_repeat ? "· REPEAT" : ""}
                    </span>
                  </div>
                  <div className="text-[11px] font-mono text-slate-500">Services: {c.services.join(", ")}</div>
                  <div className="space-y-1">
                    {c.examples.map((ex) => (
                      <button
                        key={ex.chunk_id + ex.document_id}
                        type="button"
                        onClick={() => onSelectCitation(ex)}
                        className="w-full text-left px-2.5 py-1.5 rounded bg-white border border-slate-200 hover:border-blue-400 flex items-center justify-between text-[11px]"
                      >
                        <span className="font-medium text-slate-800 truncate">{ex.document_title}</span>
                        <span className="font-mono text-slate-400 ml-2 shrink-0">{ex.severity}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "actions" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Postmortem Action Tracker</h2>
              <p className="text-xs text-slate-500">Extracted follow-ups with owner, due date, overdue alerts, and source links.</p>
            </div>
            <Button size="sm" variant="secondary" onClick={loadTab} isLoading={loading}>Sync Actions</Button>
          </div>
          {actionsResp && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                <div className="p-2.5 bg-slate-50 rounded border border-slate-200">Total: <strong className="font-mono">{actionsResp.summary.total}</strong></div>
                <div className="p-2.5 bg-blue-50 rounded border border-blue-200 text-blue-800">Open: <strong className="font-mono">{actionsResp.summary.open}</strong></div>
                <div className="p-2.5 bg-rose-50 rounded border border-rose-200 text-rose-800">Overdue: <strong className="font-mono">{actionsResp.summary.overdue}</strong></div>
                <div className="p-2.5 bg-emerald-50 rounded border border-emerald-200 text-emerald-800">Done: <strong className="font-mono">{actionsResp.summary.done}</strong></div>
              </div>
              <div className="space-y-2">
                {actionsResp.actions.map((a) => (
                  <div
                    key={a.id}
                    className={`p-3 rounded-lg border text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 ${
                      a.is_overdue ? "border-rose-300 bg-rose-50/40" : "border-slate-200"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() =>
                        onSelectCitation({
                          document_id: a.document_id,
                          document_title: a.document_title,
                          chunk_id: a.chunk_id || "",
                          excerpt: a.excerpt,
                        })
                      }
                      className="text-left space-y-0.5 flex-1"
                    >
                      <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                        {a.is_overdue ? <AlertTriangle className="w-3.5 h-3.5 text-rose-600 shrink-0" /> : <CheckCircle2 className="w-3.5 h-3.5 text-slate-400 shrink-0" />}
                        <span>{a.title}</span>
                      </div>
                      <div className="text-[11px] text-slate-500 font-mono">
                        Source: {a.document_title} · Owner: {a.owner} · Due: {a.due_date || "Unset"} {a.is_overdue ? "· OVERDUE" : ""}
                      </div>
                    </button>
                    <select
                      value={a.status}
                      onChange={async (e) => {
                        await phase4Service.updateAction(workspaceId, a.id, e.target.value as any);
                        await loadTab();
                      }}
                      className="px-2 py-1 border border-slate-200 rounded text-xs font-mono bg-white self-start sm:self-center"
                    >
                      <option value="open">open</option>
                      <option value="in_progress">in_progress</option>
                      <option value="done">done</option>
                    </select>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {tab === "matrix" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Document x Question Comparison Matrix</h2>
              <p className="text-xs text-slate-500">Every populated cell cites its source chunk; missing coverage displays no_evidence.</p>
            </div>
            <div className="flex items-center gap-2">
              <Button size="sm" onClick={loadTab} isLoading={loading}>Run Matrix</Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={async () => {
                  const qs = matrixQuestions.split("\n").map((s) => s.trim()).filter(Boolean);
                  const res = await phase4Service.buildMatrix(workspaceId, [], qs, "csv");
                  if (res.exported_text) {
                    const blob = new Blob([res.exported_text], { type: "text/csv" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "comparison_matrix.csv";
                    a.click();
                    URL.revokeObjectURL(url);
                  }
                }}
              >
                <Download className="w-3.5 h-3.5 mr-1" /> CSV
              </Button>
            </div>
          </div>
          <textarea
            value={matrixQuestions}
            onChange={(e) => setMatrixQuestions(e.target.value)}
            rows={2}
            className="w-full p-2.5 border border-slate-200 rounded-lg text-xs font-mono"
            placeholder="One question per line..."
          />
          {matrix && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                    <th className="px-3 py-2">Question</th>
                    {matrix.documents.map((d) => <th key={d.id} className="px-3 py-2">{d.title}</th>)}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {matrix.rows.map((r) => (
                    <tr key={r.question}>
                      <td className="px-3 py-2 font-semibold text-slate-800">{r.question}</td>
                      {matrix.documents.map((d) => {
                        const cell = r.cells[d.id];
                        return (
                          <td key={d.id} className="px-3 py-2 align-top">
                            {cell?.has_evidence && cell.citation ? (
                              <button
                                type="button"
                                onClick={() => cell.citation && onSelectCitation(cell.citation)}
                                className="text-left p-2 rounded bg-emerald-50/50 border border-emerald-200 hover:bg-emerald-50 text-[11px] line-clamp-3"
                              >
                                {cell.answer}
                              </button>
                            ) : (
                              <span className="inline-block px-2 py-0.5 rounded border border-dashed border-slate-300 bg-slate-50 text-slate-400 font-mono text-[10px]">
                                no_evidence
                              </span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "brief" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Weekly Executive Intelligence Brief</h2>
              <p className="text-xs text-slate-500">Top risks, repeat causes, MTTR trend, overdue actions, stale docs, and unanswered queries.</p>
            </div>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                onClick={async () => {
                  const res = await phase4Service.shareExecutiveBrief(workspaceId);
                  setShareUrl(res.share_path);
                }}
              >
                <Share2 className="w-3.5 h-3.5 mr-1.5" /> Create Share Link
              </Button>
              <Button size="sm" onClick={loadTab} isLoading={loading}>Refresh Brief</Button>
            </div>
          </div>
          {shareUrl && (
            <div className="p-2.5 rounded-lg bg-blue-50 border border-blue-200 text-xs text-blue-800 font-mono">
              Read-only share endpoint: {shareUrl}
            </div>
          )}
          {brief && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
              <div className="p-3 rounded-lg border border-slate-200 bg-slate-50">
                <div className="font-semibold text-slate-900 mb-1">Top Service Risks</div>
                {brief.top_risks.map((r) => (
                  <div key={r.service} className="font-mono text-[11px] flex justify-between">
                    <span>{r.service}</span><span>risk={r.total_risk}</span>
                  </div>
                ))}
              </div>
              <div className="p-3 rounded-lg border border-slate-200 bg-slate-50">
                <div className="font-semibold text-slate-900 mb-1">MTTR Trend (Cited Timelines)</div>
                <div className="font-mono text-lg font-bold text-slate-900">
                  {brief.mttr_trend.avg_minutes !== null ? `${brief.mttr_trend.avg_minutes} min` : "Insufficient Timeline Data"}
                </div>
                <div className="text-[11px] text-slate-500">Samples: {brief.mttr_trend.sample_count}</div>
              </div>
              <div className="p-3 rounded-lg border border-slate-200 bg-slate-50">
                <div className="font-semibold text-slate-900 mb-1">Governance Counters</div>
                <div className="text-[11px] space-y-0.5 font-mono">
                  <div>Overdue Actions: {brief.overdue_actions.length}</div>
                  <div>Stale Doc Alerts: {brief.stale_docs.length}</div>
                  <div>Not-Helpful / Unanswered: {brief.unanswered_questions.length}</div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
