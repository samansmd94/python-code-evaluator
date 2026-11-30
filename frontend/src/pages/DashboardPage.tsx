import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CircleX,
  ListChecks,
} from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError, getDashboardAnalytics, getExercises } from "../api/client";
import { DashboardActivityChart } from "../components/dashboard/DashboardActivityChart";
import { ExerciseBreakdown } from "../components/dashboard/ExerciseBreakdown";
import { RecentEvaluations } from "../components/dashboard/RecentEvaluations";
import { PageHeader } from "../components/PageHeader";
import { StatePanel } from "../components/StatePanel";
import type { DashboardAnalyticsResponse, DashboardRange, Exercise } from "../types/api";

export function DashboardPage() {
  const [analytics, setAnalytics] = useState<DashboardAnalyticsResponse | null>(null);
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [exerciseCatalogError, setExerciseCatalogError] = useState(false);
  const [range, setRange] = useState<DashboardRange>("7d");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getExercises().then((rows) => {
      if (active) setExercises(rows);
    }).catch(() => {
      if (active) setExerciseCatalogError(true);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    getDashboardAnalytics(range)
      .then((response) => {
        if (active) setAnalytics(response);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        setError(
          cause instanceof ApiError
            ? cause.message
            : "Dashboard analytics could not be loaded.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [range]);

  return (
    <>
      <PageHeader
        eyebrow="Workspace overview"
        title="Dashboard"
        description="A database-backed view of evaluation activity and test outcomes."
        action={(
          <label className="dashboard-range-control">
            <span>Date range</span>
            <select
              aria-label="Dashboard activity date range"
              value={range}
              onChange={(event) => setRange(event.currentTarget.value as DashboardRange)}
              disabled={loading}
            >
              <option value="7d">Last 7 days</option>
              <option value="30d">Last 30 days</option>
            </select>
          </label>
        )}
      />

      {error ? (
        <StatePanel
          kind="error"
          title="Dashboard unavailable"
          message={error}
          action={(
            <button className="button-secondary" type="button" onClick={() => window.location.reload()}>
              Try again
            </button>
          )}
        />
      ) : loading || analytics === null ? (
        <StatePanel
          kind="loading"
          title="Loading dashboard analytics"
          message="Calculating evaluation summaries from the local database."
        />
      ) : (
        <>
          {analytics.overview.total_evaluations === 0 ? (
            <section className="dashboard-empty-banner" role="status">
              <Activity size={18} />
              <span>No evaluations are recorded yet. Run tests from an exercise to populate these views.</span>
              <Link to="/exercises">Browse exercises <ArrowRight size={14} /></Link>
            </section>
          ) : null}

          <section className="dashboard-overview-grid" aria-label="All-time evaluation overview">
            <OverviewStat
              label="Total evaluations"
              value={analytics.overview.total_evaluations}
              detail="All saved evaluation runs"
              icon={<Activity size={18} />}
              tone="blue"
            />
            <OverviewStat
              label="Completed evaluations"
              value={analytics.overview.completed_evaluations}
              detail="Run status: completed"
              icon={<CheckCircle2 size={18} />}
              tone="green"
            />
            <OverviewStat
              label="Runs with failed tests"
              value={analytics.overview.evaluations_with_failed_tests}
              detail="At least one incorrect result"
              icon={<CircleX size={18} />}
              tone="red"
            />
            <OverviewStat
              label="Runs with errors"
              value={analytics.overview.evaluations_with_errors}
              detail="Test, timeout, or service error"
              icon={<AlertTriangle size={18} />}
              tone="amber"
            />
            <OverviewStat
              label="Overall test pass rate"
              value={formatRate(analytics.overview.overall_test_pass_rate)}
              detail="Known per-case outcomes"
              icon={<CheckCircle2 size={18} />}
              tone="green"
            />
            <OverviewStat
              label="Cases with recorded outcomes"
              value={analytics.overview.cases_with_recorded_outcomes}
              detail="Top-level timeouts excluded"
              icon={<ListChecks size={18} />}
              tone="violet"
            />
          </section>

          <section className="dashboard-analytics-grid">
            <DashboardActivityChart
              activity={analytics.activity}
              rangeDays={analytics.range.days}
            />
            <ExerciseBreakdown
              exercises={analytics.exercise_breakdown}
              rangeDays={analytics.range.days}
            />
          </section>

          <RecentEvaluations evaluations={analytics.recent_evaluations} />
          {exerciseCatalogError ? (
            <p className="inline-warning" role="status">
              Exercise shortcuts are unavailable because the exercise catalog could not be loaded.
            </p>
          ) : <CatalogQuickLinks exercises={exercises} />}
        </>
      )}
    </>
  );
}

function OverviewStat({
  label,
  value,
  detail,
  icon,
  tone,
}: {
  label: string;
  value: number | string;
  detail: string;
  icon: ReactNode;
  tone: "blue" | "green" | "red" | "amber" | "violet";
}) {
  return (
    <article className="surface-card dashboard-stat-card" aria-label={`${label}: ${value}`}>
      <div className="dashboard-stat-label">
        <span>{label}</span>
        <span className={`dashboard-stat-icon dashboard-stat-icon-${tone}`}>{icon}</span>
      </div>
      <strong className="dashboard-stat-value">{value}</strong>
      <small>{detail}</small>
    </article>
  );
}

function CatalogQuickLinks({ exercises }: { exercises: Exercise[] }) {
  return (
    <section className="surface-card dashboard-panel dashboard-catalog-panel">
      <div className="dashboard-panel-heading">
        <div>
          <p className="eyebrow">Practice catalog</p>
          <h2>Explore exercises</h2>
        </div>
        <Link className="text-link" to="/exercises">All exercises <ArrowRight size={14} /></Link>
      </div>
      {exercises.length === 0 ? (
        <p className="dashboard-chart-empty">Exercise shortcuts are unavailable. Browse the catalog to see available exercises.</p>
      ) : (
        <div className="dashboard-exercise-list">
          {exercises.slice(0, 4).map((exercise) => (
            <Link
              key={exercise.id}
              to={`/exercises/${encodeURIComponent(exercise.slug)}`}
              className="dashboard-exercise-row"
            >
              <span className="exercise-row-mark">
                {exercise.function_name.slice(0, 1).toUpperCase()}
              </span>
              <span className="exercise-row-text">
                <strong>{exercise.title}</strong>
                <code>{exercise.function_signature}</code>
              </span>
              <ArrowRight size={16} />
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

function formatRate(rate: number | null): string {
  return rate === null ? "N/A" : `${rate.toFixed(1)}%`;
}
