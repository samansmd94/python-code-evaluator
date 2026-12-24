import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { ApiError, getCustomEvaluation } from "../api/client";
import { CustomEvaluationReportPanel } from "../components/CustomEvaluationReportPanel";
import { StatePanel } from "../components/StatePanel";
import type { CustomEvaluationReport } from "../types/api";

export function CustomHistoryDetailPage() {
  const { evaluationId = "" } = useParams();
  const [report, setReport] = useState<CustomEvaluationReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setReport(null); setError(null); setLoading(true);
    const id = Number(evaluationId);
    if (!/^\d+$/.test(evaluationId) || !Number.isSafeInteger(id) || id < 1) {
      setError("This evaluation ID is invalid."); setLoading(false);
      return () => { active = false; };
    }
    getCustomEvaluation(id).then((value) => { if (active) setReport(value); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof ApiError ? cause.message : "The custom report could not be loaded."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [evaluationId]);

  return <>
    <Link className="back-link" to="/history"><ArrowLeft size={16} /> Back to evaluation history</Link>
    {error ? <StatePanel kind="error" title="Report unavailable" message={error} />
      : loading || !report ? <StatePanel kind="loading" title="Loading evaluation report" message="Retrieving the saved custom evaluation." />
      : <CustomEvaluationReportPanel report={report} />}
  </>;
}
