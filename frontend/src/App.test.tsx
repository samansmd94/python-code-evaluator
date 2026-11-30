import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { EvaluationResultPanel } from "./components/EvaluationResultPanel";
import type {
  EvaluationHistoryPage,
  EvaluationReport,
  Exercise,
  DashboardAnalyticsResponse,
  TestCase,
  TestSuite,
} from "./types/api";

vi.mock("@monaco-editor/react", () => ({
  // The DOM here is a test double; real Monaco accessibility needs browser review.
  default: (props: {
    value?: string;
    language?: string;
    theme?: string;
    options?: Record<string, unknown>;
    onChange?: (value: string | undefined) => void;
  }) => (
    <textarea
      aria-label={String(props.options?.ariaLabel ?? "Mock Python editor input")}
      data-editor-test-double="true"
      data-language={props.language}
      data-theme={props.theme}
      data-options={JSON.stringify(props.options)}
      value={props.value ?? ""}
      onChange={(event) => props.onChange?.(event.currentTarget.value)}
    />
  ),
}));

vi.mock("./api/client", () => ({
  ApiError: class ApiError extends Error {
    constructor(message: string, public status = 500, public evaluationId?: number) {
      super(message);
    }
  },
  getExercises: vi.fn(),
  getTestSuites: vi.fn(),
  getExercise: vi.fn(),
  getExerciseSuites: vi.fn(),
  getTestCases: vi.fn(),
  createSubmission: vi.fn(),
  getEvaluation: vi.fn(),
  getEvaluationHistory: vi.fn(),
  getTestSuite: vi.fn(),
  getDashboardAnalytics: vi.fn(),
}));

import {
  ApiError,
  getExercises,
  getExercise,
  getExerciseSuites,
  getTestCases,
  getTestSuites,
  createSubmission,
  getEvaluation,
  getEvaluationHistory,
  getTestSuite,
  getDashboardAnalytics,
} from "./api/client";
import { App } from "./App";
import { ExerciseEditorPanel } from "./components/ExerciseEditorPanel";

const exercise: Exercise = {
  id: 1,
  slug: "addition",
  title: "Add Two Numbers",
  description: "Return the sum of two numeric values.",
  function_name: "add",
  function_signature: "add(a, b)",
  difficulty: "beginner",
  requirements: ["Accept two numeric arguments.", "Return their sum."],
  examples: [{ input: [2, 3], output: 5 }],
  created_at: "2026-01-01T00:00:00Z",
};

const suite: TestSuite = {
  id: 1,
  slug: "addition-default-v1",
  exercise_slug: "addition",
  name: "Addition Test Suite",
  description: "Official addition cases.",
  version: 1,
  case_count: 2,
  created_at: "2026-01-01T00:00:00Z",
};

const cases: TestCase[] = [
  {
    id: 1,
    test_suite_id: 1,
    case_number: 1,
    input_data: [2, 3],
    expected_output: 5,
    created_at: "2026-01-01T00:00:00Z",
  },
  {
    id: 2,
    test_suite_id: 1,
    case_number: 2,
    input_data: [-1, 1],
    expected_output: 0,
    created_at: "2026-01-01T00:00:00Z",
  },
];

function evaluationReport(overrides: Partial<EvaluationReport> = {}): EvaluationReport {
  return {
    id: 15,
    submission_id: 9,
    exercise_slug: "addition",
    test_suite_slug: "addition-default-v1",
    source_code: "def add(a, b): return a + b",
    status: "completed",
    total_tests: 2,
    passed_tests: 1,
    failed_tests: 1,
    error_tests: 0,
    success_rate: 50,
    duration_ms: 42,
    failure_message: null,
    created_at: "2026-01-01T00:00:00Z",
    test_results: [
      {
        id: 31,
        test_case_id: 1,
        case_number: 1,
        input_data: [2, 3],
        expected_output: 5,
        actual_output: 5,
        status: "passed",
        error_message: null,
        duration_ms: 1,
      },
      {
        id: 32,
        test_case_id: 2,
        case_number: 2,
        input_data: [-1, 1],
        expected_output: 0,
        actual_output: -1,
        status: "failed",
        error_message: null,
        duration_ms: 1,
      },
    ],
    ...overrides,
  };
}

function historyPage(
  items: EvaluationHistoryPage["items"] = [],
  total = items.length,
  offset = 0,
): EvaluationHistoryPage {
  return { items, total, limit: 20, offset };
}

const historyItem: EvaluationHistoryPage["items"][number] = {
  id: 15,
  exercise_slug: "addition",
  exercise_title: "Add Two Numbers",
  test_suite_slug: "addition-default-v1",
  test_suite_name: "Addition Test Suite",
  created_at: "2026-01-01T12:30:00Z",
  status: "completed",
  passed_tests: 3,
  failed_tests: 1,
  total_tests: 4,
  success_rate: 75,
  duration_ms: 44,
};

const exercisesBySlug: Record<string, Exercise> = {
  addition: exercise,
  division: {
    ...exercise,
    id: 2,
    slug: "division",
    title: "Divide Two Numbers",
    description: "Return the quotient of two numbers.",
    function_name: "divide",
    function_signature: "divide(a, b)",
  },
  greeting: {
    ...exercise,
    id: 3,
    slug: "greeting",
    title: "Create a Greeting",
    description: "Return a greeting for the supplied name.",
    function_name: "greet",
    function_signature: "greet(name)",
  },
};

const starterCodeCases = [
  {
    slug: "addition",
    title: "Add Two Numbers",
    code: "def add(a, b):\n    # TODO: Return the sum of both arguments.\n    pass\n",
  },
  {
    slug: "division",
    title: "Divide Two Numbers",
    code: "def divide(a, b):\n    # TODO: Return the quotient and follow the zero-divisor requirement.\n    pass\n",
  },
  {
    slug: "greeting",
    title: "Create a Greeting",
    code: "def greet(name):\n    # TODO: Build the greeting required by this exercise.\n    pass\n",
  },
];

function renderApp(route = "/") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <App />
    </MemoryRouter>,
  );
}

function mockViewport(isMobile: boolean) {
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  let matches = isMobile;
  const query = {
    media: "(max-width: 680px)",
    get matches() { return matches; },
    onchange: null,
    addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => listeners.delete(listener),
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => true,
  } as unknown as MediaQueryList;
  Object.defineProperty(window, "matchMedia", { configurable: true, value: vi.fn(() => query) });
  return (next: boolean) => {
    matches = next;
    for (const listener of listeners) listener({ matches, media: query.media } as MediaQueryListEvent);
  };
}

function dashboardData(range: "7d" | "30d" = "7d"): DashboardAnalyticsResponse {
  const days = range === "7d" ? 7 : 30;
  const today = new Date();
  today.setUTCHours(0, 0, 0, 0);
  const todayIso = today.toISOString().slice(0, 10);
  return {
    range: { days, start_date: todayIso, end_date: todayIso, timezone: "UTC" },
    overview: {
      total_evaluations: 12,
      completed_evaluations: 9,
      evaluations_with_failed_tests: 3,
      evaluations_with_errors: 2,
      cases_with_recorded_outcomes: 40,
      passed_tests: 32,
      failed_tests: 5,
      error_tests: 3,
      overall_test_pass_rate: 80,
    },
    activity: Array.from({ length: days }, (_, index) => ({
      date: new Date(today.getTime() - (days - index - 1) * 86_400_000).toISOString().slice(0, 10),
      evaluations: index === days - 1 ? 2 : 0,
      passed_tests: index === days - 1 ? 3 : 0,
      failed_tests: index === days - 1 ? 1 : 0,
      error_tests: index === days - 1 ? 1 : 0,
    })),
    exercise_breakdown: [{
      exercise_slug: "addition",
      exercise_title: "Add Two Numbers",
      evaluations: 4,
      cases_with_recorded_outcomes: 12,
      passed_tests: 9,
      failed_tests: 2,
      error_tests: 1,
      pass_rate: 75,
    }, {
      exercise_slug: "division",
      exercise_title: "Divide Two Numbers",
      evaluations: 1,
      cases_with_recorded_outcomes: 0,
      passed_tests: 0,
      failed_tests: 0,
      error_tests: 0,
      pass_rate: null,
    }],
    recent_evaluations: [{
      id: 42,
      exercise_slug: "addition",
      exercise_title: "Add Two Numbers",
      test_suite_slug: "addition-default-v1",
      test_suite_name: "Addition Test Suite",
      created_at: "2026-11-28T12:00:00Z",
      status: "completed",
      cases_with_recorded_outcomes: 4,
      passed_tests: 3,
      failed_tests: 1,
      error_tests: 0,
      success_rate: 75,
      duration_ms: 100,
    }],
  };
}

describe("frontend foundation", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mockViewport(false);
    vi.mocked(getExercises).mockResolvedValue([]);
    vi.mocked(getTestSuites).mockResolvedValue([]);
    vi.mocked(getExercise).mockRejectedValue(new Error("Exercise was not requested"));
    vi.mocked(getExerciseSuites).mockResolvedValue([]);
    vi.mocked(getTestCases).mockResolvedValue([]);
    vi.mocked(createSubmission).mockResolvedValue(evaluationReport());
    vi.mocked(getEvaluation).mockResolvedValue(evaluationReport());
    vi.mocked(getEvaluationHistory).mockResolvedValue(historyPage());
    vi.mocked(getTestSuite).mockResolvedValue(suite);
    vi.mocked(getDashboardAnalytics).mockResolvedValue(dashboardData());
  });

  afterEach(() => cleanup());

  it("shows actual analytics values, case outcomes, exercise breakdown, and report links", async () => {
    vi.mocked(getExercises).mockResolvedValue([exercise]);
    renderApp();

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(await screen.findByRole("article", { name: "Total evaluations: 12" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Completed evaluations: 9" })).toBeInTheDocument();
    expect(screen.getByText("80.0%")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Most evaluated" })).toBeInTheDocument();
    expect(screen.getByText("4 runs")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Evaluation activity" })).toBeInTheDocument();
    expect(screen.getByText("3 passed")).toBeInTheDocument();
    expect(screen.getByText("1 failed")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View report for Add Two Numbers, evaluation 42" }))
      .toHaveAttribute("href", "/history/42");
    expect(getExercises).toHaveBeenCalledOnce();
    expect(getDashboardAnalytics).toHaveBeenCalledWith("7d");
  });

  it("provides daily chart values in an accessible table", async () => {
    renderApp();
    const table = await screen.findByRole("table", {
      name: "Daily evaluation and recorded test outcome counts for the last 7 UTC days",
    });
    expect(table).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "Evaluations" })).toBeInTheDocument();
    expect(within(table).getByRole("cell", { name: "2" })).toBeInTheDocument();
    expect(within(table).getByRole("cell", { name: "3" })).toBeInTheDocument();
  });

  it("announces dashboard loading politely and errors as alerts", async () => {
    vi.mocked(getDashboardAnalytics).mockRejectedValue(new Error("Backend offline"));
    renderApp();
    const alert = await screen.findByRole("alert");
    expect(alert).not.toHaveAttribute("aria-live");
    expect(alert).toHaveTextContent("Dashboard analytics could not be loaded.");

    cleanup();
    let resolveAnalytics!: (value: DashboardAnalyticsResponse) => void;
    vi.mocked(getDashboardAnalytics).mockReturnValue(new Promise((resolve) => { resolveAnalytics = resolve; }));
    renderApp();
    expect(screen.getByRole("status")).not.toHaveAttribute("aria-live");
    resolveAnalytics(dashboardData());
  });

  it("reloads dashboard data when the date range changes", async () => {
    vi.mocked(getDashboardAnalytics).mockImplementation(async (range = "7d") => dashboardData(range));
    const user = userEvent.setup();
    renderApp();
    await screen.findByRole("article", { name: "Total evaluations: 12" });
    await user.selectOptions(screen.getByRole("combobox", { name: "Dashboard activity date range" }), "30d");
    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenLastCalledWith("30d"));
    expect(await screen.findByText("Last 30 days · UTC")).toBeInTheDocument();
  });

  it("shows a genuine empty state and N/A for an unavailable pass rate", async () => {
    const empty = dashboardData();
    empty.overview.total_evaluations = 0;
    empty.overview.overall_test_pass_rate = null;
    empty.activity = empty.activity.map((day) => ({ ...day, evaluations: 0, passed_tests: 0, failed_tests: 0, error_tests: 0 }));
    empty.exercise_breakdown = [{ ...empty.exercise_breakdown[1], evaluations: 0 }];
    empty.recent_evaluations = [];
    vi.mocked(getDashboardAnalytics).mockResolvedValue(empty);
    renderApp();
    expect(await screen.findByText(/No evaluations are recorded yet/)).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Overall test pass rate: N/A" })).toBeInTheDocument();
    expect(screen.getByText("No evaluation activity in this date range.")).toBeInTheDocument();
    expect(screen.getByText(/Saved evaluation reports will appear here/)).toBeInTheDocument();
    expect(screen.getAllByText("N/A").length).toBeGreaterThan(0);
  });

  it("shows dashboard loading and API error states", async () => {
    vi.mocked(getDashboardAnalytics).mockRejectedValue(new Error("Network unavailable"));
    renderApp();
    expect(await screen.findByText("Dashboard unavailable")).toBeInTheDocument();
    expect(screen.getByText("Dashboard analytics could not be loaded.")).toBeInTheDocument();
  });

  it("keeps a clear loading state until analytics are returned", async () => {
    let finishRequest: (data: DashboardAnalyticsResponse) => void = () => undefined;
    vi.mocked(getDashboardAnalytics).mockReturnValue(
      new Promise((resolve) => { finishRequest = resolve; }),
    );
    renderApp();
    expect(screen.getByText("Loading dashboard analytics")).toBeInTheDocument();
    finishRequest(dashboardData());
    expect(await screen.findByRole("article", { name: "Total evaluations: 12" })).toBeInTheDocument();
  });

  it("navigates to exercise details and displays real official cases", async () => {
    vi.mocked(getExercises).mockResolvedValue([exercise]);
    vi.mocked(getTestSuites).mockResolvedValue([suite]);
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([suite]);
    vi.mocked(getTestCases).mockResolvedValue(cases);
    const user = userEvent.setup();
    renderApp("/exercises");

    await user.click(await screen.findByRole("link", { name: "View Add Two Numbers" }));
    expect(await screen.findByText("Official test suites")).toBeInTheDocument();
    await user.click(screen.getByText("Addition Test Suite"));
    expect((await screen.findAllByText("Expected output")).length).toBe(2);
    expect(screen.getByText("[2,3]")).toBeInTheDocument();
    expect(screen.getAllByText("5", { selector: "code" }).length).toBeGreaterThan(0);
    expect(getExerciseSuites).toHaveBeenCalledWith("addition");
    expect(getTestCases).toHaveBeenCalledWith("addition-default-v1");
  });

  it("keeps exercise cards available when the optional suite catalog fails", async () => {
    vi.mocked(getExercises).mockResolvedValue([exercise]);
    vi.mocked(getTestSuites).mockRejectedValue(new Error("Suite catalog offline"));
    renderApp("/exercises");
    expect(await screen.findByRole("link", { name: "View Add Two Numbers" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Test-suite counts are unavailable");
    expect(screen.getByText("Suite counts unavailable")).toBeInTheDocument();
    expect(screen.queryByText("0 suites")).not.toBeInTheDocument();
  });

  it.each(starterCodeCases)(
    "shows the Python editor with the $slug starter scaffold",
    async ({ slug, title, code }) => {
      vi.mocked(getExercise).mockResolvedValue(exercisesBySlug[slug]);
      vi.mocked(getExerciseSuites).mockResolvedValue([]);
      renderApp(`/exercises/${slug}`);

      expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
      const editor = await screen.findByRole("textbox", { name: "Python solution editor" });
      expect(editor).toHaveValue(code);
      expect(editor).toHaveAttribute("data-language", "python");
      expect(editor).toHaveAttribute("data-theme", "vs-dark");
      const options = JSON.parse(editor.getAttribute("data-options") ?? "{}") as {
        lineNumbers?: string;
        automaticLayout?: boolean;
        wordWrap?: string;
        tabSize?: number;
        ariaLabel?: string;
        accessibilitySupport?: string;
      };
      expect(options).toMatchObject({
        lineNumbers: "on",
        automaticLayout: true,
        wordWrap: "on",
        tabSize: 4,
        ariaLabel: "Python solution editor",
        accessibilitySupport: "on",
      });
      expect(editor).toHaveAttribute("data-editor-test-double", "true");
    },
  );

  it("keeps editor changes in page state and confirms reset to the starter", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp("/exercises/addition");

    const editor = await screen.findByRole("textbox", { name: "Python solution editor" });
    await user.clear(editor);
    await user.type(editor, "def add(a, b):\n    return a * b\n");
    expect(editor).toHaveValue("def add(a, b):\n    return a * b\n");

    const confirmReset = vi.spyOn(window, "confirm").mockReturnValue(true);
    const resetButton = screen.getByRole("button", { name: "Reset" });
    expect(resetButton).toBeEnabled();
    await user.click(resetButton);

    expect(confirmReset).toHaveBeenCalledOnce();
    expect(editor).toHaveValue(starterCodeCases[0].code);
    expect(resetButton).toBeDisabled();
  });

  it("submits the selected suite and current editor contents, showing real test results", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([
      suite,
      { ...suite, id: 2, slug: "addition-edge-v1", name: "Addition Edge Cases" },
    ]);
    vi.mocked(getTestCases).mockResolvedValue(cases);
    vi.mocked(createSubmission).mockResolvedValue(evaluationReport());
    const user = userEvent.setup();
    renderApp("/exercises/addition");

    const editor = await screen.findByRole("textbox", { name: "Python solution editor" });
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Test suite for evaluation" }),
      "addition-edge-v1",
    );
    const source = "def add(a, b):\n    return a + b\n";
    await user.clear(editor);
    await user.type(editor, source);
    await user.click(screen.getByRole("button", { name: "Run Tests" }));

    expect(createSubmission).toHaveBeenCalledWith({
      test_suite_slug: "addition-edge-v1",
      source_code: source,
    });
    expect(await screen.findByRole("region", { name: "Evaluation results" })).toBeInTheDocument();
    expect(screen.getByText("Some tests failed")).toBeInTheDocument();
    expect(screen.getAllByText("Passed").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Failed").length).toBeGreaterThan(0);
    expect(screen.getByText("1", { selector: ".evaluation-metric-passed strong" })).toBeInTheDocument();
    expect(screen.getByText("Test 1")).toBeInTheDocument();
    expect(screen.getByText("Test 2")).toBeInTheDocument();
    expect(screen.getAllByText("5", { selector: ".result-value-detail code" })).toHaveLength(2);
  });

  it("distinguishes execution errors from incorrect answers", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([suite]);
    vi.mocked(createSubmission).mockResolvedValue(evaluationReport({
      failed_tests: 0,
      error_tests: 2,
      test_results: evaluationReport().test_results.map((result) => ({
        ...result,
        actual_output: null,
        status: "runtime_error" as const,
        error_message: "The submitted function raised an exception.",
      })),
    }));
    const user = userEvent.setup();
    renderApp("/exercises/addition");
    await user.click(await screen.findByRole("button", { name: "Run Tests" }));

    expect(await screen.findByText("Evaluation completed with execution errors")).toBeInTheDocument();
    expect(screen.getAllByText("Runtime error")).toHaveLength(2);
    expect(screen.getAllByText("The submitted function raised an exception.")).toHaveLength(2);
    expect(screen.getByText("2", { selector: ".evaluation-metric-errors strong" })).toBeInTheDocument();
  });

  it("shows progress and prevents duplicate submissions while the backend evaluates", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([suite]);
    let finishSubmission!: (report: EvaluationReport) => void;
    vi.mocked(createSubmission).mockImplementation(() => new Promise((resolve) => {
      finishSubmission = resolve;
    }));
    const user = userEvent.setup();
    renderApp("/exercises/addition");

    const runButton = await screen.findByRole("button", { name: "Run Tests" });
    await user.click(runButton);
    expect(await screen.findByText(/Running your code against/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Running tests…" })).toBeDisabled();
    expect(createSubmission).toHaveBeenCalledOnce();
    finishSubmission(evaluationReport());
    expect(await screen.findByRole("region", { name: "Evaluation results" })).toBeInTheDocument();
  });

  it("handles API validation errors without losing the editor contents", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([suite]);
    vi.mocked(createSubmission).mockRejectedValue(new ApiError("source code is invalid", 422));
    const user = userEvent.setup();
    renderApp("/exercises/addition");
    const editor = await screen.findByRole("textbox", { name: "Python solution editor" });
    await user.clear(editor);
    await user.type(editor, "not python");
    await user.click(screen.getByRole("button", { name: "Run Tests" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Submission was rejected: source code is invalid");
    expect(editor).toHaveValue("not python");
    expect(screen.queryByRole("region", { name: "Evaluation results" })).not.toBeInTheDocument();
  });

  it("loads the saved terminal report when Docker is unavailable", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([suite]);
    vi.mocked(createSubmission).mockRejectedValue(
      new ApiError("Isolated execution is unavailable.", 503, 81),
    );
    const infraReport = evaluationReport({
      id: 81,
      status: "infrastructure_error",
      total_tests: 0,
      passed_tests: 0,
      failed_tests: 0,
      error_tests: 0,
      success_rate: null,
      test_results: [],
      failure_message: "Isolated execution is unavailable.",
    });
    vi.mocked(getEvaluation).mockResolvedValue(infraReport);
    const user = userEvent.setup();
    renderApp("/exercises/addition");
    await user.click(await screen.findByRole("button", { name: "Run Tests" }));

    expect(await screen.findByText("Execution service unavailable")).toBeInTheDocument();
    expect(screen.getByText(/0 cases with recorded outcomes · N\/A success/)).toBeInTheDocument();
    expect(screen.getByText(/Docker execution service was unavailable/)).toBeInTheDocument();
    expect(getEvaluation).toHaveBeenCalledWith(81);
  });

  it("allows editing and resubmitting after an evaluation", async () => {
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getExerciseSuites).mockResolvedValue([suite]);
    vi.mocked(createSubmission)
      .mockResolvedValueOnce(evaluationReport())
      .mockResolvedValueOnce(evaluationReport({
        id: 16,
        passed_tests: 2,
        failed_tests: 0,
        success_rate: 100,
        test_results: evaluationReport().test_results.map((result) => ({
          ...result,
          actual_output: result.expected_output,
          status: "passed" as const,
        })),
      }));
    const user = userEvent.setup();
    renderApp("/exercises/addition");
    const editor = await screen.findByRole("textbox", { name: "Python solution editor" });
    await user.click(screen.getByRole("button", { name: "Run Tests" }));
    expect(await screen.findByText("Some tests failed")).toBeInTheDocument();

    await user.clear(editor);
    const corrected = "def add(a, b):\n    return a + b\n";
    await user.type(editor, corrected);
    await user.click(screen.getByRole("button", { name: "Run Tests" }));

    expect(createSubmission).toHaveBeenCalledTimes(2);
    expect(createSubmission).toHaveBeenLastCalledWith({
      test_suite_slug: "addition-default-v1",
      source_code: corrected,
    });
    expect(await screen.findByText("All tests passed")).toBeInTheDocument();
    expect(screen.getByText(/Evaluation report · #16/)).toBeInTheDocument();
  });

  it("shows a helpful state when an exercise has no starter scaffold", () => {
    render(
      <ExerciseEditorPanel
        starterCode={undefined}
        value=""
        onChange={vi.fn()}
        suites={[]}
        selectedSuiteSlug=""
        onSuiteChange={vi.fn()}
        onRun={vi.fn()}
        isRunning={false}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Starter code unavailable");
    expect(screen.queryByRole("textbox", { name: "Python solution editor" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reset" })).not.toBeInTheDocument();
  });

  it("handles a new catalog slug without starter code on the detail page", async () => {
    vi.mocked(getExercise).mockResolvedValue({
      ...exercise,
      slug: "new-exercise",
      title: "New Exercise",
    });
    vi.mocked(getExerciseSuites).mockResolvedValue([]);
    renderApp("/exercises/new-exercise");

    expect(await screen.findByRole("heading", { name: "New Exercise" })).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent("Starter code unavailable");
  });

  it("renders saved evaluations, supports exercise filtering and pagination", async () => {
    vi.mocked(getExercises).mockResolvedValue([exercise, exercisesBySlug.division]);
    vi.mocked(getEvaluationHistory)
      .mockResolvedValueOnce(historyPage([historyItem], 25, 0))
      .mockResolvedValueOnce(historyPage([historyItem], 25, 0))
      .mockResolvedValueOnce(historyPage([{ ...historyItem, id: 16 }], 25, 20));
    const user = userEvent.setup();
    renderApp("/history");

    expect((await screen.findAllByText("Add Two Numbers")).length).toBeGreaterThan(0);
    expect(screen.getByText("Addition Test Suite")).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("3 passed")).toBeInTheDocument();
    expect(screen.getByText("1 failed")).toBeInTheDocument();
    expect(screen.getByText("4 recorded")).toBeInTheDocument();
    expect(screen.getByText("75.0%")).toBeInTheDocument();
    const submittedAt = document.querySelector(".history-table time");
    expect(submittedAt).toHaveAttribute("datetime", historyItem.created_at);
    expect(submittedAt?.textContent?.trim()).not.toBe("");
    expect(screen.getByRole("link", { name: /View report for Add Two Numbers/ })).toHaveAttribute("href", "/history/15");
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("table").parentElement).toHaveClass("history-table-wrap");

    await user.selectOptions(screen.getByRole("combobox", { name: "Filter by exercise" }), "addition");
    await waitFor(() => expect(getEvaluationHistory).toHaveBeenLastCalledWith(20, 0, "addition"));
    await user.click(screen.getByRole("button", { name: /Next/ }));
    await waitFor(() => expect(getEvaluationHistory).toHaveBeenLastCalledWith(20, 20, "addition"));
    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();
  });

  it("shows history loading, empty, and API error states", async () => {
    let resolveHistory!: (page: EvaluationHistoryPage) => void;
    vi.mocked(getEvaluationHistory).mockImplementation(() => new Promise((resolve) => {
      resolveHistory = resolve;
    }));
    renderApp("/history");
    expect(screen.getByText("Loading evaluation history")).toBeInTheDocument();
    resolveHistory(historyPage());
    expect(await screen.findByText("No evaluations yet")).toBeInTheDocument();
    expect(screen.getByText("Evaluation attempts will appear here after you run tests from an exercise.")).toBeInTheDocument();
    expect(screen.queryByText(/Completed evaluation attempts/)).not.toBeInTheDocument();

    cleanup();
    vi.mocked(getEvaluationHistory).mockRejectedValue(new ApiError("History service unavailable", 503));
    renderApp("/history");
    expect(await screen.findByText("History unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("History service unavailable");
  });

  it("keeps saved history visible when optional exercise filter data fails", async () => {
    vi.mocked(getExercises).mockRejectedValue(new Error("Catalog offline"));
    vi.mocked(getEvaluationHistory).mockResolvedValue(historyPage([historyItem]));
    renderApp("/history");
    expect(await screen.findByText("Addition Test Suite")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("filtering is disabled");
    expect(screen.getByRole("combobox", { name: "Filter by exercise" })).toBeDisabled();
  });

  it("opens an evaluation report from history and handles an unknown ID", async () => {
    vi.mocked(getEvaluationHistory).mockResolvedValue(historyPage([historyItem]));
    vi.mocked(getEvaluation).mockResolvedValue(evaluationReport());
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getTestSuite).mockResolvedValue(suite);
    const user = userEvent.setup();
    renderApp("/history");

    await user.click(await screen.findByRole("link", { name: /View report for Add Two Numbers/ }));
    expect(await screen.findByRole("heading", { name: "Add Two Numbers" })).toBeInTheDocument();
    expect(screen.getByText("Some tests failed")).toBeInTheDocument();
    expect(document.querySelector(".evaluation-card .eyebrow")).toHaveTextContent("Evaluation report · #15");
    expect(getEvaluation).toHaveBeenCalledWith(15);

    cleanup();
    vi.mocked(getEvaluation).mockRejectedValue(new ApiError("Evaluation not found", 404));
    renderApp("/history/999");
    expect(await screen.findByText("Report unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("could not be found");
  });

  it("shows whole-run timeouts as unavailable without invented case outcomes", () => {
    render(
      <EvaluationResultPanel
        report={evaluationReport({
          status: "timed_out",
          total_tests: 0,
          passed_tests: 0,
          failed_tests: 0,
          error_tests: 0,
          success_rate: null,
          test_results: [],
          failure_message: "The full evaluation exceeded its time limit.",
        })}
      />,
    );
    expect(screen.getByRole("heading", { name: "Evaluation timed out" })).toBeInTheDocument();
    expect(screen.getByText("Whole evaluation timed out")).toBeInTheDocument();
    expect(screen.getByText("0 cases with recorded outcomes · N/A success")).toBeInTheDocument();
    expect(screen.getByText("No individual test outcomes were recorded for this evaluation.")).toBeInTheDocument();
    expect(screen.queryByText(/Test [0-9]+/)).not.toBeInTheDocument();
  });

  it("keeps the whole-run timeout heading on a historical evaluation report", async () => {
    vi.mocked(getEvaluation).mockResolvedValue(evaluationReport({
      status: "timed_out",
      total_tests: 0,
      passed_tests: 0,
      failed_tests: 0,
      error_tests: 0,
      success_rate: null,
      test_results: [],
      failure_message: "The full evaluation exceeded its time limit.",
    }));
    vi.mocked(getExercise).mockResolvedValue(exercise);
    vi.mocked(getTestSuite).mockResolvedValue(suite);
    renderApp("/history/15");
    expect(await screen.findByRole("heading", { name: "Evaluation timed out" })).toBeInTheDocument();
    expect(screen.getByText("Whole evaluation timed out")).toBeInTheDocument();
    expect(screen.getByText(/N\/A success/)).toBeInTheDocument();
  });

  it("labels dashboard timeouts as run-level errors with unavailable rates", async () => {
    const data = dashboardData();
    data.recent_evaluations = [{
      ...data.recent_evaluations[0],
      status: "timed_out",
      cases_with_recorded_outcomes: 0,
      passed_tests: 0,
      failed_tests: 0,
      error_tests: 0,
      success_rate: null,
    }];
    vi.mocked(getDashboardAnalytics).mockResolvedValue(data);
    renderApp("/");
    expect(await screen.findByText("Whole evaluation timed out")).toBeInTheDocument();
    expect(screen.getAllByText("N/A").length).toBeGreaterThan(0);
    expect(screen.getByText("0 cases with recorded outcomes")).toBeInTheDocument();
  });

  it("shows unavailable history rates as N/A", async () => {
    vi.mocked(getExercises).mockResolvedValue([exercise]);
    vi.mocked(getEvaluationHistory).mockResolvedValue(historyPage([{
      ...historyItem,
      status: "infrastructure_error",
      total_tests: 0,
      passed_tests: 0,
      failed_tests: 0,
      success_rate: null,
    }]));
    renderApp("/history");
    expect(await screen.findByText("Infrastructure error")).toBeInTheDocument();
    expect(screen.getByText("N/A")).toBeInTheDocument();
  });

  it("keeps a saved report visible if optional exercise or suite labels cannot load", async () => {
    vi.mocked(getEvaluation).mockResolvedValue(evaluationReport());
    vi.mocked(getExercise).mockRejectedValue(new Error("Catalog unavailable"));
    vi.mocked(getTestSuite).mockRejectedValue(new Error("Suite unavailable"));
    renderApp("/history/15");
    expect(await screen.findByRole("heading", { name: "addition" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("some exercise or suite details could not be loaded");
    expect(screen.getByText("Some tests failed")).toBeInTheDocument();
  });

  it("labels running and interrupted evaluations without presenting them as outcomes", async () => {
    vi.mocked(getEvaluationHistory).mockResolvedValue(historyPage([
      {
        ...historyItem,
        id: 17,
        status: "running",
        total_tests: 0,
        passed_tests: 0,
        failed_tests: 0,
        success_rate: null,
      },
      {
        ...historyItem,
        id: 18,
        status: "interrupted",
        total_tests: 0,
        passed_tests: 0,
        failed_tests: 0,
        success_rate: null,
      },
    ]));
    renderApp("/history");
    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(screen.getByText("Interrupted")).toBeInTheDocument();
    expect(screen.getAllByText("N/A")).toHaveLength(2);

    cleanup();
    render(
      <EvaluationResultPanel
        report={evaluationReport({
          status: "running",
          total_tests: 0,
          passed_tests: 0,
          failed_tests: 0,
          error_tests: 0,
          success_rate: null,
          test_results: [],
        })}
      />,
    );
    expect(screen.getByRole("heading", { name: "Evaluation in progress" })).toBeInTheDocument();
    expect(screen.getByText(/N\/A success/)).toBeInTheDocument();
    expect(screen.getByText("No individual test outcomes were recorded for this evaluation.")).toBeInTheDocument();

    cleanup();
    render(
      <EvaluationResultPanel
        report={evaluationReport({
          status: "interrupted",
          total_tests: 0,
          passed_tests: 0,
          failed_tests: 0,
          error_tests: 0,
          success_rate: null,
          failure_message: "Execution ended before an evaluation report was saved.",
          test_results: [],
        })}
      />
    );
    expect(screen.getByRole("heading", { name: "Evaluation interrupted" })).toBeInTheDocument();
    expect(screen.getByText(/N\/A success/)).toBeInTheDocument();
  });

  it("treats malformed history detail identifiers as invalid", async () => {
    renderApp("/history/not-an-id");
    expect(await screen.findByText("This evaluation ID is invalid.")).toBeInTheDocument();
    expect(getEvaluation).not.toHaveBeenCalled();
  });

  it("supports accessible mobile navigation disclosure, Escape, and focus restoration", async () => {
    mockViewport(true);
    const user = userEvent.setup();
    renderApp();
    const trigger = screen.getByRole("button", { name: "Open navigation" });
    const sidebar = document.getElementById("app-sidebar");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveAttribute("aria-controls", "app-sidebar");
    expect(sidebar).toHaveAttribute("aria-hidden", "true");
    expect(sidebar).toHaveAttribute("inert");

    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(sidebar).toHaveAttribute("aria-hidden", "false");
    expect(sidebar).toHaveAttribute("aria-modal", "true");
    expect(document.querySelector(".main-column")).toHaveAttribute("inert");
    expect(await screen.findByRole("link", { name: /Dashboard/ })).toHaveFocus();
    await user.keyboard("{Shift>}{Tab}{/Shift}");
    expect(screen.getByRole("button", { name: "Close menu" })).toHaveFocus();
    await user.keyboard("{Tab}");
    expect(screen.getByRole("link", { name: /Dashboard/ })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
    expect(sidebar).toHaveAttribute("inert");
    expect(document.querySelector(".main-column")).not.toHaveAttribute("inert");

    await user.click(trigger);
    await user.click(screen.getByRole("link", { name: /Exercises/ }));
    expect(await screen.findByRole("heading", { name: "Exercises" })).toBeInTheDocument();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
  });

  it("preserves desktop sidebar navigation and responds to viewport changes", async () => {
    const resize = mockViewport(false);
    const user = userEvent.setup();
    renderApp();
    const trigger = screen.getByRole("button", { name: "Open navigation" });
    const sidebar = document.getElementById("app-sidebar");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(sidebar).toHaveAttribute("aria-hidden", "false");
    expect(sidebar).not.toHaveAttribute("inert");
    expect(screen.getByRole("link", { name: /Exercises/ })).toBeInTheDocument();
    resize(true);
    await waitFor(() => expect(sidebar).toHaveAttribute("inert"));
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    await user.keyboard("{Escape}");
    resize(false);
    expect(await screen.findByRole("link", { name: /Dashboard/ })).toHaveFocus();
  });

  it("navigates to the read-only About page and redirects the old settings route", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("link", { name: /About/ }));
    expect(await screen.findByRole("heading", { name: "Python Code Evaluator" })).toBeInTheDocument();
    expect(screen.getByText("Built for local, single-user practice")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View the project on GitHub/ })).toHaveAttribute(
      "href", "https://github.com/samansmd94/python-code-evaluator",
    );

    cleanup();
    renderApp("/settings");
    expect(await screen.findByRole("heading", { name: "Python Code Evaluator" })).toBeInTheDocument();
  });

  it("shows a helpful API error state", async () => {
    vi.mocked(getDashboardAnalytics).mockRejectedValue(new Error("Backend offline"));
    renderApp();
    expect(await screen.findByText("Dashboard unavailable")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
  });
});
