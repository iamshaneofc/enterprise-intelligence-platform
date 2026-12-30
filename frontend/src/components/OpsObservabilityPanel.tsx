import React, { useEffect, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, Coins, Gauge, Save, Zap } from "lucide-react";
import { opsService, OpsObservabilityResponse } from "@/services/opsService";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

interface OpsObservabilityPanelProps {
  workspaceId: string;
}

export const OpsObservabilityPanel: React.FC<OpsObservabilityPanelProps> = ({ workspaceId }) => {
  const [data, setData] = useState<OpsObservabilityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [monthlyTokenLimit, setMonthlyTokenLimit] = useState("500000");
  const [monthlyCostLimit, setMonthlyCostLimit] = useState("50");
  const [alertThresholdPct, setAlertThresholdPct] = useState("80");
  const [p95ThresholdMs, setP95ThresholdMs] = useState("800");

  const load = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await opsService.getObservability(workspaceId);
      setData(res);
      setMonthlyTokenLimit(String(res.budget.monthly_token_limit));
      setMonthlyCostLimit(String(res.budget.monthly_cost_limit_usd));
      setAlertThresholdPct(String(res.budget.alert_threshold_pct));
      setP95ThresholdMs(String(res.budget.p95_latency_threshold_ms));
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load ops observability metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (workspaceId) {
      load();
    }
  }, [workspaceId]);

  const handleSaveBudget = async () => {
    setSaving(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await opsService.updateBudget(workspaceId, {
        monthly_token_limit: Number(monthlyTokenLimit) || 500000,
        monthly_cost_limit_usd: Number(monthlyCostLimit) || 50,
        alert_threshold_pct: Number(alertThresholdPct) || 80,
        p95_latency_threshold_ms: Number(p95ThresholdMs) || 800,
      });
      setData(updated);
      setStatusMsg("Tenant cost budget & SLO thresholds saved.");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update tenant budget (requires admin role).");
    } finally {
      setSaving(false);
    }
  };

  const handleSimulateBreach = async () => {
    if (!data) return;
    setSaving(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await opsService.updateBudget(workspaceId, {
        simulated_cost_usd: Math.round(data.budget.monthly_cost_limit_usd * 1.15 * 100) / 100,
        simulated_tokens_used: Math.round(data.budget.monthly_token_limit * 0.9),
        simulated_p95_latency_ms: data.budget.p95_latency_threshold_ms + 450,
      });
      setData(updated);
      setStatusMsg("Simulated budget + p95 SLO threshold breach applied.");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to run alert simulation.");
    } finally {
      setSaving(false);
    }
  };

  const handleResetSimulation = async () => {
    setSaving(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await opsService.updateBudget(workspaceId, {
        simulated_cost_usd: 0,
        simulated_tokens_used: 0,
        simulated_p95_latency_ms: 0,
      });
      setData(updated);
      setStatusMsg("Simulated usage counters reset to 0.");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to reset simulation counters.");
    } finally {
      setSaving(false);
    }
  };

  if (loading && !data) {
    return (
      <Card>
        <CardContent className="py-8 text-xs text-slate-500">
          Loading per-tenant cost &amp; SLO observability metrics...
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div className="p-3 rounded-lg border border-rose-200 bg-rose-50 text-xs text-rose-700 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div className="p-3 rounded-lg border border-emerald-200 bg-emerald-50 text-xs text-emerald-700 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* KPI Strip */}
      {data && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Monthly Cost Burn</span>
                <Coins className="w-4 h-4 text-amber-500" />
              </div>
              <div className="text-xl font-bold text-slate-900 mt-1">
                ${data.usage.estimated_cost_usd.toFixed(4)}
                <span className="text-xs font-normal text-slate-400">
                  {" "}
                  / ${data.budget.monthly_cost_limit_usd.toFixed(2)}
                </span>
              </div>
              <div className="mt-2 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                <div
                  className={`h-full ${
                    data.budget.cost_utilization_pct >= 100
                      ? "bg-rose-500"
                      : data.budget.cost_utilization_pct >= data.budget.alert_threshold_pct
                      ? "bg-amber-500"
                      : "bg-emerald-500"
                  }`}
                  style={{ width: `${Math.min(100, data.budget.cost_utilization_pct)}%` }}
                />
              </div>
              <p className="text-[11px] text-slate-500 mt-1">
                {data.budget.cost_utilization_pct}% of monthly cap
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Token Consumption</span>
                <Zap className="w-4 h-4 text-indigo-500" />
              </div>
              <div className="text-xl font-bold text-slate-900 mt-1">
                {data.usage.total_tokens.toLocaleString()}
              </div>
              <div className="mt-2 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                <div
                  className="h-full bg-indigo-500"
                  style={{ width: `${Math.min(100, data.budget.token_utilization_pct)}%` }}
                />
              </div>
              <p className="text-[11px] text-slate-500 mt-1">
                {data.budget.token_utilization_pct}% of{" "}
                {data.budget.monthly_token_limit.toLocaleString()} tokens
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Latency (p50 / p95)</span>
                <Gauge className="w-4 h-4 text-sky-500" />
              </div>
              <div className="text-xl font-bold text-slate-900 mt-1">
                {data.usage.p50_latency_ms}ms / {data.usage.p95_latency_ms}ms
              </div>
              <p className="text-[11px] text-slate-500 mt-3">
                SLO threshold: p95 &le; {data.budget.p95_latency_threshold_ms}ms ({data.usage.total_requests} logged calls)
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>Reliability &amp; Quality</span>
                <Activity className="w-4 h-4 text-emerald-600" />
              </div>
              <div className="text-xl font-bold text-slate-900 mt-1">
                {(data.usage.error_rate * 100).toFixed(1)}% err
              </div>
              <p className="text-[11px] text-slate-500 mt-3">
                Negative feedback: {(data.usage.not_helpful_feedback_rate * 100).toFixed(1)}%
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Active Alerts */}
      {data && (
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                Active Cost, Latency &amp; Quality Alerts ({data.alerts.length})
              </h3>
              <Badge variant={data.alerts.length > 0 ? "danger" : "success"} size="sm">
                {data.alerts.length > 0 ? "Alerts Firing" : "Within SLO"}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {data.alerts.length === 0 ? (
              <p className="text-xs text-slate-500">
                All workspace budget, p95 latency, error rate, and answer-quality metrics are within configured SLO thresholds.
              </p>
            ) : (
              data.alerts.map((al, idx) => (
                <div
                  key={`${al.rule}-${idx}`}
                  className="p-2.5 rounded-lg border border-rose-200 bg-rose-50/70 flex items-start justify-between gap-3 text-xs"
                >
                  <div>
                    <span className="font-mono font-semibold text-rose-800">{al.rule}</span>
                    <p className="text-rose-700 mt-0.5">{al.message}</p>
                  </div>
                  <Badge variant="danger" size="sm">
                    {al.severity}
                  </Badge>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      )}

      {/* Budget & Alert Threshold Config + Simulator */}
      <Card>
        <CardHeader className="pb-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Per-Tenant Budget &amp; SLO Thresholds (Admin Only)
          </h3>
          <p className="text-xs text-slate-500">
            Configure token/USD spend alerts and test breach notifications offline without making paid API calls.
          </p>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-[11px] font-medium text-slate-600 mb-1">
                Monthly Token Limit
              </label>
              <Input
                type="number"
                value={monthlyTokenLimit}
                onChange={(e) => setMonthlyTokenLimit(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-slate-600 mb-1">
                Monthly Cost Cap (USD)
              </label>
              <Input
                type="number"
                step="0.5"
                value={monthlyCostLimit}
                onChange={(e) => setMonthlyCostLimit(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-slate-600 mb-1">
                Alert Warning Threshold (%)
              </label>
              <Input
                type="number"
                value={alertThresholdPct}
                onChange={(e) => setAlertThresholdPct(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-slate-600 mb-1">
                p95 Latency SLO (ms)
              </label>
              <Input
                type="number"
                value={p95ThresholdMs}
                onChange={(e) => setP95ThresholdMs(e.target.value)}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button size="sm" disabled={saving} onClick={handleSaveBudget}>
              <Save className="w-3.5 h-3.5 mr-1.5" />
              Save Thresholds
            </Button>
            <Button size="sm" variant="secondary" disabled={saving} onClick={handleSimulateBreach}>
              Simulate Threshold Breach
            </Button>
            <Button size="sm" variant="secondary" disabled={saving} onClick={handleResetSimulation}>
              Reset Simulation
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};
