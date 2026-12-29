import React, { useState, useEffect } from "react";
import { useAuth } from "@/context/AuthContext";
import { evaluationService } from "@/services/evaluationService";
import { intelligenceService, FeedbackItem } from "@/services/intelligenceService";
import {
  LiveEvaluationResponse,
  AggregateMetrics,
  QuestionEvaluationResult,
} from "@/types";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import {
  Play,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  Clock,
  Database,
  ShieldAlert,
  Layers,
  Filter,
  Sparkles,
  Info,
  Target,
  FileCheck2,
  Download,
  ThumbsUp,
  ThumbsDown,
} from "lucide-react";

export const Evaluation: React.FC = () => {
  const { currentWorkspace } = useAuth();
  const dataset = evaluationService.getBenchmarkDataset();
  const stats = evaluationService.getBenchmarkStats();

  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [isRunning, setIsRunning] = useState(false);
  const [evaluationResponse, setEvaluationResponse] = useState<LiveEvaluationResponse | null>(null);
  const [executionError, setExecutionError] = useState<string | null>(null);

  // Answer feedback queue state
  const [feedbackItems, setFeedbackItems] = useState<FeedbackItem[]>([]);
  const [feedbackCounts, setFeedbackCounts] = useState({ total: 0, helpful: 0, not_helpful: 0 });
  const [isExportingFeedback, setIsExportingFeedback] = useState(false);

  const loadFeedback = async () => {
    if (!currentWorkspace) return;
    try {
      const fb = await intelligenceService.listFeedback(currentWorkspace.id);
      setFeedbackItems(fb.items || []);
      setFeedbackCounts(fb.counts || { total: 0, helpful: 0, not_helpful: 0 });
    } catch {
      // Non-fatal if offline or empty
    }
  };

  useEffect(() => {
    void loadFeedback();
  }, [currentWorkspace]);

  const handleExportFeedback = async () => {
    if (!currentWorkspace) return;
    setIsExportingFeedback(true);
    try {
      const jsonl = await intelligenceService.exportFeedbackJsonl(currentWorkspace.id);
      const blob = new Blob([jsonl || ""], { type: "application/x-ndjson" });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `feedback_eval_queue_${currentWorkspace.id.slice(0, 8)}.jsonl`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    } catch (err: any) {
      setExecutionError(err?.message || "Failed to export feedback queue");
    } finally {
      setIsExportingFeedback(false);
    }
  };

  const categories = [
    "all",
    ...Array.from(new Set(dataset.map((q) => q.category).filter(Boolean))),
  ];

  const filteredQuestions = dataset.filter((q) => {
    if (selectedCategory === "all") return true;
    return q.category === selectedCategory;
  });

  const handleRunEvaluation = async () => {
    if (!currentWorkspace) return;
    setIsRunning(true);
    setExecutionError(null);
    try {
      const resp = await evaluationService.runEvaluation(currentWorkspace.id, {
        top_k: 5,
        use_fake_llm: true,
        use_fake_embeddings: true,
      });
      setEvaluationResponse(resp);
    } catch (err: any) {
      console.error("Evaluation execution failed:", err);
      setExecutionError(err?.message || "Failed to execute evaluation on backend");
    } finally {
      setIsRunning(false);
    }
  };

  const aggregate: AggregateMetrics | undefined =
    evaluationResponse?.results?.aggregate_metrics;
  const questionResultsMap = new Map<string, QuestionEvaluationResult>(
    evaluationResponse?.results?.per_question_results?.map((r) => [r.question_id, r]) || []
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">
            AI Quality & Evaluation Benchmark
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            150-question golden dataset benchmarks (offline/fake-provider deterministic default; optional live LLM judge via env key) &amp; answer feedback queue.
          </p>
        </div>

        <div className="flex items-center gap-3">
          {aggregate ? (
            <Badge variant="success" size="md" dot>
              Eval Run Complete (offline/fake-provider)
            </Badge>
          ) : isRunning ? (
            <Badge variant="primary" size="md" dot>
              Running Benchmark...
            </Badge>
          ) : (
            <Badge variant="neutral" size="md" dot>
              Offline / Demo Mode
            </Badge>
          )}

          <Button
            size="md"
            leftIcon={
              isRunning ? (
                <RefreshCw className="w-4 h-4 animate-spin" />
              ) : (
                <Play className="w-4 h-4" />
              )
            }
            isLoading={isRunning}
            onClick={handleRunEvaluation}
          >
            {isRunning ? "Evaluating..." : "Run 150-Q Offline Eval"}
          </Button>
        </div>
      </div>

      {/* Execution Error Banner (Honest Failure Display) */}
      {executionError && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 flex items-start gap-3 text-xs text-red-900">
          <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold text-red-950">Evaluation Execution Error</p>
            <p className="text-red-700 leading-relaxed">{executionError}</p>
            <p className="text-[11px] text-red-600">
              The backend returned an error during the benchmark run. Check the server logs or try again.
            </p>
          </div>
        </div>
      )}

      {/* Honest Backend Integration Callout */}
      {!aggregate && !executionError && (
        <div className="p-4 rounded-xl bg-blue-50/80 border border-blue-200 flex items-start gap-3 text-xs text-blue-900">
          <Info className="w-5 h-5 text-blue-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold text-blue-950">
              Evaluation API Connected: POST /api/v1/workspaces/{`{workspace_id}`}/evaluation/run (offline/fake-provider mode)
            </p>
            <p className="text-blue-800 leading-relaxed text-[11px]">
              Click <strong>&quot;Run 150-Q Offline Eval&quot;</strong> above to execute the full 150-question golden dataset through the RAG pipeline using deterministic <code>FakeLLMClient</code> + <code>FakeEmbeddingProvider</code> + local reranker.
              No fabricated percentages are shown until an actual run completes.
            </p>
          </div>
        </div>
      )}

      {/* Success Banner when Eval Run is completed */}
      {aggregate && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-3 text-xs text-emerald-900">
          <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold text-emerald-950">
              Benchmark Run Executed (Offline / Fake-Provider Mode)
            </p>
            <p className="text-emerald-800 leading-relaxed text-[11px]">
              All {evaluationResponse?.results?.per_question_results?.length || 150} golden benchmark questions were processed by the backend. Genuine measurements for retrieval precision, citation resolution, and abstention accuracy are displayed below.
            </p>
          </div>
        </div>
      )}

      {/* Metrics Cards Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Card 1: Retrieval Precision */}
        <Card hover className={aggregate ? "border-blue-200 bg-blue-50/20" : ""}>
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Retrieval Precision@5
              </p>
              <h3 className="text-2xl font-bold text-slate-900 mt-1">
                {aggregate
                  ? `${(aggregate.retrieval.avg_precision_at_k * 100).toFixed(1)}%`
                  : "—"}
              </h3>
              <p className="text-[11px] text-slate-400 mt-1">
                {aggregate
                  ? `Recall: ${(aggregate.retrieval.avg_recall_at_k * 100).toFixed(1)}% | MRR: ${aggregate.retrieval.avg_mrr.toFixed(2)}`
                  : "Awaiting live run"}
              </p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
              <Target className="w-5 h-5" />
            </div>
          </CardContent>
        </Card>

        {/* Card 2: Citation Resolution */}
        <Card hover className={aggregate ? "border-emerald-200 bg-emerald-50/20" : ""}>
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Citation Resolution
              </p>
              <h3 className="text-2xl font-bold text-emerald-600 mt-1">
                {aggregate
                  ? `${(aggregate.citation.avg_resolution_rate * 100).toFixed(1)}%`
                  : "—"}
              </h3>
              <p className="text-[11px] text-emerald-600 mt-1">
                {aggregate
                  ? `Grounding: ${(aggregate.citation.avg_grounding_rate * 100).toFixed(1)}%`
                  : "Requires [c_0] markers"}
              </p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
              <FileCheck2 className="w-5 h-5" />
            </div>
          </CardContent>
        </Card>

        {/* Card 3: Abstention Accuracy */}
        <Card hover className={aggregate ? "border-amber-200 bg-amber-50/20" : ""}>
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Abstention Accuracy
              </p>
              <h3 className="text-2xl font-bold text-amber-600 mt-1">
                {aggregate
                  ? `${(aggregate.abstention.accuracy * 100).toFixed(1)}%`
                  : "—"}
              </h3>
              <p className="text-[11px] text-amber-600 mt-1">
                {aggregate
                  ? `False answer: ${(aggregate.abstention.false_answer_rate * 100).toFixed(1)}%`
                  : `${stats.abstention_questions} negative tests`}
              </p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center shrink-0">
              <ShieldAlert className="w-5 h-5" />
            </div>
          </CardContent>
        </Card>

        {/* Card 4: Average Latency */}
        <Card hover className={aggregate ? "border-purple-200 bg-purple-50/20" : ""}>
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Avg Pipeline Latency
              </p>
              <h3 className="text-2xl font-bold text-slate-900 mt-1">
                {aggregate
                  ? `${aggregate.latency.avg_latency_ms.toFixed(1)} ms`
                  : "—"}
              </h3>
              <p className="text-[11px] text-slate-400 mt-1">
                {aggregate ? `${evaluationResponse?.results?.per_question_results?.length || 150} questions evaluated` : "150-q offline fixture"}
              </p>
            </div>
            <div className="w-10 h-10 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center shrink-0">
              <Clock className="w-5 h-5" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Answer Feedback Evaluation Queue */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <CardTitle>Answer Feedback &amp; Evaluation Queue</CardTitle>
            <CardDescription>
              Helpful / not-helpful ratings &amp; reasons collected from AI Investigation chat and Agent Runs ({feedbackCounts.total} total · {feedbackCounts.helpful} helpful · {feedbackCounts.not_helpful} not helpful)
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => void loadFeedback()}
              leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
            >
              Refresh
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => void handleExportFeedback()}
              isLoading={isExportingFeedback}
              leftIcon={<Download className="w-3.5 h-3.5" />}
            >
              Export JSONL
            </Button>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {feedbackItems.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              No feedback entries recorded yet. Rate answers in AI Investigation or Agent Runs to populate the evaluation queue.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto">
              {feedbackItems.map((fb) => (
                <div key={fb.id} className="px-6 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-center gap-2">
                      {fb.rating === "helpful" ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-100 text-emerald-800">
                          <ThumbsUp className="w-3 h-3" /> Helpful
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-100 text-rose-800">
                          <ThumbsDown className="w-3 h-3" /> Not helpful
                        </span>
                      )}
                      <span className="font-mono text-[10px] text-slate-500 uppercase bg-slate-100 px-1.5 py-0.5 rounded">
                        {fb.source_surface}
                      </span>
                      <span className="font-medium text-slate-900 truncate">{fb.question}</span>
                    </div>
                    {fb.reason && (
                      <p className="text-[11px] text-rose-700">Reason: {fb.reason}</p>
                    )}
                  </div>
                  <span className="text-[10px] font-mono text-slate-400 shrink-0">
                    {new Date(fb.created_at).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Golden Dataset Explorer */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <CardTitle>Golden Benchmark Sample Preview (20 of 150 Items)</CardTitle>
            <CardDescription>
              Representative technical incident queries, architecture specifications, and negative out-of-scope tests
            </CardDescription>
          </div>

          {/* Category Filter */}
          <div className="flex items-center gap-2">
            <Filter className="w-3.5 h-3.5 text-slate-400" />
            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat === "all" ? "All Categories" : cat}
                </option>
              ))}
            </select>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200/80 text-slate-500 uppercase tracking-wider font-semibold text-[10px]">
                <tr>
                  <th className="px-6 py-3.5 w-16">ID</th>
                  <th className="px-6 py-3.5">Benchmark Question</th>
                  <th className="px-4 py-3.5">Category</th>
                  <th className="px-4 py-3.5">Expected Citations</th>
                  <th className="px-4 py-3.5">Grounding Expectation</th>
                  {aggregate && <th className="px-4 py-3.5">Live Result</th>}
                  {aggregate && <th className="px-4 py-3.5">Latency</th>}
                  <th className="px-6 py-3.5 text-right">Dataset Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {filteredQuestions.map((q) => {
                  const liveQ = questionResultsMap.get(q.id);
                  return (
                    <tr key={q.id} className="hover:bg-slate-50/70 transition-colors">
                      <td className="px-6 py-3.5 font-mono text-[11px] font-bold text-slate-500">
                        {q.id.toUpperCase()}
                      </td>
                      <td className="px-6 py-3.5 font-medium text-slate-900">{q.question}</td>
                      <td className="px-4 py-3.5">
                        <span className="text-[11px] text-slate-600 bg-slate-100 px-2 py-0.5 rounded font-mono">
                          {q.category}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 font-mono text-[11px] text-blue-600">
                        {q.expected_citations.length > 0
                          ? q.expected_citations.join(", ")
                          : "—"}
                      </td>
                      <td className="px-4 py-3.5">
                        {q.expected_to_abstain ? (
                          <Badge variant="warning" size="sm">
                            Must Abstain
                          </Badge>
                        ) : (
                          <Badge variant="neutral" size="sm">
                            Evidence Grounded
                          </Badge>
                        )}
                      </td>
                      {aggregate && (
                        <td className="px-4 py-3.5">
                          {liveQ ? (
                            liveQ.is_abstention ? (
                              <Badge variant="warning" size="sm">
                                Abstained
                              </Badge>
                            ) : liveQ.citations.length > 0 ? (
                              <Badge variant="success" size="sm">
                                Grounded ({liveQ.citations.length})
                              </Badge>
                            ) : (
                              <Badge variant="danger" size="sm">
                                No Citations
                              </Badge>
                            )
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                      )}
                      {aggregate && (
                        <td className="px-4 py-3.5 font-mono text-[11px] text-slate-500">
                          {liveQ ? `${liveQ.latency_ms}ms` : "—"}
                        </td>
                      )}
                      <td className="px-6 py-3.5 text-right font-mono text-[11px] text-slate-400">
                        golden_evaluation_dataset.jsonl
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};
