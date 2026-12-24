import type {
  EvaluationReport,
  EvaluationHistoryPage,
  DashboardAnalyticsResponse,
  DashboardRange,
  CustomSourceInspection,
  CustomTestSuite,
  CustomEvaluationReport,
  Exercise,
  SubmissionCreate,
  TestCase,
  TestSuite,
  KindFilter,
  UnifiedDashboard,
  UnifiedHistoryFilters,
  UnifiedHistoryPage,
} from "../types/api";

const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim();
const apiBase = (configuredBase || "/api").replace(/\/$/, "");

// Share only concurrent reads. Remounts in development Strict Mode can overlap.
const pendingReads = new Map<string, Promise<unknown>>();

function sharedRead<T>(path: string): Promise<T> {
  const pending = pendingReads.get(path);
  if (pending) return pending as Promise<T>;
  const request = getJson<T>(path);
  pendingReads.set(path, request);
  const clear = () => { if (pendingReads.get(path) === request) pendingReads.delete(path); };
  void request.then(clear, clear);
  return request;
}

export class ApiError extends Error {
  readonly status: number;
  readonly evaluationId?: number;
  readonly code?: string;

  constructor(message: string, status: number, evaluationId?: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.evaluationId = evaluationId;
    this.code = code;
  }
}

async function getJson<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      headers: { Accept: "application/json" },
    });
  } catch {
    throw new ApiError("Could not reach the backend. Check that it is running.", 0);
  }

  if (!response.ok) {
    const error = await readError(response);
    throw new ApiError(error.message, response.status, error.evaluationId, error.code);
  }
  return (await response.json()) as T;
}

async function readError(
  response: Response,
): Promise<{ message: string; evaluationId?: number; code?: string }> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") return { message: detail };
      if (
        typeof detail === "object" &&
        detail !== null &&
        "message" in detail &&
        typeof (detail as { message: unknown }).message === "string"
      ) {
        const structured = detail as { message: string; evaluation_id?: unknown; code?: unknown };
        return {
          message: structured.message,
          evaluationId:
            typeof structured.evaluation_id === "number"
              ? structured.evaluation_id
              : undefined,
          code: typeof structured.code === "string" ? structured.code : undefined,
        };
      }
      if (Array.isArray(detail)) {
        const messages = detail.flatMap((item: unknown) => {
          if (
            typeof item === "object" &&
            item !== null &&
            "msg" in item &&
            typeof (item as { msg: unknown }).msg === "string"
          ) {
            return [(item as { msg: string }).msg];
          }
          return [];
        });
        if (messages.length) return { message: messages.join(" ") };
      }
    }
  } catch {
    // Use the status-based fallback for empty or non-JSON error responses.
  }
  return { message: `The backend returned an error (${response.status}).` };
}

export function inspectCustomSource(payload: {
  source_code: string;
  original_filename?: string | null;
}): Promise<CustomSourceInspection> {
  return postJson<CustomSourceInspection>("/custom-evaluations/inspect", payload);
}

export function validateCustomTestSuite(
  rawDocument: string,
  suiteName?: string,
  functionName?: string,
): Promise<CustomTestSuite> {
  const query = new URLSearchParams();
  if (suiteName) query.set("suite_name", suiteName);
  if (functionName) query.set("function_name", functionName);
  const suffix = query.size ? `?${query.toString()}` : "";
  return postText<CustomTestSuite>(
    `/custom-evaluations/test-suites/validate${suffix}`,
    rawDocument,
  );
}

export function getCustomEvaluation(evaluationId: number): Promise<CustomEvaluationReport> {
  return getJson<CustomEvaluationReport>(`/custom-evaluations/${evaluationId}`);
}

export function getUnifiedHistory(filters: UnifiedHistoryFilters): Promise<UnifiedHistoryPage> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  return getJson<UnifiedHistoryPage>(`/evaluation-history?${query.toString()}`);
}

export function getUnifiedDashboard(range: DashboardRange, kind: KindFilter): Promise<UnifiedDashboard> {
  const query = new URLSearchParams({ range, kind });
  return sharedRead<UnifiedDashboard>(`/analytics/unified-dashboard?${query.toString()}`);
}

export function getExercises(): Promise<Exercise[]> {
  return sharedRead<Exercise[]>("/exercises");
}

export function getExercise(slug: string): Promise<Exercise> {
  return getJson<Exercise>(`/exercises/${encodeURIComponent(slug)}`);
}

export function getTestSuites(exerciseSlug?: string): Promise<TestSuite[]> {
  const query = exerciseSlug
    ? `?exercise_slug=${encodeURIComponent(exerciseSlug)}`
    : "";
  return getJson<TestSuite[]>(`/test-suites${query}`);
}

export function getExerciseSuites(slug: string): Promise<TestSuite[]> {
  return getJson<TestSuite[]>(
    `/exercises/${encodeURIComponent(slug)}/test-suites`,
  );
}

export function getTestCases(suiteSlug: string): Promise<TestCase[]> {
  return getJson<TestCase[]>(
    `/test-suites/${encodeURIComponent(suiteSlug)}/test-cases`,
  );
}

export function createSubmission(
  submission: SubmissionCreate,
): Promise<EvaluationReport> {
  return postJson<EvaluationReport>("/submissions", submission);
}

export function getEvaluation(evaluationId: number): Promise<EvaluationReport> {
  return getJson<EvaluationReport>(`/evaluations/${evaluationId}`);
}

export function getEvaluationHistory(
  limit = 20,
  offset = 0,
  exerciseSlug?: string,
): Promise<EvaluationHistoryPage> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (exerciseSlug) query.set("exercise_slug", exerciseSlug);
  return getJson<EvaluationHistoryPage>(`/evaluations?${query.toString()}`);
}

export function getDashboardAnalytics(
  dateRange: DashboardRange = "7d",
): Promise<DashboardAnalyticsResponse> {
  return getJson<DashboardAnalyticsResponse>(
    `/analytics/dashboard?range=${encodeURIComponent(dateRange)}`,
  );
}

export function getTestSuite(suiteSlug: string): Promise<TestSuite> {
  return getJson<TestSuite>(`/test-suites/${encodeURIComponent(suiteSlug)}`);
}

async function postJson<T>(path: string, payload: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new ApiError("Could not reach the backend. Check that it is running.", 0);
  }

  if (!response.ok) {
    const error = await readError(response);
    throw new ApiError(error.message, response.status, error.evaluationId, error.code);
  }
  return (await response.json()) as T;
}

async function postText<T>(path: string, body: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body,
    });
  } catch {
    throw new ApiError("Could not reach the backend. Check that it is running.", 0);
  }
  if (!response.ok) {
    const error = await readError(response);
    throw new ApiError(error.message, response.status, error.evaluationId, error.code);
  }
  return (await response.json()) as T;
}
