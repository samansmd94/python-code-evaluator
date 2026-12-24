export type Difficulty = "beginner" | "intermediate" | "advanced";

export interface ExerciseExample {
  input: unknown[];
  output: unknown;
}

export interface Exercise {
  id: number;
  slug: string;
  title: string;
  description: string;
  function_name: string;
  function_signature: string;
  difficulty: Difficulty;
  requirements: string[];
  examples: ExerciseExample[];
  created_at: string;
}

export interface TestSuite {
  id: number;
  slug: string;
  exercise_slug: string;
  name: string;
  description: string;
  version: number;
  case_count: number;
  created_at: string;
}

export interface TestCase {
  id: number;
  test_suite_id: number;
  case_number: number;
  input_data: unknown[];
  expected_output: unknown;
  created_at: string;
}

export interface ExerciseSuiteDetails extends TestSuite {
  cases: TestCase[];
}

export type TestOutcomeStatus =
  | "passed"
  | "failed"
  | "syntax_error"
  | "missing_function"
  | "runtime_error"
  | "timeout"
  | "output_limit";

export type EvaluationStatus =
  | "completed"
  | "invalid_submission"
  | "timed_out"
  | "output_limit"
  | "infrastructure_error"
  | "internal_error"
  | "running"
  | "interrupted";

export interface SubmissionCreate {
  test_suite_slug: string;
  source_code: string;
}

export interface EvaluationTestResult {
  id: number;
  test_case_id: number | null;
  case_number: number;
  input_data: unknown[];
  expected_output: unknown;
  actual_output: unknown;
  status: TestOutcomeStatus;
  error_message: string | null;
  duration_ms: number;
}

export interface EvaluationReport {
  id: number;
  submission_id: number;
  exercise_slug: string;
  test_suite_slug: string;
  source_code: string;
  status: EvaluationStatus;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  error_tests: number;
  success_rate: number | null;
  duration_ms: number;
  failure_message: string | null;
  created_at: string;
  test_results: EvaluationTestResult[];
}

export interface EvaluationSummary {
  id: number;
  exercise_slug: string;
  exercise_title: string;
  test_suite_slug: string;
  test_suite_name: string;
  created_at: string;
  status: EvaluationStatus;
  passed_tests: number;
  failed_tests: number;
  total_tests: number;
  success_rate: number | null;
  duration_ms: number;
}

export interface EvaluationHistoryPage {
  items: EvaluationSummary[];
  total: number;
  limit: number;
  offset: number;
}

export type DashboardRange = "7d" | "30d";

export interface DashboardAnalyticsResponse {
  range: {
    days: 7 | 30;
    start_date: string;
    end_date: string;
    timezone: "UTC";
  };
  overview: {
    total_evaluations: number;
    completed_evaluations: number;
    evaluations_with_failed_tests: number;
    evaluations_with_errors: number;
    cases_with_recorded_outcomes: number;
    passed_tests: number;
    failed_tests: number;
    error_tests: number;
    overall_test_pass_rate: number | null;
  };
  activity: {
    date: string;
    evaluations: number;
    passed_tests: number;
    failed_tests: number;
    error_tests: number;
  }[];
  exercise_breakdown: {
    exercise_slug: string;
    exercise_title: string;
    evaluations: number;
    cases_with_recorded_outcomes: number;
    passed_tests: number;
    failed_tests: number;
    error_tests: number;
    pass_rate: number | null;
  }[];
  recent_evaluations: {
    id: number;
    exercise_slug: string;
    exercise_title: string;
    test_suite_slug: string;
    test_suite_name: string;
    created_at: string;
    status: EvaluationStatus;
    cases_with_recorded_outcomes: number;
    passed_tests: number;
    failed_tests: number;
    error_tests: number;
    success_rate: number | null;
    duration_ms: number;
  }[];
}

export interface CustomParameter {
  name: string;
  kind: "positional_only" | "positional_or_keyword" | "var_positional" | "keyword_only" | "var_keyword";
  annotation: string | null;
  default_expression: string | null;
}

export interface DetectedCustomFunction {
  name: string;
  signature: string;
  parameters: CustomParameter[];
  ambiguous: boolean;
}

export interface CustomSourceDiagnostic {
  code: "syntax_error" | "inspection_limit" | "parser_error";
  message: string;
  line: number | null;
  column: number | null;
  end_line: number | null;
  end_column: number | null;
}

export interface CustomSourceInspection {
  syntax_valid: boolean | null;
  bom_removed: boolean;
  functions: DetectedCustomFunction[];
  unsupported_targets: { name: string; reason: string }[];
  diagnostic: CustomSourceDiagnostic | null;
}

export interface CustomComparisonSettings {
  mode: "exact" | "tolerance";
  tolerance?: number | null;
}

export interface CustomTestCase {
  name: string;
  args: unknown[];
  kwargs: Record<string, unknown>;
  expected: unknown;
}

export interface CustomTestSuite {
  format: "python-code-evaluator.test-suite";
  version: 1;
  name: string;
  function_name: string;
  comparison: CustomComparisonSettings;
  test_cases: CustomTestCase[];
}

export type CustomEvaluationStatus = EvaluationStatus;
export type CustomCaseStatus =
  | "passed"
  | "failed"
  | "syntax_error"
  | "missing_function"
  | "runtime_error"
  | "timeout"
  | "output_limit";

export interface CustomTestResult {
  id: number;
  case_index: number;
  case_name: string;
  args_snapshot: unknown[];
  kwargs_snapshot: Record<string, unknown>;
  expected_output: unknown;
  actual_output: unknown;
  status: CustomCaseStatus;
  error_message: string | null;
  duration_ms: number;
}

export interface CustomEvaluationReport {
  id: number;
  kind: "custom";
  name: string;
  original_filename: string | null;
  source_code: string;
  function_name: string;
  function_signature: string;
  comparison_mode: "exact" | "tolerance";
  tolerance: number | null;
  test_cases_snapshot: CustomTestCase[];
  planned_test_count: number;
  status: CustomEvaluationStatus;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  error_tests: number;
  success_rate: number | null;
  duration_ms: number;
  failure_message: string | null;
  created_at: string;
  completed_at: string | null;
  test_results: CustomTestResult[];
}

export interface CustomAPIErrorDetail {
  code: string;
  message: string;
  evaluation_id?: number;
}

export type EvaluationKind = "official" | "custom";
export type KindFilter = "all" | EvaluationKind;
export type HistorySort = "newest" | "oldest";

export interface UnifiedEvaluation {
  id: number;
  kind: EvaluationKind;
  name: string;
  function_name: string;
  exercise_slug: string | null;
  test_suite_name: string | null;
  status: EvaluationStatus;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  error_tests: number;
  success_rate: number | null;
  duration_ms: number;
  created_at: string;
  completed_at: string | null;
}

export interface UnifiedHistoryPage {
  items: UnifiedEvaluation[];
  total: number;
  limit: number;
  offset: number;
}

export interface UnifiedMetrics {
  total_evaluations: number;
  official_evaluations: number;
  custom_evaluations: number;
  completed_evaluations: number;
  running_evaluations: number;
  evaluations_with_failed_tests: number;
  evaluations_with_errors: number;
  interrupted_evaluations: number;
  terminal_failure_evaluations: number;
  cases_with_recorded_outcomes: number;
  passed_tests: number;
  failed_tests: number;
  error_tests: number;
  overall_test_pass_rate: number | null;
}

export interface UnifiedDashboard {
  range: DashboardAnalyticsResponse["range"];
  kind: KindFilter;
  overview: UnifiedMetrics;
  activity: DashboardAnalyticsResponse["activity"];
  kind_breakdown: { kind: EvaluationKind; metrics: UnifiedMetrics }[];
  recent_evaluations: UnifiedEvaluation[];
}

export interface UnifiedHistoryFilters {
  kind?: KindFilter;
  search?: string;
  status?: EvaluationStatus;
  start_date?: string;
  end_date?: string;
  sort?: HistorySort;
  limit?: number;
  offset?: number;
}
