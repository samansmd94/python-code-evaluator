import { useEffect, useState } from "react";
import { ArrowLeft, CalendarClock, FlaskConical } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { ApiError, getEvaluation, getExercise, getTestSuite } from "../api/client";
import { EvaluationResultPanel } from "../components/EvaluationResultPanel";
import { PageHeader } from "../components/PageHeader";
import { StatePanel } from "../components/StatePanel";
import type { EvaluationReport } from "../types/api";
import { formatLocalTimestamp } from "../utils/dateTime";

interface EvaluationDetailData {
  report: EvaluationReport;
  exerciseTitle: string;
  suiteName: string;
  metadataWarning: string | null;
}

export function EvaluationHistoryDetailPage() {
  const { evaluationId = "" } = useParams();
  const [data, setData] = useState<EvaluationDetailData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const id = Number(evaluationId);
    setData(null);
    setError(null);
    setLoading(true);

    if (!/^\d+$/.test(evaluationId) || !Number.isSafeInteger(id) || id < 1) {
      setError("This evaluation ID is invalid.");
      setLoading(false);
      return () => { active = false; };
    }

    async function load() {
      try {
        const report = await getEvaluation(id);
        const [exerciseResult, suiteResult] = await Promise.allSettled([
          getExercise(report.exercise_slug),
          getTestSuite(report.test_suite_slug),
        ]);
        if (active) {
          setData({
            report,
            exerciseTitle: exerciseResult.status === "fulfilled" ? exerciseResult.value.title : report.exercise_slug,
            suiteName: suiteResult.status === "fulfilled" ? suiteResult.value.name : report.test_suite_slug,
            metadataWarning: exerciseResult.status === "rejected" || suiteResult.status === "rejected"
              ? "The saved evaluation is available, but some exercise or suite details could not be loaded."
              : null,
          });
        }
      } catch (cause: unknown) {
        if (!active) return;
        setError(
          cause instanceof ApiError && cause.status === 404
            ? "This evaluation could not be found. It may have been removed."
            : cause instanceof ApiError
              ? cause.message
              : "The evaluation report could not be loaded.",
        );
      } finally {
        if (active) setLoading(false);
      }
    }

    void load();
    return () => { active = false; };
  }, [evaluationId]);

  if (error) {
    return (
      <>
        <Link to="/history" className="back-link">
          <ArrowLeft size={16} /> Back to evaluation history
        </Link>
        <StatePanel kind="error" title="Report unavailable" message={error} />
      </>
    );
  }

  if (loading || !data) {
    return (
      <StatePanel
        kind="loading"
        title="Loading evaluation report"
        message="Retrieving the saved evaluation and exercise details."
      />
    );
  }

  return (
    <>
      <Link to="/history" className="back-link">
        <ArrowLeft size={16} /> Back to evaluation history
      </Link>
      <PageHeader
        eyebrow={`Evaluation report · #${data.report.id}`}
        title={data.exerciseTitle}
        description={data.suiteName}
      />
      {data.metadataWarning ? <p className="inline-warning" role="status">{data.metadataWarning}</p> : null}
      <div className="history-detail-meta surface-card">
        <span><FlaskConical size={15} /> {data.suiteName}</span>
        <span>
          <CalendarClock size={15} />
          <time dateTime={data.report.created_at}>{formatLocalTimestamp(data.report.created_at)}</time>
        </span>
      </div>
      <EvaluationResultPanel report={data.report} />
    </>
  );
}
