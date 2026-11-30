import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Braces, Check, ChevronDown, FlaskConical } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import {
  ApiError,
  createSubmission,
  getEvaluation,
  getExercise,
  getExerciseSuites,
  getTestCases,
} from "../api/client";
import { DifficultyBadge } from "../components/DifficultyBadge";
import { ExerciseEditorPanel } from "../components/ExerciseEditorPanel";
import { EvaluationResultPanel } from "../components/EvaluationResultPanel";
import { StatePanel } from "../components/StatePanel";
import { getStarterCode } from "../config/starterCode";
import type { EvaluationReport, Exercise, ExerciseSuiteDetails, TestSuite } from "../types/api";

interface ExerciseDetailData {
  exercise: Exercise;
  suites: ExerciseSuiteDetails[];
}

export function ExerciseDetailPage() {
  const { slug = "" } = useParams();
  const [data, setData] = useState<ExerciseDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editorValue, setEditorValue] = useState("");
  const [selectedSuiteSlug, setSelectedSuiteSlug] = useState("");
  const [isRunning, setIsRunning] = useState(false);
  const [evaluation, setEvaluation] = useState<EvaluationReport | null>(null);
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const [evaluationNotice, setEvaluationNotice] = useState<string | undefined>();
  const submissionInFlight = useRef(false);

  useEffect(() => {
    let active = true;
    setData(null);
    setError(null);
    setEditorValue(getStarterCode(slug) ?? "");
    setSelectedSuiteSlug("");
    setEvaluation(null);
    setSubmissionError(null);
    setEvaluationNotice(undefined);

    async function load() {
      try {
        const [exercise, suites] = await Promise.all([
          getExercise(slug),
          getExerciseSuites(slug),
        ]);
        const detailedSuites = await Promise.all(
          suites.map(async (suite: TestSuite) => ({
            ...suite,
            cases: await getTestCases(suite.slug),
          })),
        );
        if (active) {
          setData({ exercise, suites: detailedSuites });
          setSelectedSuiteSlug(detailedSuites[0]?.slug ?? "");
        }
      } catch (cause: unknown) {
        if (!active) return;
        setError(
          cause instanceof ApiError
            ? cause.message
            : "Exercise details could not be loaded.",
        );
      }
    }

    void load();
    return () => {
      active = false;
    };
  }, [slug]);

  async function runEvaluation() {
    if (submissionInFlight.current || !data || !selectedSuiteSlug) return;
    submissionInFlight.current = true;
    setIsRunning(true);
    setSubmissionError(null);
    setEvaluationNotice(undefined);
    try {
      const report = await createSubmission({
        test_suite_slug: selectedSuiteSlug,
        source_code: editorValue,
      });
      setEvaluation(report);
    } catch (cause: unknown) {
      if (cause instanceof ApiError && cause.status === 503 && cause.evaluationId) {
        try {
          const savedReport = await getEvaluation(cause.evaluationId);
          setEvaluation(savedReport);
          setEvaluationNotice("The Docker execution service was unavailable. This failed attempt was saved safely.");
        } catch {
          setSubmissionError("The isolated execution service is unavailable. Your code was not run; please try again later.");
        }
      } else if (cause instanceof ApiError) {
        setSubmissionError(
          cause.status === 422
            ? `Submission was rejected: ${cause.message}`
            : cause.status === 404
              ? "The selected official test suite is no longer available. Reload the exercise and try again."
              : cause.message,
        );
      } else {
        setSubmissionError("Evaluation could not be completed. Please try again.");
      }
    } finally {
      submissionInFlight.current = false;
      setIsRunning(false);
    }
  }

  if (error) {
    return (
      <>
        <Link to="/exercises" className="back-link">
          <ArrowLeft size={16} /> Back to exercises
        </Link>
        <StatePanel kind="error" title="Exercise unavailable" message={error} />
      </>
    );
  }

  if (!data) {
    return (
      <StatePanel
        kind="loading"
        title="Loading exercise"
        message="Loading the exercise definition and official test cases."
      />
    );
  }

  return (
    <>
      <Link to="/exercises" className="back-link">
        <ArrowLeft size={16} /> Back to exercises
      </Link>
      <section className="detail-hero surface-card">
        <div className="detail-title-row">
          <span className="exercise-symbol exercise-symbol-large">
            {data.exercise.function_name.slice(0, 1).toUpperCase()}
          </span>
          <div className="min-w-0">
            <div className="detail-badges">
              <DifficultyBadge difficulty={data.exercise.difficulty} />
              <span className="catalog-label">Official exercise</span>
            </div>
            <h1>{data.exercise.title}</h1>
          </div>
        </div>
        <p className="detail-description">{data.exercise.description}</p>
        <div className="detail-signature">
          <Braces size={17} />
          <span>Required signature</span>
          <code>{data.exercise.function_signature}</code>
        </div>
        <div className="detail-summary-strip">
          <div>
            <strong>{data.suites.length}</strong>
            <span>{data.suites.length === 1 ? "Test suite" : "Test suites"}</span>
          </div>
          <div>
            <strong>
              {data.suites.reduce((total, suite) => total + suite.case_count, 0)}
            </strong>
            <span>Official cases</span>
          </div>
          <div>
            <strong>{data.exercise.examples.length}</strong>
            <span>{data.exercise.examples.length === 1 ? "Example" : "Examples"}</span>
          </div>
        </div>
      </section>

      <div className="exercise-workspace-grid">
        <section className="surface-card detail-section">
          <div className="section-heading">
            <span className="section-icon"><Check size={18} /></span>
            <div>
              <p className="eyebrow">Exercise guide</p>
              <h2>Requirements</h2>
            </div>
          </div>
          {data.exercise.requirements.length ? (
            <ul className="requirement-list">
              {data.exercise.requirements.map((requirement) => (
                <li key={requirement}>
                  <Check size={15} />
                  <span>{requirement}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted-copy">No requirements have been provided.</p>
          )}

          <div className="subsection-divider" />
          <h3 className="subsection-title">Examples</h3>
          {data.exercise.examples.length ? (
            <div className="example-list">
              {data.exercise.examples.map((example, index) => (
                <div className="example-row" key={`${index}-${JSON.stringify(example.input)}`}>
                  <span>Example {index + 1}</span>
                  <code>{data.exercise.function_name}({formatValue(example.input)})</code>
                  <ArrowLeft className="example-arrow" size={15} />
                  <code className="example-output">{formatValue(example.output)}</code>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted-copy">No examples have been provided.</p>
          )}
        </section>

        <ExerciseEditorPanel
          starterCode={getStarterCode(data.exercise.slug)}
          value={editorValue}
          onChange={setEditorValue}
          suites={data.suites}
          selectedSuiteSlug={selectedSuiteSlug}
          onSuiteChange={setSelectedSuiteSlug}
          onRun={() => void runEvaluation()}
          isRunning={isRunning}
        />
      </div>

      {submissionError ? (
        <section className="evaluation-api-error" role="alert">
          <strong>Could not evaluate this submission</strong>
          <span>{submissionError}</span>
        </section>
      ) : null}
      {isRunning ? (
        <div className="evaluation-loading" role="status">
          <span className="evaluation-spinner" />
          <span>Running your code against the selected official suite…</span>
        </div>
      ) : null}
      {evaluation ? (
        <EvaluationResultPanel report={evaluation} notice={evaluationNotice} />
      ) : null}

      <section className="surface-card detail-section suite-section exercise-suites">
        <div className="section-heading">
          <span className="section-icon section-icon-purple">
            <FlaskConical size={18} />
          </span>
          <div>
            <p className="eyebrow">Read-only catalog</p>
            <h2>Official test suites</h2>
          </div>
        </div>
        {data.suites.length === 0 ? (
          <p className="muted-copy">No test suites are available for this exercise.</p>
        ) : (
          <div className="suite-list">
            {data.suites.map((suite) => (
              <details className="suite-details" key={suite.id}>
                <summary>
                  <span className="suite-summary-icon">
                    <FlaskConical size={16} />
                  </span>
                  <span className="suite-summary-copy">
                    <strong>{suite.name}</strong>
                    <small>
                      {suite.case_count} official cases · Version {suite.version}
                    </small>
                  </span>
                  <ChevronDown size={17} className="suite-chevron" />
                </summary>
                <div className="suite-details-body">
                  <p>{suite.description}</p>
                  {suite.cases.map((testCase) => (
                    <div className="test-case-row" key={testCase.id}>
                      <span className="test-case-number">
                        {testCase.case_number}
                      </span>
                      <div>
                        <span className="test-case-label">Input</span>
                        <code>{formatValue(testCase.input_data)}</code>
                      </div>
                      <div>
                        <span className="test-case-label">Expected output</span>
                        <code>{formatValue(testCase.expected_output)}</code>
                      </div>
                    </div>
                  ))}
                </div>
              </details>
            ))}
          </div>
        )}
      </section>
    </>
  );
}

function formatValue(value: unknown): string {
  return JSON.stringify(value) ?? "undefined";
}
