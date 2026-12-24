import type { EvaluationKind, EvaluationStatus } from "../types/api";

export const statusLabels: Record<EvaluationStatus, string> = {
  completed: "Completed",
  invalid_submission: "Invalid submission",
  timed_out: "Whole evaluation timed out",
  output_limit: "Output limit",
  infrastructure_error: "Infrastructure error",
  internal_error: "Internal error",
  running: "Running",
  interrupted: "Interrupted",
};

export function evaluationReportPath(kind: EvaluationKind, id: number): string {
  return kind === "custom" ? `/history/custom/${id}` : `/history/${id}`;
}
