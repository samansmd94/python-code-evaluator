import type { DashboardAnalyticsResponse } from "../../types/api";

interface ExerciseBreakdownProps {
  exercises: DashboardAnalyticsResponse["exercise_breakdown"];
  rangeDays: 7 | 30;
}

export function ExerciseBreakdown({ exercises, rangeDays }: ExerciseBreakdownProps) {
  const maxEvaluations = Math.max(1, ...exercises.map((item) => item.evaluations));

  return (
    <section className="surface-card dashboard-panel exercise-breakdown-panel" aria-label="Exercise performance">
      <div className="dashboard-panel-heading">
        <div>
          <p className="eyebrow">Exercise performance</p>
          <h2>Most evaluated</h2>
        </div>
        <span className="dashboard-window-label">Last {rangeDays} days</span>
      </div>
      {exercises.length === 0 ? (
        <p className="dashboard-chart-empty">No evaluations in this date range.</p>
      ) : (
        <ol className="exercise-breakdown-list">
          {exercises.map((exercise) => (
            <li className="exercise-breakdown-item" key={exercise.exercise_slug}>
              <div className="exercise-breakdown-topline">
                <strong>{exercise.exercise_title}</strong>
                <span>{exercise.evaluations} {exercise.evaluations === 1 ? "run" : "runs"}</span>
              </div>
              <div
                className="exercise-evaluation-track"
                role="img"
                aria-label={`${exercise.exercise_title}: ${exercise.evaluations} evaluations`}
              >
                <span style={{ width: `${(exercise.evaluations / maxEvaluations) * 100}%` }} />
              </div>
              <div className="exercise-breakdown-stats">
                <span className="history-passed">{exercise.passed_tests} passed</span>
                <span className="history-failed">{exercise.failed_tests} failed</span>
                <span className="exercise-outcome-errors">{exercise.error_tests} errors</span>
                <strong>{formatRate(exercise.pass_rate)}</strong>
              </div>
              <small className="exercise-outcome-caption">
                {exercise.cases_with_recorded_outcomes} cases with recorded outcomes · pass rate
              </small>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function formatRate(rate: number | null): string {
  return rate === null ? "N/A" : `${rate.toFixed(1)}%`;
}
