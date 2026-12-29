import React, { useState } from "react";
import { ThumbsUp, ThumbsDown, Check } from "lucide-react";
import { intelligenceService, CitationSnippet } from "@/services/intelligenceService";

interface Props {
  workspaceId: string;
  question: string;
  answerPreview: string;
  citations?: CitationSnippet[];
  sourceSurface?: "chat" | "agent";
}

export const AnswerFeedbackBar: React.FC<Props> = ({
  workspaceId,
  question,
  answerPreview,
  citations = [],
  sourceSurface = "chat",
}) => {
  const [rating, setRating] = useState<"helpful" | "not_helpful" | null>(null);
  const [reason, setReason] = useState("");
  const [showReason, setShowReason] = useState(false);
  const [saved, setSaved] = useState(false);

  const submit = async (selected: "helpful" | "not_helpful", note?: string) => {
    setRating(selected);
    try {
      await intelligenceService.submitFeedback(workspaceId, {
        question,
        answer_preview: answerPreview.slice(0, 800),
        rating: selected,
        reason: note || undefined,
        citations,
        source_surface: sourceSurface,
      });
      setSaved(true);
      setShowReason(false);
    } catch {
      // Non-blocking feedback submit
    }
  };

  if (saved) {
    return (
      <div className="inline-flex items-center gap-1.5 text-[11px] text-emerald-700 mt-2">
        <Check className="w-3.5 h-3.5" />
        <span>Feedback saved to evaluation queue ({rating === "helpful" ? "helpful" : "not helpful"})</span>
      </div>
    );
  }

  return (
    <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
      <span>Was this helpful?</span>
      <button
        type="button"
        onClick={() => void submit("helpful")}
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-200 hover:bg-emerald-50 hover:text-emerald-700 hover:border-emerald-200"
      >
        <ThumbsUp className="w-3 h-3" /> Helpful
      </button>
      <button
        type="button"
        onClick={() => {
          setRating("not_helpful");
          setShowReason(true);
        }}
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-200 hover:bg-rose-50 hover:text-rose-700 hover:border-rose-200"
      >
        <ThumbsDown className="w-3 h-3" /> Not helpful
      </button>
      {showReason && (
        <div className="w-full flex gap-1.5 mt-1">
          <input
            type="text"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason (e.g. missing citation, stale doc, wrong metric)..."
            className="flex-1 rounded border border-slate-300 px-2 py-1 text-[11px]"
          />
          <button
            type="button"
            onClick={() => void submit("not_helpful", reason)}
            className="px-2.5 py-1 rounded bg-slate-900 text-white text-[11px]"
          >
            Submit
          </button>
        </div>
      )}
    </div>
  );
};
