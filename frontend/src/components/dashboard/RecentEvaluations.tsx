import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import type { DashboardAnalyticsResponse, EvaluationStatus } from "../../types/api";
import { formatRate } from "./ExerciseBreakdown";
import { formatLocalTimestamp } from "../../utils/dateTime";

interface RecentEvaluationsProps {
  evaluations: DashboardAnalyticsResponse["recent_evaluations"];
}

export function RecentEvaluations({ evaluations }: RecentEvaluationsProps) {
  return (
    <section className="surface-card dashboard-panel recent-evaluations-panel" aria-label="Recent evaluations">
      <div className="dashboard-panel-heading">
        <div>
          <p className="eyebrow">Latest activity</p>
          <h2>Recent evaluations</h2>
        </div>
        <Link className="text-link" to="/history">View history <ArrowRight size={14} /></Link>
      </div>
      {evaluations.length === 0 ? (
        <p className="dashboard-chart-empty">Saved evaluation reports will appear here after a solution is evaluated.</p>
      ) : (
        <div className="dashboard-recent-list">
          {evaluations.map((evaluation) => (
            <article className="dashboard-recent-row" key={evaluation.id}>
              <div className="dashboard-recent-main">
                <strong>{evaluation.exercise_title}</strong>
                <span>{evaluation.test_suite_name}</span>
                <time dateTime={evaluation.created_at}>{formatLocalTimestamp(evaluation.created_at)}</time>
              </div>
              <div className="dashboard-recent-tests">
                <span>{evaluation.cases_with_recorded_outcomes} cases with recorded outcomes</span>
                <small>
                  <i className="history-passed">{evaluation.passed_tests} passed</i>
                  <i className="history-failed">{evaluation.failed_tests} failed</i>
                  <i className="exercise-outcome-errors">{evaluation.error_tests} errors</i>
                </small>
              </div>
              <div className="dashboard-recent-status">
                <span className={`history-status history-status-${evaluation.status}`}>
                  {statusLabel(evaluation.status)}
                </span>
                <strong>{formatRate(evaluation.success_rate)}</strong>
              </div>
              <Link
                className="history-report-link"
                to={`/history/${evaluation.id}`}
                aria-label={`View report for ${evaluation.exercise_title}, evaluation ${evaluation.id}`}
              >
                Report <ArrowRight size={14} />
              </Link>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function statusLabel(status: EvaluationStatus): string {
  switch (status) {
    case "completed": return "Completed";
    case "invalid_submission": return "Invalid submission";
    case "timed_out": return "Whole evaluation timed out";
    case "output_limit": return "Output limit";
    case "infrastructure_error": return "Infrastructure error";
    case "internal_error": return "Internal error";
    case "running": return "Running";
    case "interrupted": return "Interrupted";
  }
}
