import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Clock3, FileSearch2 } from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError, getEvaluationHistory, getExercises } from "../api/client";
import { PageHeader } from "../components/PageHeader";
import { StatePanel } from "../components/StatePanel";
import { formatLocalTimestamp } from "../utils/dateTime";
import type { EvaluationHistoryPage, Exercise, EvaluationStatus } from "../types/api";

const PAGE_SIZE = 20;

export function HistoryPage() {
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [selectedExercise, setSelectedExercise] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<EvaluationHistoryPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exerciseError, setExerciseError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    setPage(null);

    Promise.allSettled([
      getEvaluationHistory(PAGE_SIZE, offset, selectedExercise || undefined),
      getExercises(),
    ])
      .then(([historyResult, exerciseResult]) => {
        if (!active) return;
        if (historyResult.status === "fulfilled") setPage(historyResult.value);
        else {
          const cause = historyResult.reason as unknown;
          setError(cause instanceof ApiError ? cause.message : "Evaluation history could not be loaded.");
        }
        if (exerciseResult.status === "fulfilled") setExercises(exerciseResult.value);
        else setExerciseError("Exercise names are unavailable, so filtering is disabled.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [offset, selectedExercise]);

  function changeExercise(value: string) {
    setSelectedExercise(value);
    setOffset(0);
  }

  const pageCount = page ? Math.max(1, Math.ceil(page.total / PAGE_SIZE)) : 1;
  const currentPage = page ? Math.floor(page.offset / PAGE_SIZE) + 1 : 1;

  return (
    <>
      <PageHeader
        eyebrow="Your activity"
        title="Evaluation history"
        description="Browse saved evaluation runs and open a report to inspect its test results."
      />

      <section className="history-toolbar surface-card" aria-label="History filters">
        <label>
          <span>Filter by exercise</span>
          <select
            aria-label="Filter by exercise"
            value={selectedExercise}
            onChange={(event) => changeExercise(event.currentTarget.value)}
            disabled={Boolean(exerciseError)}
          >
            <option value="">All exercises</option>
            {exercises.map((exercise) => (
              <option key={exercise.slug} value={exercise.slug}>{exercise.title}</option>
            ))}
          </select>
        </label>
        {page ? <span className="history-total">{page.total} saved {page.total === 1 ? "run" : "runs"}</span> : null}
      </section>
      {exerciseError ? <p className="inline-warning" role="status">{exerciseError}</p> : null}

      {error ? (
        <StatePanel
          kind="error"
          title="History unavailable"
          message={error}
          action={(
            <button className="button-secondary" type="button" onClick={() => window.location.reload()}>
              Try again
            </button>
          )}
        />
      ) : loading ? (
        <StatePanel
          kind="loading"
          title="Loading evaluation history"
          message="Retrieving saved runs from the local database."
        />
      ) : page && page.items.length === 0 ? (
        <section className="history-empty surface-card">
          <span className="history-empty-icon"><FileSearch2 size={23} /></span>
          <p className="eyebrow">Saved activity</p>
          <h2>{selectedExercise ? "No runs for this exercise" : "No evaluations yet"}</h2>
          <p>
            {selectedExercise
              ? "Choose another exercise or clear the filter to see other saved runs."
              : "Evaluation attempts will appear here after you run tests from an exercise."}
          </p>
          {!selectedExercise ? (
            <Link className="history-capability" to="/exercises">
              <Clock3 size={15} /> Browse exercises
            </Link>
          ) : null}
        </section>
      ) : page ? (
        <>
          <div className="history-table-wrap surface-card">
            <table className="history-table">
              <thead>
                <tr>
                  <th scope="col">Exercise / suite</th>
                  <th scope="col">Submitted</th>
                  <th scope="col">Status</th>
                  <th scope="col">Tests</th>
                  <th scope="col">Success</th>
                  <th scope="col"><span className="sr-only">Report</span></th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((item) => (
                  <tr key={item.id}>
                    <td data-label="Exercise / suite">
                      <strong>{item.exercise_title}</strong>
                      <small>{item.test_suite_name}</small>
                    </td>
                    <td data-label="Submitted">
                      <time dateTime={item.created_at}>{formatLocalTimestamp(item.created_at)}</time>
                    </td>
                    <td data-label="Status">
                        <span className={`history-status history-status-${item.status}`}>
                        {statusLabel(item.status)}
                      </span>
                    </td>
                    <td data-label="Tests">
                      <span className="history-test-counts">
                        <strong className="history-passed">{item.passed_tests} passed</strong>
                        <strong className="history-failed">{item.failed_tests} failed</strong>
                        <small>{item.total_tests} recorded</small>
                      </span>
                    </td>
                    <td data-label="Success">{formatRate(item.success_rate)}</td>
                    <td data-label="Report">
                      <Link
                        className="history-report-link"
                        to={`/history/${item.id}`}
                        aria-label={`View report for ${item.exercise_title}, evaluation ${item.id}`}
                      >
                        View report <ArrowRight size={14} />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <nav className="history-pagination" aria-label="History pagination">
            <span>Page {currentPage} of {pageCount}</span>
            <div>
              <button
                className="button-secondary"
                type="button"
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0 || loading}
              >
                <ArrowLeft size={14} /> Previous
              </button>
              <button
                className="button-secondary"
                type="button"
                onClick={() => setOffset(offset + PAGE_SIZE)}
                disabled={offset + PAGE_SIZE >= page.total || loading}
              >
                Next <ArrowRight size={14} />
              </button>
            </div>
          </nav>
        </>
      ) : null}
    </>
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

function formatRate(rate: number | null): string {
  return rate === null ? "N/A" : `${rate.toFixed(1)}%`;
}
