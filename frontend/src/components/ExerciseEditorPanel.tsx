import { Code2, Play, RotateCcw } from "lucide-react";
import { PythonCodeEditor } from "./PythonCodeEditor";
import type { TestSuite } from "../types/api";

interface ExerciseEditorPanelProps {
  starterCode: string | undefined;
  value: string;
  onChange: (value: string) => void;
  suites: TestSuite[];
  selectedSuiteSlug: string;
  onSuiteChange: (slug: string) => void;
  onRun: () => void;
  isRunning: boolean;
}

/** Editor panel with exercise-neutral starter and reset behavior. */
export function ExerciseEditorPanel({
  starterCode,
  value,
  onChange,
  suites,
  selectedSuiteSlug,
  onSuiteChange,
  onRun,
  isRunning,
}: ExerciseEditorPanelProps) {
  const canReset = starterCode !== undefined && value !== starterCode;

  function resetToStarter() {
    if (
      starterCode !== undefined &&
      window.confirm("Reset your edits and restore the original starter code?")
    ) {
      onChange(starterCode);
    }
  }

  return (
    <section className="surface-card editor-card" aria-label="Exercise code editor">
      <header className="editor-toolbar">
        <div className="editor-heading">
          <span className="editor-heading-icon"><Code2 size={17} /></span>
          <div>
            <p className="eyebrow">Workspace</p>
            <h2>Solution editor</h2>
          </div>
        </div>
        <div className="editor-controls">
          <span className="editor-language">Python</span>
          {starterCode !== undefined && suites.length > 1 ? (
            <label className="suite-select-label">
              <span>Test suite</span>
              <select
                aria-label="Test suite for evaluation"
                value={selectedSuiteSlug}
                onChange={(event) => onSuiteChange(event.currentTarget.value)}
                disabled={isRunning}
              >
                {suites.map((suite) => (
                  <option key={suite.slug} value={suite.slug}>{suite.name}</option>
                ))}
              </select>
            </label>
          ) : null}
          {starterCode !== undefined ? (
            <button
              className="editor-reset-button"
              type="button"
              onClick={resetToStarter}
              disabled={!canReset}
            >
              <RotateCcw size={14} />
              Reset
            </button>
          ) : null}
        </div>
      </header>

      {starterCode === undefined ? (
        <div className="editor-unavailable" role="alert">
          <strong>Starter code unavailable</strong>
          <span>
            No starter scaffold is configured for this exercise yet. The exercise
            details remain available above.
          </span>
        </div>
      ) : (
        <PythonCodeEditor value={value} onChange={onChange} />
      )}

      <footer className="editor-footer">
        <span>Starter scaffold · Python 3 · Changes stay in this page</span>
        <button
          className="button-primary editor-run-button"
          type="button"
          onClick={onRun}
          disabled={isRunning || starterCode === undefined || suites.length === 0}
        >
          <Play size={15} />
          {isRunning ? "Running tests…" : "Run Tests"}
        </button>
      </footer>
    </section>
  );
}
