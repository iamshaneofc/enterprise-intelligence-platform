import React, { useEffect, useState } from "react";
import {
  Play,
  Pause,
  Siren,
  GitPullRequest,
  FileWarning,
  BookOpen,
  MessageSquareWarning,
  DollarSign,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { CitationSnippet } from "@/services/intelligenceService";
import { phase4Service } from "@/services/phase4Service";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

type StudioTab = "replay" | "war_room" | "change_risk" | "pre_mortem" | "decisions" | "impact_cost" | "experts";

export const IncidentStudio: React.FC = () => {
  const { currentWorkspace } = useAuth();
  const wsId = currentWorkspace?.id;
  const [tab, setTab] = useState<StudioTab>("replay");
  const [selectedCitation, setSelectedCitation] = useState<CitationSnippet | null>(null);
  const [loading, setLoading] = useState(false);

  // Replay
  const [replayQuery, setReplayQuery] = useState("");
  const [replay, setReplay] = useState<any>(null);
  const [scrubIdx, setScrubIdx] = useState(0);
  const [playing, setPlaying] = useState(false);

  // War Room
  const [warQuery, setWarQuery] = useState("database connection pool timeout latency");
  const [warRoom, setWarRoom] = useState<any>(null);

  // Change Risk
  const [changeTitle, setChangeTitle] = useState("Adjust payments-api max_connections & retry backoff");
  const [diffText, setDiffText] = useState("+ max_connections = 400\n+ retry_backoff_ms = 250");
  const [changeRisk, setChangeRisk] = useState<any>(null);

  // Pre-Mortem
  const [launchDesc, setLaunchDesc] = useState("Roll out multi-region payments-api database pool v3");
  const [preMortem, setPreMortem] = useState<any>(null);

  // Decisions
  const [decisionQuery, setDecisionQuery] = useState("");
  const [decisions, setDecisions] = useState<any[]>([]);

  // Impact & Cost
  const [impactQuery, setImpactQuery] = useState("database connection pool latency");
  const [audience, setAudience] = useState("customer");
  const [impactResp, setImpactResp] = useState<any>(null);
  const [costService, setCostService] = useState("payments-api");
  const [costMinutes, setCostMinutes] = useState(45);
  const [costResp, setCostResp] = useState<any>(null);

  // Experts
  const [expertQuery, setExpertQuery] = useState("database pool retry storm");
  const [experts, setExperts] = useState<any[]>([]);

  useEffect(() => {
    if (!playing || !replay?.frames?.length) return;
    const timer = setInterval(() => {
      setScrubIdx((prev) => (prev + 1 >= replay.frames.length ? 0 : prev + 1));
    }, 1200);
    return () => clearInterval(timer);
  }, [playing, replay]);

  const loadReplay = async () => {
    if (!wsId) return;
    setLoading(true);
    try {
      const res = await phase4Service.getIncidentReplay(wsId, replayQuery || undefined);
      setReplay(res);
      setScrubIdx(0);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!wsId) return;
    if (tab === "replay" && !replay) void loadReplay();
    if (tab === "war_room" && !warRoom) {
      phase4Service.runWarRoom(wsId, warQuery).then(setWarRoom);
    }
    if (tab === "change_risk" && !changeRisk) {
      phase4Service.runChangeRisk(wsId, changeTitle, diffText, ["payments/pool.yaml"]).then(setChangeRisk);
    }
    if (tab === "pre_mortem" && !preMortem) {
      phase4Service.runPreMortem(wsId, launchDesc).then(setPreMortem);
    }
    if (tab === "decisions" && decisions.length === 0) {
      phase4Service.getDecisionLedger(wsId, decisionQuery || undefined).then((r) => setDecisions(r.decisions || []));
    }
    if (tab === "impact_cost" && !impactResp) {
      phase4Service.translateImpact(wsId, impactQuery, audience).then(setImpactResp);
      phase4Service.estimateCost(wsId, costService, costMinutes).then(setCostResp);
    }
    if (tab === "experts" && experts.length === 0) {
      phase4Service.findExperts(wsId, expertQuery).then((r) => setExperts(r.experts || []));
    }
  }, [wsId, tab]);

  const TABS: { id: StudioTab; label: string; icon: React.ElementType }[] = [
    { id: "replay", label: "Incident Replay", icon: Play },
    { id: "war_room", label: "War Room", icon: Siren },
    { id: "change_risk", label: "Change Risk Radar", icon: GitPullRequest },
    { id: "pre_mortem", label: "Pre-Mortem", icon: FileWarning },
    { id: "decisions", label: "Decision Ledger", icon: BookOpen },
    { id: "impact_cost", label: "Impact & Cost", icon: DollarSign },
    { id: "experts", label: "Expert Finder", icon: Users },
  ];

  const activeFrame = replay?.frames?.[scrubIdx];

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Incident Workflows &amp; Signature Studio</h1>
        <p className="text-xs text-slate-500 mt-0.5">
          ACL-filtered replay, war room triage, pre-deploy risk radar, pre-mortems, ADR ledger, and evidence-bounded impact/cost tools.
        </p>
      </div>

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

      {/* 1. Incident Replay */}
      {tab === "replay" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row gap-2">
            <Input placeholder="Filter incident title or service (optional)..." value={replayQuery} onChange={(e) => setReplayQuery(e.target.value)} />
            <Button onClick={loadReplay} isLoading={loading}>Load Replay</Button>
          </div>
          {replay?.frames?.length > 0 ? (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3 bg-slate-50 p-3 rounded-lg border border-slate-200">
                <div className="text-xs">
                  <span className="font-semibold text-slate-900">{replay.document_title}</span>
                  <span className="ml-2 font-mono text-slate-500">({replay.frames.length} steps · {replay.total_duration_minutes}m span)</span>
                </div>
                <Button size="sm" variant="secondary" onClick={() => setPlaying((p) => !p)}>
                  {playing ? <><Pause className="w-3.5 h-3.5 mr-1" /> Pause</> : <><Play className="w-3.5 h-3.5 mr-1" /> Play Scrub</>}
                </Button>
              </div>
              <input
                type="range"
                min={0}
                max={Math.max(0, replay.frames.length - 1)}
                value={scrubIdx}
                onChange={(e) => { setPlaying(false); setScrubIdx(Number(e.target.value)); }}
                className="w-full"
              />
              {activeFrame && (
                <button
                  type="button"
                  onClick={() => setSelectedCitation(activeFrame.citation)}
                  className="w-full text-left p-4 rounded-xl border-2 border-blue-200 bg-blue-50/40 space-y-1"
                >
                  <div className="flex items-center justify-between text-xs font-mono">
                    <span className="font-bold text-blue-800">Step {activeFrame.step} · +{activeFrame.offset_minutes}m ({activeFrame.timestamp})</span>
                    <span className="uppercase px-2 py-0.5 rounded bg-white border border-blue-200 text-blue-700">{activeFrame.kind}</span>
                  </div>
                  <p className="text-sm font-medium text-slate-900">{activeFrame.summary}</p>
                  <p className="text-[11px] text-slate-500">Click to inspect source chunk citation</p>
                </button>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-500">No chronological HH:MM timeline events found in accessible documents.</p>
          )}
        </div>
      )}

      {/* 2. War Room */}
      {tab === "war_room" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-col sm:flex-row gap-2">
            <Input value={warQuery} onChange={(e) => setWarQuery(e.target.value)} placeholder="Live incident symptom..." />
            <Button onClick={async () => wsId && setWarRoom(await phase4Service.runWarRoom(wsId, warQuery))}>Assemble War Room</Button>
          </div>
          {warRoom && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
              <div className="space-y-2">
                <h3 className="font-semibold text-slate-900">Ranked Likely Causes (Evidence Strength)</h3>
                {warRoom.likely_causes.map((c: any) => (
                  <button
                    key={c.rank}
                    type="button"
                    onClick={() => c.citation && setSelectedCitation(c.citation)}
                    className="w-full text-left p-2.5 rounded border border-slate-200 hover:bg-slate-50 space-y-1"
                  >
                    <div className="flex justify-between font-mono text-[11px]">
                      <span>Cause #{c.rank}</span>
                      <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800">{c.evidence_strength}</span>
                    </div>
                    <div className="text-slate-800">{c.cause_summary}</div>
                  </button>
                ))}
              </div>
              <div className="space-y-3">
                <div>
                  <h3 className="font-semibold text-slate-900 mb-1">Stakeholder Update Draft (Cited Facts Only)</h3>
                  <pre className="whitespace-pre-wrap p-3 rounded-lg bg-slate-50 border border-slate-200 font-sans text-xs text-slate-700">
                    {warRoom.stakeholder_update_draft}
                  </pre>
                </div>
                <div>
                  <h3 className="font-semibold text-slate-900 mb-1">Suggested Experts &amp; Runbooks</h3>
                  <div className="flex flex-wrap gap-1.5">
                    {(warRoom.experts || []).map((ex: any) => (
                      <span key={ex.person} className="px-2 py-1 rounded bg-blue-50 border border-blue-200 font-mono text-[11px] text-blue-800">
                        {ex.person} ({ex.incident_count})
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 3. Change Risk Radar */}
      {tab === "change_risk" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4 text-xs">
          <Input value={changeTitle} onChange={(e) => setChangeTitle(e.target.value)} placeholder="PR or change title..." />
          <textarea value={diffText} onChange={(e) => setDiffText(e.target.value)} rows={3} className="w-full p-2.5 border border-slate-200 rounded font-mono text-xs" />
          <Button onClick={async () => wsId && setChangeRisk(await phase4Service.runChangeRisk(wsId, changeTitle, diffText, []))}>
            Score Change Risk
          </Button>
          {changeRisk && (
            <div className="p-3.5 rounded-lg border border-slate-200 bg-slate-50 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900">{changeRisk.risk_brief}</span>
                <span className={`px-2.5 py-0.5 rounded font-mono font-bold uppercase ${changeRisk.risk_score >= 55 ? "bg-rose-100 text-rose-800" : "bg-emerald-100 text-emerald-800"}`}>
                  {changeRisk.risk_tier} ({changeRisk.risk_score}/100)
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(changeRisk.similar_past_incidents || []).map((c: CitationSnippet) => (
                  <button key={c.chunk_id} type="button" onClick={() => setSelectedCitation(c)} className="px-2 py-1 rounded bg-white border border-slate-200 hover:border-blue-400">
                    {c.document_title}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 4. Pre-Mortem */}
      {tab === "pre_mortem" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4 text-xs">
          <div className="flex gap-2">
            <Input value={launchDesc} onChange={(e) => setLaunchDesc(e.target.value)} placeholder="Describe upcoming launch or migration..." />
            <Button onClick={async () => wsId && setPreMortem(await phase4Service.runPreMortem(wsId, launchDesc))}>Generate Pre-Mortem</Button>
          </div>
          {preMortem && (
            <div className="space-y-2">
              {preMortem.scenarios.map((s: any) => (
                <button key={s.id} type="button" onClick={() => s.citation && setSelectedCitation(s.citation)} className="w-full text-left p-3 rounded border border-slate-200 hover:bg-slate-50">
                  <div className="font-semibold text-slate-900">{s.scenario}</div>
                </button>
              ))}
              {preMortem.mitigation_checklist.map((m: string, idx: number) => (
                <div key={idx} className="text-slate-600 font-mono text-[11px]">- [ ] {m}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 5. Decision Ledger */}
      {tab === "decisions" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4 text-xs">
          <div className="flex gap-2">
            <Input value={decisionQuery} onChange={(e) => setDecisionQuery(e.target.value)} placeholder="Filter ADRs by keyword..." />
            <Button onClick={async () => wsId && setDecisions((await phase4Service.getDecisionLedger(wsId, decisionQuery || undefined)).decisions || [])}>Search Ledger</Button>
          </div>
          {decisions.length === 0 ? (
            <p className="text-slate-500">No accessible ADR documents found.</p>
          ) : (
            decisions.map((d) => (
              <button key={d.document_id} type="button" onClick={() => d.citation && setSelectedCitation(d.citation)} className="w-full text-left p-3 rounded border border-slate-200 hover:bg-slate-50 space-y-1">
                <div className="font-semibold text-slate-900">{d.title}</div>
                <div className="text-slate-600">Context: {d.context}</div>
                <div className="text-[11px] font-mono text-slate-500">Alternatives: {d.alternatives_rejected} · Outcome: {d.outcome}</div>
              </button>
            ))
          )}
        </div>
      )}

      {/* 6. Impact & Downtime Cost */}
      {tab === "impact_cost" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
              <MessageSquareWarning className="w-4 h-4 text-blue-600" /> Customer Impact Translator
            </h3>
            <div className="flex gap-2">
              <Input value={impactQuery} onChange={(e) => setImpactQuery(e.target.value)} />
              <select value={audience} onChange={(e) => setAudience(e.target.value)} className="px-2 border border-slate-200 rounded">
                <option value="customer">customer</option>
                <option value="support">support</option>
                <option value="sales">sales</option>
              </select>
              <Button size="sm" onClick={async () => wsId && setImpactResp(await phase4Service.translateImpact(wsId, impactQuery, audience))}>Translate</Button>
            </div>
            {impactResp && (
              <pre className="whitespace-pre-wrap p-3 rounded bg-slate-50 border border-slate-200 font-sans">{impactResp.draft_message}</pre>
            )}
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
              <DollarSign className="w-4 h-4 text-emerald-600" /> Downtime Cost Estimator
            </h3>
            <div className="flex gap-2">
              <Input value={costService} onChange={(e) => setCostService(e.target.value)} placeholder="Service" />
              <Input type="number" value={costMinutes} onChange={(e) => setCostMinutes(Number(e.target.value) || 30)} className="w-28" />
              <Button size="sm" onClick={async () => wsId && setCostResp(await phase4Service.estimateCost(wsId, costService, costMinutes))}>Estimate</Button>
            </div>
            {costResp && (
              <div className="p-3 rounded bg-slate-50 border border-slate-200 space-y-1">
                <div className="font-mono font-bold text-slate-900">
                  {costResp.status === "estimated_range"
                    ? `$${costResp.estimated_min_usd} - $${costResp.estimated_max_usd} USD`
                    : "No Evidence (zero rate citations found)"}
                </div>
                {(costResp.assumptions || []).map((a: string, i: number) => (
                  <div key={i} className="text-[11px] text-slate-600">• {a}</div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* 7. Expert Finder */}
      {tab === "experts" && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4 text-xs">
          <div className="flex gap-2">
            <Input value={expertQuery} onChange={(e) => setExpertQuery(e.target.value)} placeholder="Incident area or service..." />
            <Button onClick={async () => wsId && setExperts((await phase4Service.findExperts(wsId, expertQuery)).experts || [])}>Find Experts</Button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {experts.map((ex) => (
              <div key={ex.person} className="p-3 rounded border border-slate-200 bg-slate-50 space-y-1">
                <div className="font-semibold text-slate-900">{ex.person} ({ex.incident_count} cited incidents)</div>
                <div className="text-[11px] font-mono text-slate-500">Services: {(ex.services || []).join(", ") || "shared"}</div>
                <div className="flex flex-wrap gap-1">
                  {(ex.citations || []).map((c: CitationSnippet) => (
                    <button key={c.chunk_id} type="button" onClick={() => setSelectedCitation(c)} className="px-2 py-0.5 rounded bg-white border border-slate-200 text-[11px] hover:border-blue-400">
                      {c.document_title}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {selectedCitation && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40">
          <div className="w-full max-w-md bg-white h-full shadow-2xl p-5 overflow-y-auto flex flex-col gap-3">
            <div className="flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-sm font-bold text-slate-900">{selectedCitation.document_title}</h3>
                <p className="text-[11px] font-mono text-slate-500">Chunk: {selectedCitation.chunk_id}</p>
              </div>
              <button type="button" onClick={() => setSelectedCitation(null)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <pre className="whitespace-pre-wrap text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-3 font-sans">
              {selectedCitation.excerpt}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
};

export default IncidentStudio;
