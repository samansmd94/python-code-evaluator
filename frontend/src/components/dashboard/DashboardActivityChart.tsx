import type { DashboardAnalyticsResponse } from "../../types/api";

type ActivityDay = DashboardAnalyticsResponse["activity"][number];

interface DashboardActivityChartProps {
  activity: ActivityDay[];
  rangeDays: 7 | 30;
}

export function DashboardActivityChart({ activity, rangeDays }: DashboardActivityChartProps) {
  const evaluationTotal = activity.reduce((sum, day) => sum + day.evaluations, 0);
  const outcomeTotal = activity.reduce(
    (sum, day) => sum + day.passed_tests + day.failed_tests + day.error_tests,
    0,
  );
  const maxEvaluations = Math.max(1, ...activity.map((day) => day.evaluations));
  const maxOutcomes = Math.max(
    1,
    ...activity.map((day) => day.passed_tests + day.failed_tests + day.error_tests),
  );
  const visibleLabelEvery = rangeDays === 7 ? 1 : 5;

  return (
    <section className="surface-card dashboard-panel activity-panel" aria-label="Evaluation activity">
      <div className="dashboard-panel-heading">
        <div>
          <p className="eyebrow">Activity</p>
          <h2>Evaluation trends</h2>
        </div>
        <span className="dashboard-window-label">Last {rangeDays} days · UTC</span>
      </div>

      <div className="sr-only">
        <table>
          <caption>Daily evaluation and recorded test outcome counts for the last {rangeDays} UTC days</caption>
          <thead><tr><th scope="col">Date (UTC)</th><th scope="col">Evaluations</th><th scope="col">Passed outcomes</th><th scope="col">Failed outcomes</th><th scope="col">Error outcomes</th></tr></thead>
          <tbody>{activity.map((day) => (
            <tr key={day.date}>
              <th scope="row">{formatUtcDate(day.date)}</th>
              <td>{day.evaluations}</td><td>{day.passed_tests}</td><td>{day.failed_tests}</td><td>{day.error_tests}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>

      {evaluationTotal === 0 ? (
        <p className="dashboard-chart-empty">No evaluation activity in this date range.</p>
      ) : (
        <>
          <div className="dashboard-chart-section">
            <div className="dashboard-chart-title-row">
              <h3>Evaluations per day</h3>
              <span>{evaluationTotal} total</span>
            </div>
            <div aria-hidden="true" className={`dashboard-bar-chart dashboard-bar-chart-${rangeDays}`}>
              {activity.map((day, index) => (
                <DayColumn
                  key={day.date}
                  day={day}
                  index={index}
                  labelEvery={visibleLabelEvery}
                  heightPercent={(day.evaluations / maxEvaluations) * 100}
                  kind="evaluations"
                  value={day.evaluations}
                />
              ))}
            </div>
          </div>

          <div className="dashboard-chart-section dashboard-outcome-chart">
            <div className="dashboard-chart-title-row">
              <h3>Test outcomes per day</h3>
              <div className="dashboard-chart-legend" aria-label="Test outcome legend">
                <span><i className="legend-passed" />Passed</span>
                <span><i className="legend-failed" />Failed</span>
                <span><i className="legend-errors" />Errors</span>
              </div>
            </div>
            {outcomeTotal === 0 ? (
              <p className="dashboard-chart-empty dashboard-chart-empty-small">
                No per-case outcomes are recorded for these evaluations.
              </p>
            ) : (
              <div aria-hidden="true" className={`dashboard-bar-chart dashboard-bar-chart-${rangeDays}`}>
                {activity.map((day, index) => {
                  const total = day.passed_tests + day.failed_tests + day.error_tests;
                  const heightPercent = (total / maxOutcomes) * 100;
                  return (
                    <DayColumn
                      key={day.date}
                      day={day}
                      index={index}
                      labelEvery={visibleLabelEvery}
                      heightPercent={heightPercent}
                      kind="outcomes"
                      value={total}
                    />
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}

function DayColumn({
  day,
  index,
  labelEvery,
  heightPercent,
  kind,
  value,
}: {
  day: ActivityDay;
  index: number;
  labelEvery: number;
  heightPercent: number;
  kind: "evaluations" | "outcomes";
  value: number;
}) {
  const showLabel = index % labelEvery === 0 || index === 29;
  const total = day.passed_tests + day.failed_tests + day.error_tests;
  const dateLabel = formatUtcDate(day.date);

  return (
    <div className="dashboard-day-column" title={`${dateLabel}: ${kind === "evaluations" ? `${value} evaluations` : `${day.passed_tests} passed, ${day.failed_tests} failed, ${day.error_tests} errors`}`}>
      <span className="dashboard-day-value">{value > 0 ? value : ""}</span>
      <div className="dashboard-day-track">
        {kind === "evaluations" ? (
          <span
            className={`dashboard-evaluation-bar${value === 0 ? " is-zero" : ""}`}
            style={{ height: `${value === 0 ? 2 : heightPercent}%` }}
          />
        ) : (
          <span className="dashboard-outcome-stack" style={{ height: `${total === 0 ? 2 : heightPercent}%` }}>
            <i className="outcome-segment-errors" style={{ flexGrow: day.error_tests }} />
            <i className="outcome-segment-failed" style={{ flexGrow: day.failed_tests }} />
            <i className="outcome-segment-passed" style={{ flexGrow: day.passed_tests }} />
          </span>
        )}
      </div>
      <span className="dashboard-day-label">{showLabel ? shortUtcDate(day.date) : ""}</span>
    </div>
  );
}

function formatUtcDate(value: string): string {
  const date = new Date(`${value}T00:00:00Z`);
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(date);
}

function shortUtcDate(value: string): string {
  const date = new Date(`${value}T00:00:00Z`);
  return new Intl.DateTimeFormat(undefined, {
    month: "numeric",
    day: "numeric",
    timeZone: "UTC",
  }).format(date);
}
