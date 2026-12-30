import React, { useEffect, useState } from "react";
import { CheckCircle2, Clock, ShieldCheck, Layers, Sparkles } from "lucide-react";
import { opsService, PricingCatalogResponse } from "@/services/opsService";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";

const FALLBACK_CATALOG: PricingCatalogResponse = {
  positioning: "Engineering Incident Intelligence for teams of 50-500 engineers",
  pilot_offer: {
    name: "6-10 Week Engineering Pilot",
    duration: "6-10 weeks",
    sources_included: "1-2 live sources (GitHub + Slack or Jira/Confluence)",
    deliverables: [
      "Pre-retrieval ACL parity audit against source permissions",
      "Customer-corpus golden evaluation baseline (Recall@5, MRR, Abstention)",
      "Executive Brief + War Room + Action Tracker onboarding",
    ],
  },
  tiers: [
    {
      id: "local_demo",
      name: "Local Sandbox / OSS",
      price_label: "$0",
      seats: "Single local node",
      sources: "File upload + Mock connectors",
      highlights: [
        "Offline FakeLLM + FakeEmbeddings + local lexical reranker",
        "Visual Intelligence + Signature Incident Studio",
        "150-q CI regression eval harness & DLP masking",
      ],
      status_note: "Verified locally in current build",
    },
    {
      id: "team_pilot",
      name: "Team Growth",
      price_label: "Target Pilot / Contact",
      seats: "Up to 100 engineers",
      sources: "Up to 3 connectors (GitHub, Slack, Jira/Confluence)",
      highlights: [
        "Live LLM + pgvector embeddings (configurable keys)",
        "Pre-retrieval per-document ACLs + Audit Log + Verified Answers",
        "Per-tenant cost budgets, Slack surface & Public API keys",
      ],
      status_note: "Connectors & Slack run in mock/flagged mode until OAuth keys added",
    },
    {
      id: "enterprise_vpc",
      name: "Enterprise VPC",
      price_label: "Custom Annual",
      seats: "100-500+ engineers",
      sources: "All 5 connectors + OIDC SSO + MCP",
      highlights: [
        "Dedicated VPC / BYOC Terraform stack + data residency controls",
        "OIDC SSO group-to-ACL mapping + SCIM roadmap",
        "Retention/DLP policies, tenant export/wipe & SOC 2 control pack",
      ],
      status_note: "Terraform IaC plan-ready; OIDC/SCIM require IdP config",
    },
  ],
  feature_matrix: [
    { feature: "Grounded RAG + Abstention Gate + Citations", status: "implemented" },
    { feature: "Visual Intelligence (12 views) & 8 Signature Workflows", status: "implemented" },
    { feature: "Pre-Retrieval Per-Doc ACLs + Audit Log", status: "implemented" },
    { feature: "Async Ingestion Queue, DLQ, DLP Masking & Retention", status: "implemented" },
    { feature: "Connectors (GitHub, Slack, Jira, Confluence, Drive)", status: "flagged_mock_verified" },
    { feature: "OIDC SSO & Malware Scan Hook", status: "flagged_off_default" },
    { feature: "SCIM 2.0 Automated Sync", status: "design_spec_only" },
    { feature: "Live Cloud Managed Hosting (Terraform / TLS)", status: "iac_ready_unfunded" },
  ],
};

function statusBadge(status: string): { label: string; variant: "success" | "primary" | "neutral" | "danger" } {
  switch (status) {
    case "implemented":
      return { label: "Implemented & Tested", variant: "success" };
    case "flagged_mock_verified":
      return { label: "Flagged / Mock Verified", variant: "primary" };
    case "flagged_off_default":
      return { label: "Flagged (OFF default)", variant: "neutral" };
    case "design_spec_only":
      return { label: "Design Spec Only", variant: "neutral" };
    case "iac_ready_unfunded":
      return { label: "IaC Ready (Deferred)", variant: "neutral" };
    default:
      return { label: status, variant: "neutral" };
  }
}

export const PricingPage: React.FC = () => {
  const [catalog, setCatalog] = useState<PricingCatalogResponse>(FALLBACK_CATALOG);
  const [liveLoaded, setLiveLoaded] = useState(false);

  useEffect(() => {
    opsService
      .getPricingCatalog()
      .then((res) => {
        setCatalog(res);
        setLiveLoaded(true);
      })
      .catch(() => {
        setLiveLoaded(false);
      });
  }, []);

  return (
    <div className="space-y-6 pb-10">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Packaging, Pilot &amp; Readiness Matrix</h1>
            <Badge variant={liveLoaded ? "success" : "neutral"} size="sm">
              {liveLoaded ? "Live Catalog API" : "Local Static Catalog"}
            </Badge>
          </div>
          <p className="text-sm text-slate-600 mt-1">{catalog.positioning}</p>
        </div>
      </div>

      {/* Pilot Highlight */}
      <Card className="border-indigo-200 bg-indigo-50/40">
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-900">{catalog.pilot_offer.name}</h2>
            </div>
            <Badge variant="primary" size="sm">
              <Clock className="w-3 h-3 mr-1" />
              {catalog.pilot_offer.duration}
            </Badge>
          </div>
          <p className="text-xs text-slate-600 mt-1">
            Scope: <span className="font-medium text-slate-800">{catalog.pilot_offer.sources_included}</span>
          </p>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {catalog.pilot_offer.deliverables.map((d) => (
              <div key={d} className="bg-white rounded-lg p-3 border border-indigo-100 text-xs text-slate-700 flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>{d}</span>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Pricing Tiers */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {catalog.tiers.map((tier) => (
          <Card key={tier.id} className="flex flex-col">
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-base font-bold text-slate-900">{tier.name}</h3>
                <span className="text-xs font-mono font-semibold text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded">
                  {tier.price_label}
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                {tier.seats} &middot; {tier.sources}
              </p>
            </CardHeader>
            <CardContent className="flex-1 flex flex-col justify-between space-y-4">
              <ul className="space-y-2 text-xs text-slate-700">
                {tier.highlights.map((h) => (
                  <li key={h} className="flex items-start gap-2">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                    <span>{h}</span>
                  </li>
                ))}
              </ul>
              <div className="pt-3 border-t border-slate-100 text-[11px] text-slate-500 italic">
                {tier.status_note}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Honest Feature Matrix vs Current Build */}
      <Card>
        <CardHeader className="pb-2">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-slate-700" />
            <h2 className="text-sm font-semibold text-slate-900">
              Honest Capability Matrix vs Current Local Build
            </h2>
          </div>
          <p className="text-xs text-slate-500">
            Explicit separation between implemented offline/local capabilities, flagged mock integrations, and deferred infrastructure.
          </p>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-slate-50 text-slate-500 border-y border-slate-200">
              <tr>
                <th className="px-4 py-2.5">Capability Area</th>
                <th className="px-4 py-2.5">Current Build Verification Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {catalog.feature_matrix.map((row) => {
                const b = statusBadge(row.status);
                return (
                  <tr key={row.feature}>
                    <td className="px-4 py-2.5 font-medium text-slate-800">{row.feature}</td>
                    <td className="px-4 py-2.5">
                      <Badge variant={b.variant} size="sm">
                        {b.label}
                      </Badge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {/* Security & Compliance Summary */}
      <Card>
        <CardContent className="pt-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-slate-600">
          <div className="flex items-start gap-2.5">
            <ShieldCheck className="w-5 h-5 text-emerald-600 shrink-0" />
            <div>
              <p className="font-semibold text-slate-800">Security, DPA &amp; SOC 2 Control Mapping Ready</p>
              <p className="mt-0.5">
                Includes pre-retrieval ACL isolation, encrypted connector token storage, regex DLP masking, tenant JSON export/wipe, and SOC 2 gap table in <code className="font-mono text-slate-800">docs/compliance/</code>.
              </p>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};
