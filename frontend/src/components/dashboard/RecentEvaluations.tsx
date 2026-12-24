import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import type { UnifiedEvaluation } from "../../types/api";
import { formatLocalTimestamp } from "../../utils/dateTime";
import { evaluationReportPath, statusLabels } from "../../utils/evaluation";

export function RecentEvaluations({ evaluations }: { evaluations: UnifiedEvaluation[] }) {
  return <section className="surface-card dashboard-panel recent-evaluations-panel" aria-label="Recent evaluations">
    <div className="dashboard-panel-heading"><div><p className="eyebrow">Latest activity</p><h2>Recent evaluations</h2></div>
      <Link className="text-link" to="/history">View history <ArrowRight size={14} /></Link></div>
    {evaluations.length === 0 ? <p className="dashboard-chart-empty">Saved evaluation reports will appear here when evaluations are recorded in this period.</p>
      : <div className="dashboard-recent-list">{evaluations.map((evaluation) => <article className="dashboard-recent-row" key={`${evaluation.kind}-${evaluation.id}`}>
        <div className="dashboard-recent-main"><strong>{evaluation.name}</strong>
          <span>{evaluation.kind === "official" ? "Official" : "Custom"} · {evaluation.function_name}</span>
          <time dateTime={evaluation.created_at}>{formatLocalTimestamp(evaluation.created_at)}</time></div>
        <div className="dashboard-recent-tests"><span>{evaluation.total_tests} cases with recorded outcomes</span>
          <small><i className="history-passed">{evaluation.passed_tests} passed</i><i className="history-failed">{evaluation.failed_tests} failed</i>
            <i className="exercise-outcome-errors">{evaluation.error_tests} errors</i></small></div>
        <div className="dashboard-recent-status"><span className={`history-status history-status-${evaluation.status}`}>{statusLabels[evaluation.status]}</span>
          <strong>{evaluation.success_rate === null ? "N/A" : `${evaluation.success_rate.toFixed(1)}%`}</strong></div>
        <Link className="history-report-link" to={evaluationReportPath(evaluation.kind, evaluation.id)}
          aria-label={`View ${evaluation.kind} report for ${evaluation.name}, evaluation ${evaluation.id}`}>Report <ArrowRight size={14} /></Link>
      </article>)}</div>}
  </section>;
}
