import React, { useState, useEffect } from "react";
import { useAuth } from "@/context/AuthContext";
import {
  intelligenceService,
  CitationSnippet,
  TimelineResponse,
  CausalGraphResponse,
  ConfidenceBoardResponse,
  FilteredSearchResponse,
  CoverageMapResponse,
  DecayForecastResponse,
  ContradictionMapResponse,
} from "@/services/intelligenceService";
import {
  Clock,
  GitBranch,
  ShieldAlert,
  Search,
  AlertTriangle,
  UserX,
  FileText,
  X,
  CheckCircle2,
  Filter,
  Grid,
  Hourglass,
  Split,
  Flame,
  Radar,
  ListChecks,
  Columns,
  FileSpreadsheet,
} from "lucide-react";
import { Phase4VisualTabs, Phase4VisualTab } from "@/components/Phase4VisualTabs";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

type TabId = "timeline" | "causal" | "confidence" | "search" | "coverage" | "decay" | "contradictions" | Phase4VisualTab;

const STAGE_STYLE: Record<string, string> = {
  trigger: "bg-rose-100 text-rose-700 border-rose-200",
  detection: "bg-amber-100 text-amber-800 border-amber-200",
  escalation: "bg-orange-100 text-orange-800 border-orange-200",
  mitigation: "bg-blue-100 text-blue-700 border-blue-200",
  resolution: "bg-emerald-100 text-emerald-700 border-emerald-200",
};

const STRENGTH_STYLE: Record<string, { card: string; badge: string; label: string }> = {
  strong: {
    card: "border-emerald-200 bg-emerald-50/40",
    badge: "bg-emerald-100 text-emerald-800",
    label: "Strong Evidence",
  },
  partial: {
    card: "border-amber-200 bg-amber-50/40",
    badge: "bg-amber-100 text-amber-800",
    label: "Partial Evidence",
  },
  contradicted: {
    card: "border-rose-300 bg-rose-50/60",
    badge: "bg-rose-100 text-rose-800",
    label: "Contradicted",
  },
  no_evidence: {
    card: "border-dashed border-slate-300 bg-slate-50 text-slate-500",
    badge: "bg-slate-200 text-slate-700",
    label: "No Evidence",
  },
};

export const VisualIntelligence: React.FC = () => {
  const { currentWorkspace } = useAuth();
  const [tab, setTab] = useState<TabId>("timeline");
  const [selectedCitation, setSelectedCitation] = useState<CitationSnippet | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Timeline state
  const [timelineQuery, setTimelineQuery] = useState("");
  const [timeline, setTimeline] = useState<TimelineResponse | null>(null);

  // Causal graph state
  const [causalQuery, setCausalQuery] = useState("root cause database pool latency");
  const [causal, setCausal] = useState<CausalGraphResponse | null>(null);

  // Confidence board state
  const [cbQuestion, setCbQuestion] = useState("What caused the database connection pool outage and how was it mitigated?");
  const [cbAnswer, setCbAnswer] = useState(
    "The connection pool exhausted 200 connections after an unindexed query on billing_ledger. Lowering acquisition timeout from 60s to 5s mitigated the outage. The cloud infrastructure bill tripled to $95,000 during the incident."
  );
  const [board, setBoard] = useState<ConfidenceBoardResponse | null>(null);

  // Filtered search state
  const [searchQuery, setSearchQuery] = useState("db pool outage and how did p95 latency recover");
  const [serviceFilter, setServiceFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [ownerFilter, setOwnerFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [docTypeFilter, setDocTypeFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [includeSuperseded, setIncludeSuperseded] = useState(true);
  const [searchResp, setSearchResp] = useState<FilteredSearchResponse | null>(null);
  const [coverageMap, setCoverageMap] = useState<CoverageMapResponse | null>(null);
  const [decayForecast, setDecayForecast] = useState<DecayForecastResponse | null>(null);
  const [contradictionMap, setContradictionMap] = useState<ContradictionMapResponse | null>(null);

  const wsId = currentWorkspace?.id;

  const loadTimeline = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setTimeline(await intelligenceService.getTimeline(wsId, timelineQuery || undefined));
    } catch (e: any) {
      setError(e?.message || "Failed to load incident timeline.");
    } finally {
      setLoading(false);
    }
  };

  const loadCausal = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setCausal(await intelligenceService.getCausalGraph(wsId, causalQuery));
    } catch (e: any) {
      setError(e?.message || "Failed to build causal chain graph.");
    } finally {
      setLoading(false);
    }
  };

  const loadBoard = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setBoard(await intelligenceService.getConfidenceBoard(wsId, cbQuestion, cbAnswer));
    } catch (e: any) {
      setError(e?.message || "Failed to compute confidence board.");
    } finally {
      setLoading(false);
    }
  };

  const runFilteredSearch = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setSearchResp(
        await intelligenceService.search(wsId, {
          query: searchQuery,
          service: serviceFilter || undefined,
          severity: severityFilter || undefined,
          owner: ownerFilter || undefined,
          source: sourceFilter || undefined,
          doc_type: docTypeFilter || undefined,
          date_from: dateFrom || undefined,
          include_superseded: includeSuperseded,
          enable_reranker: true,
          enable_query_rewrite: true,
        })
      );
    } catch (e: any) {
      setError(e?.message || "Filtered search failed.");
    } finally {
      setLoading(false);
    }
  };

  const loadCoverage = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setCoverageMap(await intelligenceService.getCoverageMap(wsId));
    } catch (e: any) {
      setError(e?.message || "Failed to load coverage map.");
    } finally {
      setLoading(false);
    }
  };

  const loadDecay = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setDecayForecast(await intelligenceService.getDecayForecast(wsId));
    } catch (e: any) {
      setError(e?.message || "Failed to load decay forecast.");
    } finally {
      setLoading(false);
    }
  };

  const loadContradictions = async () => {
    if (!wsId) return;
    setLoading(true);
    setError(null);
    try {
      setContradictionMap(await intelligenceService.getContradictionMap(wsId));
    } catch (e: any) {
      setError(e?.message || "Failed to load contradiction map.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!wsId) return;
    if (tab === "timeline" && !timeline) void loadTimeline();
    if (tab === "causal" && !causal) void loadCausal();
    if (tab === "confidence" && !board) void loadBoard();
    if (tab === "search" && !searchResp) void runFilteredSearch();
    if (tab === "coverage" && !coverageMap) void loadCoverage();
    if (tab === "decay" && !decayForecast) void loadDecay();
    if (tab === "contradictions" && !contradictionMap) void loadContradictions();
  }, [wsId, tab]);

  const TABS: { id: TabId; label: string; icon: React.ElementType }[] = [
    { id: "timeline", label: "Incident Timeline", icon: Clock },
    { id: "causal", label: "Causal Chain Graph", icon: GitBranch },
    { id: "confidence", label: "Confidence Board", icon: ShieldAlert },
    { id: "search", label: "Filtered Search", icon: Search },
    { id: "coverage", label: "Coverage Map", icon: Grid },
    { id: "decay", label: "Decay Forecast", icon: Hourglass },
    { id: "contradictions", label: "Contradiction Map", icon: Split },
    { id: "heatmap", label: "Risk Heatmap", icon: Flame },
    { id: "radar", label: "Recurrence Radar", icon: Radar },
    { id: "actions", label: "Action Tracker", icon: ListChecks },
    { id: "matrix", label: "Matrix", icon: Columns },
    { id: "brief", label: "Exec Brief", icon: FileSpreadsheet },
  ];

  // Causal DAG layout columns
  const cols = {
    cause: (causal?.nodes || []).filter((n) => n.type === "cause"),
    effect: (causal?.nodes || []).filter((n) => n.type === "effect"),
    blast_radius: (causal?.nodes || []).filter((n) => n.type === "blast_radius"),
  };
  const nodePos: Record<string, { x: number; y: number }> = {};
  cols.cause.forEach((n, i) => (nodePos[n.id] = { x: 24, y: 40 + i * 92 }));
  cols.effect.forEach((n, i) => (nodePos[n.id] = { x: 270, y: 40 + i * 92 }));
  cols.blast_radius.forEach((n, i) => (nodePos[n.id] = { x: 520, y: 40 + i * 92 }));

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Visual Incident Intelligence</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Every event, edge, and claim links directly to cited source passages. Weak or inferred evidence is shown visually weak.
          </p>
        </div>
        {timeline?.is_demo_data && (
          <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-medium bg-amber-100 text-amber-800 border border-amber-200 self-start">
            Synthetic Demo Corpus
          </span>
        )}
      </div>

      {/* Tabs */}
      <div className="flex gap-1.5 overflow-x-auto pb-1 border-b border-slate-200">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className={`shrink-0 inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-t-lg border-b-2 transition-colors ${
              tab === id
                ? "border-blue-600 text-blue-700 bg-blue-50/60"
                : "border-transparent text-slate-500 hover:text-slate-800 hover:bg-slate-100"
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      {/* TAB 1: Incident Timeline */}
      {tab === "timeline" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row gap-2">
            <Input
              placeholder="Filter incident by title/service (optional)"
              value={timelineQuery}
              onChange={(e) => setTimelineQuery(e.target.value)}
            />
            <Button onClick={loadTimeline} isLoading={loading}>
              Load Timeline
            </Button>
          </div>

          {timeline?.document_title && (
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
              <span className="font-medium text-slate-800">{timeline.document_title}</span>
              <div className="flex gap-3">
                <span>{timeline.events.length} events</span>
                <span className={timeline.gaps.length ? "text-amber-700 font-medium" : ""}>
                  {timeline.gaps.length} gap(s) &gt;30m
                </span>
                <span className={timeline.missing_owner_count ? "text-rose-700 font-medium" : ""}>
                  {timeline.missing_owner_count} missing owner(s)
                </span>
              </div>
            </div>
          )}

          {timeline && timeline.events.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              No timestamped incident timeline events found in this workspace yet. Ingest a postmortem or run the synthetic corpus seed.
            </p>
          ) : (
            <div className="space-y-3 pl-3 border-l-2 border-slate-200">
              {timeline?.events.map((ev) => {
                const gapAfter = timeline.gaps.find((g) => g.after_event_id === ev.id);
                return (
                  <React.Fragment key={ev.id}>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedCitation({
                          document_id: ev.document_id,
                          document_title: ev.document_title,
                          chunk_id: ev.chunk_id,
                          excerpt: ev.excerpt,
                          is_superseded: ev.is_superseded,
                        })
                      }
                      className="w-full text-left relative bg-white hover:bg-blue-50/40 border border-slate-200 rounded-lg p-3 transition-colors"
                    >
                      <span className="absolute -left-[21px] top-4 w-3 h-3 rounded-full bg-blue-600 ring-4 ring-white" />
                      <div className="flex flex-wrap items-center gap-2 mb-1">
                        <span className="font-mono text-[11px] font-semibold text-slate-700">{ev.timestamp}</span>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase border ${STAGE_STYLE[ev.stage] || "bg-slate-100 text-slate-700"}`}>
                          {ev.stage}
                        </span>
                        {ev.owner_missing ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-50 text-rose-700 border border-dashed border-rose-300">
                            <UserX className="w-3 h-3" /> Owner Unassigned
                          </span>
                        ) : (
                          <span className="text-[11px] text-slate-500">Owner: {ev.owner}</span>
                        )}
                        <span className="ml-auto text-[10px] text-blue-600 inline-flex items-center gap-1">
                          <FileText className="w-3 h-3" /> Cite source
                        </span>
                      </div>
                      <p className="text-xs text-slate-800">{ev.description}</p>
                    </button>

                    {gapAfter && (
                      <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-dashed border-amber-400 bg-amber-50 text-[11px] text-amber-800">
                        <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                        <span>{gapAfter.warning}</span>
                      </div>
                    )}
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Causal Chain Graph */}
      {tab === "causal" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row gap-2">
            <Input
              placeholder="Investigation query for causal chain"
              value={causalQuery}
              onChange={(e) => setCausalQuery(e.target.value)}
            />
            <Button onClick={loadCausal} isLoading={loading}>
              Build Graph
            </Button>
          </div>

          <div className="flex gap-4 text-[11px] text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-6 border-t-2 border-blue-600 inline-block" /> Cited edge
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-6 border-t-2 border-dashed border-slate-400 inline-block" /> Inferred edge
            </span>
          </div>

          {!causal || causal.nodes.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              {causal?.note || "No causal nodes generated yet."}
            </p>
          ) : (
            <div className="overflow-x-auto border border-slate-100 rounded-lg bg-slate-50/60 p-2">
              <svg width="740" height={Math.max(220, cols.cause.length * 100 + 60)} className="min-w-[720px]">
                <defs>
                  <marker id="arrow-solid" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                    <path d="M0,0 L8,4 L0,8 Z" fill="#2563eb" />
                  </marker>
                  <marker id="arrow-dashed" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                    <path d="M0,0 L8,4 L0,8 Z" fill="#64748b" />
                  </marker>
                </defs>
                <text x="24" y="20" className="fill-slate-500 text-[10px] font-semibold uppercase">Cause</text>
                <text x="270" y="20" className="fill-slate-500 text-[10px] font-semibold uppercase">Effect</text>
                <text x="520" y="20" className="fill-slate-500 text-[10px] font-semibold uppercase">Blast Radius</text>

                {causal.edges.map((e) => {
                  const s = nodePos[e.source];
                  const t = nodePos[e.target];
                  if (!s || !t) return null;
                  const isInferred = e.edge_type === "inferred";
                  return (
                    <g key={e.id} className="cursor-pointer" onClick={() => setSelectedCitation(e.citation)}>
                      <line
                        x1={s.x + 190}
                        y1={s.y + 28}
                        x2={t.x - 4}
                        y2={t.y + 28}
                        stroke={isInferred ? "#64748b" : "#2563eb"}
                        strokeWidth={isInferred ? 1.5 : 2}
                        strokeDasharray={isInferred ? "5,4" : undefined}
                        markerEnd={isInferred ? "url(#arrow-dashed)" : "url(#arrow-solid)"}
                      />
                    </g>
                  );
                })}

                {causal.nodes.map((n) => {
                  const p = nodePos[n.id];
                  if (!p) return null;
                  const isWeak = n.evidence_strength === "inferred" || n.evidence_strength === "partial";
                  return (
                    <g
                      key={n.id}
                      transform={`translate(${p.x}, ${p.y})`}
                      className="cursor-pointer"
                      onClick={() => setSelectedCitation(n.citation)}
                    >
                      <rect
                        width="190"
                        height="56"
                        rx="8"
                        fill="#ffffff"
                        stroke={isWeak ? "#94a3b8" : n.type === "cause" ? "#e11d48" : n.type === "effect" ? "#2563eb" : "#0f766e"}
                        strokeWidth="1.5"
                        strokeDasharray={isWeak ? "4,3" : undefined}
                      />
                      <text x="12" y="24" className="fill-slate-800 text-[11px] font-semibold">
                        {n.label.slice(0, 26)}
                      </text>
                      <text x="12" y="42" className="fill-slate-500 text-[9px]">
                        {n.evidence_strength.toUpperCase()} · Click to cite
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: Evidence Confidence Board */}
      {tab === "confidence" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="grid grid-cols-1 gap-3">
            <Input
              label="Question"
              value={cbQuestion}
              onChange={(e) => setCbQuestion(e.target.value)}
            />
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Answer to Verify</label>
              <textarea
                rows={3}
                value={cbAnswer}
                onChange={(e) => setCbAnswer(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs focus:ring-2 focus:ring-blue-500 focus:outline-none"
              />
            </div>
            <div>
              <Button onClick={loadBoard} isLoading={loading}>
                Score Claim Evidence
              </Button>
            </div>
          </div>

          {board && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
                {(["strong", "partial", "contradicted", "no_evidence"] as const).map((k) => (
                  <div key={k} className={`rounded-lg border p-2.5 ${STRENGTH_STYLE[k].card}`}>
                    <div className="text-lg font-bold text-slate-900">{board.summary[k]}</div>
                    <div className="text-[10px] font-semibold uppercase tracking-wide">{STRENGTH_STYLE[k].label}</div>
                  </div>
                ))}
              </div>
              <div className="space-y-2.5">
                {board.claims.map((c) => {
                  const st = STRENGTH_STYLE[c.strength];
                  return (
                    <div key={c.id} className={`rounded-lg border p-3 ${st.card}`}>
                      <div className="flex flex-wrap items-center gap-2 mb-1">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${st.badge}`}>
                          {st.label} ({Math.round(c.confidence * 100)}%)
                        </span>
                        {c.supporting[0] && (
                          <button
                            type="button"
                            onClick={() => setSelectedCitation(c.supporting[0])}
                            className="ml-auto text-[10px] text-blue-600 hover:underline inline-flex items-center gap-1"
                          >
                            <CheckCircle2 className="w-3 h-3" /> {c.supporting[0].document_title}
                          </button>
                        )}
                      </div>
                      <p className="text-xs text-slate-800">{c.text}</p>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB 4: Filtered Search & Rewrite Trace */}
      {tab === "search" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row gap-2">
            <Input
              placeholder="Ask multi-hop incident query..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <Button onClick={runFilteredSearch} isLoading={loading}>
              <Filter className="w-3.5 h-3.5 mr-1.5" /> Search & Trace
            </Button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs">
            <Input placeholder="service" value={serviceFilter} onChange={(e) => setServiceFilter(e.target.value)} />
            <Input placeholder="severity (SEV-1)" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)} />
            <Input placeholder="source" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} />
            <Input placeholder="owner" value={ownerFilter} onChange={(e) => setOwnerFilter(e.target.value)} />
            <Input placeholder="doc_type" value={docTypeFilter} onChange={(e) => setDocTypeFilter(e.target.value)} />
            <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </div>

          <label className="inline-flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={includeSuperseded}
              onChange={(e) => setIncludeSuperseded(e.target.checked)}
            />
            Include superseded document versions (penalized &amp; badged)
          </label>

          {searchResp && (
            <div className="space-y-3">
              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-[11px] space-y-1">
                <div className="font-semibold text-slate-800">
                  Retrieval Trace · Reranker: <span className="font-mono">{searchResp.trace.reranker_provider}</span> · Docs after pre-filter: {searchResp.trace.allowed_docs_count}/{searchResp.trace.total_docs_count}
                </div>
                <div className="text-slate-600">
                  <strong>Sub-queries ({searchResp.trace.query_plan.sub_queries.length}):</strong>{" "}
                  {searchResp.trace.query_plan.sub_queries.join("  |  ")}
                </div>
              </div>

              <div className="space-y-2">
                {searchResp.results.map((r) => (
                  <button
                    key={r.chunk_id}
                    type="button"
                    onClick={() =>
                      setSelectedCitation({
                        document_id: r.document_id,
                        document_title: r.document_title,
                        chunk_id: r.chunk_id,
                        excerpt: r.content.slice(0, 420),
                        is_superseded: r.is_superseded,
                        version: r.version,
                      })
                    }
                    className={`w-full text-left rounded-lg border p-3 transition-colors hover:bg-blue-50/40 ${
                      r.is_superseded ? "border-dashed border-amber-300 bg-amber-50/20" : "border-slate-200"
                    }`}
                  >
                    <div className="flex flex-wrap items-center gap-2 mb-1">
                      <span className="text-xs font-semibold text-slate-900">{r.document_title}</span>
                      {r.version && <span className="text-[10px] font-mono bg-slate-100 px-1.5 py-0.5 rounded">v{r.version}</span>}
                      {r.is_superseded && (
                        <span className="text-[10px] font-semibold bg-amber-100 text-amber-800 px-1.5 py-0.5 rounded">
                          Superseded
                        </span>
                      )}
                      <span className="ml-auto font-mono text-[10px] text-slate-500">
                        score={r.score.toFixed(3)} · rrf={r.rrf_score.toFixed(4)} · rerank={r.rerank_score.toFixed(3)} · fresh={r.freshness_boost >= 0 ? "+" : ""}{r.freshness_boost.toFixed(3)}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 line-clamp-2">{r.content}</p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 5: Knowledge Coverage Map */}
      {tab === "coverage" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Knowledge Coverage Map (Service x Doc Type)</h2>
              <p className="text-xs text-slate-500">Click any populated cell to inspect cited source evidence; gaps highlight missing postmortems/runbooks.</p>
            </div>
            <Button size="sm" variant="secondary" onClick={loadCoverage} isLoading={loading}>Refresh Map</Button>
          </div>
          {coverageMap && (
            <>
              <div className="grid grid-cols-3 gap-3 text-xs">
                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">Accessible Docs: <strong className="font-mono">{coverageMap.summary.total_accessible_docs}</strong></div>
                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">Services: <strong className="font-mono">{coverageMap.summary.service_count}</strong></div>
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800">Coverage Gaps: <strong className="font-mono">{coverageMap.summary.coverage_gaps}</strong></div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-50 text-[10px] uppercase text-slate-500 border-y border-slate-200">
                      <th className="px-3 py-2">Service</th>
                      <th className="px-3 py-2">Core %</th>
                      {coverageMap.doc_types.map((dt) => <th key={dt} className="px-3 py-2">{dt}</th>)}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {coverageMap.services.map((row) => (
                      <tr key={row.service}>
                        <td className="px-3 py-2 font-mono font-semibold text-slate-900">{row.service}</td>
                        <td className="px-3 py-2 font-mono">{row.coverage_pct}%</td>
                        {coverageMap.doc_types.map((dt) => {
                          const cell = row.cells[dt];
                          return (
                            <td key={dt} className="px-3 py-2">
                              {cell?.count > 0 ? (
                                <button
                                  type="button"
                                  onClick={() => cell.citation && setSelectedCitation(cell.citation)}
                                  className="px-2 py-1 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-mono hover:bg-emerald-100"
                                >
                                  {cell.count} doc{cell.count > 1 ? "s" : ""}
                                </button>
                              ) : cell?.is_gap ? (
                                <span className="px-2 py-1 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px]">GAP</span>
                              ) : (
                                <span className="text-slate-300">-</span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB 6: Knowledge Decay Forecast */}
      {tab === "decay" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Knowledge Decay Forecast</h2>
              <p className="text-xs text-slate-500">30/60/90-day staleness forecast against workspace freshness SLA.</p>
            </div>
            <Button size="sm" variant="secondary" onClick={loadDecay} isLoading={loading}>Refresh Forecast</Button>
          </div>
          {decayForecast && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800">Stale Now: <strong className="font-mono">{decayForecast.buckets.stale_now}</strong></div>
                <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800">&lt;= 30d: <strong className="font-mono">{decayForecast.buckets.decay_30d}</strong></div>
                <div className="p-2.5 rounded-lg bg-blue-50 border border-blue-200 text-blue-800">&lt;= 60d: <strong className="font-mono">{decayForecast.buckets.decay_60d}</strong></div>
                <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800">Healthy: <strong className="font-mono">{decayForecast.buckets.healthy_90d_plus}</strong></div>
                <div className="p-2.5 rounded-lg bg-slate-100 border border-slate-200 text-slate-700">Superseded: <strong className="font-mono">{decayForecast.buckets.superseded}</strong></div>
              </div>
              <div className="space-y-2">
                {decayForecast.items.slice(0, 25).map((item) => (
                  <button
                    key={item.document_id}
                    type="button"
                    onClick={() => item.citation && setSelectedCitation(item.citation)}
                    className="w-full text-left p-3 rounded-lg border border-slate-200 hover:bg-slate-50 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div>
                      <div className="font-semibold text-slate-900">{item.title}</div>
                      <div className="text-[11px] text-slate-500 font-mono">
                        Owner: {item.owner || "UNASSIGNED"} · Age: {item.age_days}d · Effective: {item.effective_date}
                      </div>
                    </div>
                    <span className={`px-2 py-0.5 rounded text-[11px] font-medium ${item.status === "stale" ? "bg-rose-100 text-rose-800" : item.status === "expiring_soon" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800"}`}>
                      {item.status} ({item.days_until_stale >= 0 ? `${item.days_until_stale}d left` : `${Math.abs(item.days_until_stale)}d overdue`})
                    </span>
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB 7: Contradiction Map */}
      {tab === "contradictions" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Contradiction Map</h2>
              <p className="text-xs text-slate-500">Metric discrepancies detected across ACL-accessible docs. Click either source to inspect passages.</p>
            </div>
            <Button size="sm" variant="secondary" onClick={loadContradictions} isLoading={loading}>Scan Conflicts</Button>
          </div>
          {contradictionMap && (
            <>
              <div className="grid grid-cols-3 gap-3 text-xs">
                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">Total Pairs: <strong className="font-mono">{contradictionMap.summary.total_conflicts}</strong></div>
                <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800">Active Conflicts: <strong className="font-mono">{contradictionMap.summary.active_conflicts}</strong></div>
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800">Version Mismatches: <strong className="font-mono">{contradictionMap.summary.version_mismatches}</strong></div>
              </div>
              {contradictionMap.contradictions.length === 0 ? (
                <p className="text-xs text-slate-500 py-4">No conflicting metric specifications detected in accessible docs.</p>
              ) : (
                <div className="space-y-3">
                  {contradictionMap.contradictions.map((c) => (
                    <div key={c.id} className={`p-3 rounded-lg border text-xs space-y-2 ${c.kind === "active_conflict" ? "border-rose-300 bg-rose-50/40" : "border-amber-200 bg-amber-50/30"}`}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">{c.service} · <span className="font-mono">{c.metric}</span></span>
                        <span className={`px-2 py-0.5 rounded text-[10px] font-semibold ${c.kind === "active_conflict" ? "bg-rose-100 text-rose-800" : "bg-amber-100 text-amber-800"}`}>{c.kind}</span>
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <button type="button" onClick={() => setSelectedCitation(c.source_a)} className="text-left p-2.5 rounded bg-white border border-slate-200 hover:border-blue-400">
                          <div className="font-semibold text-slate-800">{c.source_a.document_title} <span className="font-mono text-blue-700">({c.source_a.value})</span></div>
                          <div className="text-[11px] text-slate-500 line-clamp-2 mt-0.5">{c.source_a.excerpt}</div>
                        </button>
                        <button type="button" onClick={() => setSelectedCitation(c.source_b)} className="text-left p-2.5 rounded bg-white border border-slate-200 hover:border-blue-400">
                          <div className="font-semibold text-slate-800">{c.source_b.document_title} <span className="font-mono text-blue-700">({c.source_b.value})</span></div>
                          <div className="text-[11px] text-slate-500 line-clamp-2 mt-0.5">{c.source_b.excerpt}</div>
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* TAB 8-12: Phase 4 Visual Completion */}
      {wsId && ["heatmap", "radar", "actions", "matrix", "brief"].includes(tab) && (
        <Phase4VisualTabs
          workspaceId={wsId}
          tab={tab as Phase4VisualTab}
          onSelectCitation={(c) => setSelectedCitation(c)}
        />
      )}

      {/* Shared Click-to-Source Citation Drawer */}
      {selectedCitation && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40">
          <div className="w-full max-w-md bg-white h-full shadow-2xl p-5 overflow-y-auto flex flex-col gap-3">
            <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-sm font-bold text-slate-900">{selectedCitation.document_title}</h3>
                <p className="text-[11px] font-mono text-slate-500">Chunk: {selectedCitation.chunk_id}</p>
                {selectedCitation.is_superseded && (
                  <span className="inline-block mt-1 text-[10px] font-semibold bg-amber-100 text-amber-800 px-2 py-0.5 rounded">
                    Superseded version — verify against newer docs
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => setSelectedCitation(null)}
                className="text-slate-400 hover:text-slate-700"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <pre className="whitespace-pre-wrap text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-3 font-sans leading-relaxed">
              {selectedCitation.excerpt}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
};

export default VisualIntelligence;
