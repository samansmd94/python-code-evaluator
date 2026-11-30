import type {
  EvaluationReport,
  EvaluationHistoryPage,
  DashboardAnalyticsResponse,
  DashboardRange,
  Exercise,
  SubmissionCreate,
  TestCase,
  TestSuite,
} from "../types/api";

const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim();
const apiBase = (configuredBase || "/api").replace(/\/$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly evaluationId?: number;

  constructor(message: string, status: number, evaluationId?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.evaluationId = evaluationId;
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
    throw new ApiError(error.message, response.status, error.evaluationId);
  }
  return (await response.json()) as T;
}

async function readError(
  response: Response,
): Promise<{ message: string; evaluationId?: number }> {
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
        const structured = detail as { message: string; evaluation_id?: unknown };
        return {
          message: structured.message,
          evaluationId:
            typeof structured.evaluation_id === "number"
              ? structured.evaluation_id
              : undefined,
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

export function getExercises(): Promise<Exercise[]> {
  return getJson<Exercise[]>("/exercises");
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
    throw new ApiError(error.message, response.status, error.evaluationId);
  }
  return (await response.json()) as T;
}
