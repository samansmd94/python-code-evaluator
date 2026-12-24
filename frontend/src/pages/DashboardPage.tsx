import { useEffect, useState, type ReactNode } from "react";
import { Activity, AlertTriangle, ArrowRight, CheckCircle2, ListChecks } from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError, getExercises, getUnifiedDashboard } from "../api/client";
import { DashboardActivityChart } from "../components/dashboard/DashboardActivityChart";
import { RecentEvaluations } from "../components/dashboard/RecentEvaluations";
import { PageHeader } from "../components/PageHeader";
import { StatePanel } from "../components/StatePanel";
import type { DashboardRange, Exercise, KindFilter, UnifiedDashboard } from "../types/api";

export function DashboardPage() {
  const [analytics, setAnalytics] = useState<UnifiedDashboard | null>(null);
  const [exercises, setExercises] = useState<Exercise[] | null>(null);
  const [catalogError, setCatalogError] = useState(false);
  const [range, setRange] = useState<DashboardRange>("7d");
  const [kind, setKind] = useState<KindFilter>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    getExercises().then((rows) => { if (active) setExercises(rows); }).catch(() => { if (active) setCatalogError(true); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    setLoading(true); setError(null);
    getUnifiedDashboard(range, kind).then((value) => { if (active) setAnalytics(value); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof ApiError ? cause.message : "Dashboard analytics could not be loaded."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [range, kind, retry]);

  return <>
    <PageHeader eyebrow="Workspace overview" title="Dashboard" description="A database-backed view of official and custom evaluations."
      action={<label className="dashboard-range-control"><span>Date range</span><select aria-label="Dashboard activity date range"
        value={range} onChange={(e) => setRange(e.target.value as DashboardRange)} disabled={loading}>
        <option value="7d">Last 7 days</option><option value="30d">Last 30 days</option></select></label>} />
    <div className="kind-tabs" role="group" aria-label="Dashboard evaluation type">
      {(["all", "official", "custom"] as const).map((value) => <button key={value} type="button" aria-pressed={kind === value}
        onClick={() => setKind(value)}>{value[0].toUpperCase() + value.slice(1)}</button>)}
    </div>
    {error ? <StatePanel kind="error" title="Dashboard unavailable" message={error} action={
      <button className="button-secondary" type="button" onClick={() => setRetry(retry + 1)}>Try again</button>} />
      : loading || !analytics ? <StatePanel kind="loading" title="Loading dashboard analytics" message="Calculating evaluation summaries from the local database." /> : <>
        {analytics.overview.total_evaluations === 0 ? <section className="dashboard-empty-banner" role="status"><Activity size={18} />
          <span>{kind === "all" ? "No evaluations are recorded yet in this period." : `No ${kind} evaluations are recorded in this period.`}</span>
          <Link to={kind === "custom" ? "/custom-evaluator" : "/exercises"}>{kind === "custom" ? "Open Custom Evaluator" : "Browse exercises"} <ArrowRight size={14} /></Link></section> : null}
        <section className="dashboard-overview-grid" aria-label="Evaluation overview for selected period">
          <Stat label="Total evaluations" value={analytics.overview.total_evaluations} detail="Selected UTC period" icon={<Activity size={18} />} tone="blue" />
          <Stat label="Official evaluations" value={analytics.overview.official_evaluations} detail="Official exercise runs" icon={<ListChecks size={18} />} tone="blue" />
          <Stat label="Custom evaluations" value={analytics.overview.custom_evaluations} detail="Custom runs" icon={<ListChecks size={18} />} tone="violet" />
          <Stat label="Completed evaluations" value={analytics.overview.completed_evaluations} detail="Run status: completed" icon={<CheckCircle2 size={18} />} tone="green" />
          <Stat label="Overall test pass rate" value={rate(analytics.overview.overall_test_pass_rate)} detail="Known per-case outcomes" icon={<CheckCircle2 size={18} />} tone="green" />
          <Stat label="Runs with errors" value={analytics.overview.evaluations_with_errors} detail="Case errors or run failure" icon={<AlertTriangle size={18} />} tone="amber" />
        </section>
        <section className="surface-card dashboard-run-summary" aria-label="Additional evaluation counts">
          {[
            ["Runs with failed tests", analytics.overview.evaluations_with_failed_tests],
            ["Recorded cases", analytics.overview.cases_with_recorded_outcomes],
            ["Running", analytics.overview.running_evaluations],
            ["Interrupted", analytics.overview.interrupted_evaluations],
            ["Terminal failures", analytics.overview.terminal_failure_evaluations],
          ].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}
        </section>
        <section className="dashboard-analytics-grid"><DashboardActivityChart activity={analytics.activity} rangeDays={analytics.range.days} />
          <section className="surface-card dashboard-panel" aria-label="Performance breakdown"><div className="dashboard-panel-heading"><div>
            <p className="eyebrow">Both evaluation types</p><h2>Performance breakdown</h2></div><span className="dashboard-window-label">Last {analytics.range.days} days</span></div>
            <ol className="exercise-breakdown-list">{analytics.kind_breakdown.map(({ kind: itemKind, metrics }) => <li className="exercise-breakdown-item" key={itemKind}>
              <div className="exercise-breakdown-topline"><strong>{itemKind === "official" ? "Official" : "Custom"}</strong><span>{metrics.total_evaluations} {metrics.total_evaluations === 1 ? "run" : "runs"}</span></div>
              <div className="exercise-breakdown-stats"><span className="history-passed">{metrics.passed_tests} passed</span>
                <span className="history-failed">{metrics.failed_tests} failed</span><span className="exercise-outcome-errors">{metrics.error_tests} errors</span>
                <strong>{rate(metrics.overall_test_pass_rate)}</strong></div><small className="exercise-outcome-caption">{metrics.cases_with_recorded_outcomes} cases with recorded outcomes</small>
            </li>)}</ol>
          </section></section>
        <RecentEvaluations evaluations={analytics.recent_evaluations} />
        {catalogError ? <p className="inline-warning" role="status">Exercise shortcuts are unavailable because the exercise catalog could not be loaded.</p> :
          <section className="surface-card dashboard-panel dashboard-catalog-panel"><div className="dashboard-panel-heading"><div><p className="eyebrow">Practice catalog</p><h2>Explore exercises</h2></div>
            <Link className="text-link" to="/exercises">All exercises <ArrowRight size={14} /></Link></div>
            {exercises?.slice(0, 4).map((exercise) => <Link key={exercise.id} className="dashboard-exercise-row" to={`/exercises/${encodeURIComponent(exercise.slug)}`}>
              <span className="exercise-row-mark">{exercise.function_name.slice(0, 1).toUpperCase()}</span><span className="exercise-row-text"><strong>{exercise.title}</strong><code>{exercise.function_signature}</code></span><ArrowRight size={16} /></Link>)}
          </section>}
      </>}
  </>;
}

function rate(value: number | null) { return value === null ? "N/A" : `${value.toFixed(1)}%`; }
function Stat({ label, value, detail, icon, tone }: { label: string; value: number | string; detail: string; icon: ReactNode; tone: string }) {
  return <article className="surface-card dashboard-stat-card" aria-label={`${label}: ${value}`}><div className="dashboard-stat-label"><span>{label}</span>
    <span className={`dashboard-stat-icon dashboard-stat-icon-${tone}`}>{icon}</span></div><strong className="dashboard-stat-value">{value}</strong><small>{detail}</small></article>;
}
