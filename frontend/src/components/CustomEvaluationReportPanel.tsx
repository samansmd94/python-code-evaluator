import { CheckCircle2, CircleX, Clock3, TriangleAlert } from "lucide-react";
import type { CustomEvaluationReport, CustomEvaluationStatus } from "../types/api";
import { formatLocalTimestamp } from "../utils/dateTime";

const statusLabels: Record<CustomEvaluationStatus, string> = {
  running: "Running",
  completed: "Completed",
  invalid_submission: "Invalid submission",
  timed_out: "Timed out",
  output_limit: "Output limit",
  infrastructure_error: "Infrastructure error",
  internal_error: "Internal error",
  interrupted: "Interrupted",
};

function displayJson(value: unknown): string {
  const serialized = JSON.stringify(value, null, 2);
  return serialized === undefined ? "Unavailable" : serialized;
}

function caseStatusLabel(status: string): string {
  return ({
    passed: "Passed",
    failed: "Failed",
    syntax_error: "Syntax error",
    missing_function: "Function missing",
    runtime_error: "Runtime error",
    timeout: "Timed out",
    output_limit: "Output limit",
  } as Record<string, string>)[status] ?? status;
}

export function CustomEvaluationReportPanel({ report }: { report: CustomEvaluationReport }) {
  const hasRecordedCases = report.total_tests > 0;
  const runFailure = ["timed_out", "output_limit", "infrastructure_error", "internal_error", "interrupted"].includes(report.status);
  const ReportIcon = runFailure ? TriangleAlert : report.failed_tests || report.error_tests ? CircleX : CheckCircle2;

  return (
    <section className="surface-card custom-report" aria-label="Custom evaluation report">
      <header className="custom-report-heading">
        <div>
          <p className="eyebrow">Custom evaluation · #{report.id}</p>
          <h2>{report.name}</h2>
          <p className="custom-report-signature"><code>{report.function_signature}</code></p>
        </div>
        <span className={`custom-status custom-status-${report.status}`}>
          <ReportIcon size={15} aria-hidden="true" /> {statusLabels[report.status]}
        </span>
      </header>

      <div className="custom-report-meta">
        <span>Created <time dateTime={report.created_at}>{formatLocalTimestamp(report.created_at)}</time></span>
        <span>{report.comparison_mode === "exact" ? "Exact comparison" : `Tolerance ±${report.tolerance ?? "N/A"}`}</span>
        <span><Clock3 size={14} aria-hidden="true" /> {report.duration_ms} ms</span>
      </div>

      <div className="custom-report-counts" aria-label="Evaluation test counts">
        <div><strong>{report.passed_tests}</strong><span>Passed</span></div>
        <div><strong>{report.failed_tests}</strong><span>Failed</span></div>
        <div><strong>{report.error_tests}</strong><span>Errors</span></div>
        <div><strong>{report.total_tests} / {report.planned_test_count}</strong><span>Recorded / planned</span></div>
        <div><strong>{report.success_rate === null ? "N/A" : `${report.success_rate.toFixed(1)}%`}</strong><span>Success rate</span></div>
      </div>

      {report.failure_message ? <p className="custom-report-failure" role="status">{report.failure_message}</p> : null}
      {!hasRecordedCases ? (
        <p className="custom-report-empty">No individual test outcomes were recorded for this run.</p>
      ) : (
        <div className="custom-result-list">
          {report.test_results.map((result) => {
            const actualUnavailable = !["passed", "failed"].includes(result.status);
            return (
              <article className="custom-result-card" key={result.id}>
                <header>
                  <h3>{result.case_index}. {result.case_name}</h3>
                  <span className={`custom-case-status custom-case-status-${result.status}`}>
                    {caseStatusLabel(result.status)}
                  </span>
                </header>
                <dl className="custom-result-values">
                  <div><dt>Positional arguments</dt><dd><pre>{displayJson(result.args_snapshot)}</pre></dd></div>
                  <div><dt>Keyword arguments</dt><dd><pre>{displayJson(result.kwargs_snapshot)}</pre></dd></div>
                  <div><dt>Expected</dt><dd><pre>{displayJson(result.expected_output)}</pre></dd></div>
                  <div><dt>Actual</dt><dd><pre>{actualUnavailable ? "Unavailable — the case did not return a value." : displayJson(result.actual_output)}</pre></dd></div>
                </dl>
                {result.error_message ? <p className="custom-result-error">{result.error_message}</p> : null}
              </article>
            );
          })}
        </div>
      )}

      <details className="custom-source-snapshot">
        <summary>View saved source snapshot</summary>
        <pre><code>{report.source_code}</code></pre>
      </details>
    </section>
  );
}
