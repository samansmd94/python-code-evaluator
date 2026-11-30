import { AlertTriangle, CheckCircle2, CircleX, Clock3 } from "lucide-react";
import type { EvaluationReport, TestOutcomeStatus } from "../types/api";

interface EvaluationResultPanelProps {
  report: EvaluationReport;
  notice?: string;
}

const outcomeLabels: Record<TestOutcomeStatus, string> = {
  passed: "Passed",
  failed: "Failed",
  syntax_error: "Syntax error",
  missing_function: "Function missing",
  runtime_error: "Runtime error",
  timeout: "Timed out",
  output_limit: "Output limit",
};

export function EvaluationResultPanel({ report, notice }: EvaluationResultPanelProps) {
  const allPassed = report.total_tests > 0 && report.passed_tests === report.total_tests;
  const hasTestErrors = report.error_tests > 0;
  const title = report.status !== "completed"
    ? statusTitle(report.status)
    : allPassed
      ? "All tests passed"
      : hasTestErrors
        ? "Evaluation completed with execution errors"
        : report.failed_tests > 0
          ? "Some tests failed"
          : statusTitle(report.status);

  return (
    <section className="surface-card evaluation-card" aria-label="Evaluation results">
      <div className="evaluation-heading">
        <div>
          <p className="eyebrow">Evaluation report · #{report.id}</p>
          <h2 aria-live="polite" aria-atomic="true">{title}</h2>
        </div>
        <span className={`evaluation-status evaluation-status-${report.status}`}>
          {statusLabel(report.status)}
        </span>
      </div>
      {notice ? <p className="evaluation-notice" role="status">{notice}</p> : null}
      {report.failure_message ? (
        <p className="evaluation-failure" role="alert">{report.failure_message}</p>
      ) : null}

      <div className="evaluation-stats">
        <Metric icon={<CheckCircle2 size={17} />} label="Passed" value={report.passed_tests} kind="passed" />
        <Metric icon={<CircleX size={17} />} label="Failed" value={report.failed_tests} kind="failed" />
        <Metric icon={<AlertTriangle size={17} />} label="Errors" value={report.error_tests} kind="errors" />
        <Metric icon={<Clock3 size={17} />} label="Duration" value={`${report.duration_ms} ms`} kind="duration" />
      </div>
      <p className="evaluation-summary">
        {report.total_tests} {report.total_tests === 1 ? "case" : "cases"} with recorded outcomes · {formatRate(report.success_rate)} success
      </p>

      {report.total_tests === 0 ? (
        <p className="evaluation-notice" role="status">
          No individual test outcomes were recorded for this evaluation.
        </p>
      ) : null}

      {report.test_results.length ? (
        <div className="evaluation-results-list">
          {report.test_results.map((result) => (
            <details className="evaluation-result" key={result.id}>
              <summary>
                <span className={`result-indicator result-indicator-${result.status}`} />
                <strong>Test {result.case_number}</strong>
                <span className={`result-label result-label-${result.status}`}>
                  {outcomeLabels[result.status]}
                </span>
                <span className="result-duration">{result.duration_ms} ms</span>
              </summary>
              <div className="evaluation-result-body">
                <ValueDetail label="Input" value={result.input_data} />
                <ValueDetail label="Expected" value={result.expected_output} />
                <ValueDetail label="Actual" value={result.actual_output} />
                {result.error_message ? (
                  <p className="result-error-detail">{result.error_message}</p>
                ) : null}
              </div>
            </details>
          ))}
        </div>
      ) : null}
    </section>
  );
}

function Metric({
  icon,
  label,
  value,
  kind,
}: {
  icon: React.ReactNode;
  label: string;
  value: string | number;
  kind: string;
}) {
  return (
    <div className={`evaluation-metric evaluation-metric-${kind}`}>
      <span>{icon}</span>
      <div><small>{label}</small><strong>{value}</strong></div>
    </div>
  );
}

function ValueDetail({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="result-value-detail">
      <span>{label}</span>
      <code>{formatValue(value)}</code>
    </div>
  );
}

function statusTitle(status: EvaluationReport["status"]): string {
  switch (status) {
    case "invalid_submission": return "Submission needs attention";
    case "timed_out": return "Evaluation timed out";
    case "output_limit": return "Evaluation output limit reached";
    case "infrastructure_error": return "Execution service unavailable";
    case "internal_error": return "Evaluation could not be completed";
    case "running": return "Evaluation in progress";
    case "interrupted": return "Evaluation interrupted";
    case "completed": return "Evaluation complete";
  }
}

function statusLabel(status: EvaluationReport["status"]): string {
  switch (status) {
    case "completed": return "Completed";
    case "invalid_submission": return "Invalid submission";
    case "timed_out": return "Whole evaluation timed out";
    case "output_limit": return "Evaluation output limit";
    case "infrastructure_error": return "Infrastructure error";
    case "internal_error": return "Internal error";
    case "running": return "Running";
    case "interrupted": return "Interrupted";
  }
}

function formatRate(rate: number | null): string {
  return rate === null ? "N/A" : `${rate.toFixed(1)}%`;
}

function formatValue(value: unknown): string {
  if (value === null) return "None";
  if (value === undefined) return "—";
  try {
    return JSON.stringify(value) ?? String(value);
  } catch {
    return String(value);
  }
}
