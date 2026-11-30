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
