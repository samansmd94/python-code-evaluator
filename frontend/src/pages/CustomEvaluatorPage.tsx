import { useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Copy,
  Download,
  FileJson2,
  FileUp,
  Plus,
  Trash2,
} from "lucide-react";
import { ApiError, getCustomEvaluation, inspectCustomSource, validateCustomTestSuite } from "../api/client";
import { CustomEvaluationReportPanel } from "../components/CustomEvaluationReportPanel";
import { PageHeader } from "../components/PageHeader";
import { PythonCodeEditor } from "../components/PythonCodeEditor";
import type {
  CustomEvaluationReport,
  CustomSourceInspection,
  CustomTestCase,
  CustomTestSuite,
} from "../types/api";

const MAX_SOURCE_BYTES = 32 * 1024;
const MAX_IMPORT_BYTES = 256 * 1024;
const INITIAL_SOURCE = "def multiply(a, b):\n    return a * b\n";

interface CaseDraft {
  key: number;
  name: string;
  argsText: string;
  kwargsText: string;
  expectedText: string;
}

function newCase(key: number, name = "New test case"): CaseDraft {
  return { key, name, argsText: "[]", kwargsText: "{}", expectedText: "" };
}

function draftsFromCases(cases: CustomTestCase[], nextKey: () => number): CaseDraft[] {
  return cases.map((item) => ({
    key: nextKey(),
    name: item.name,
    argsText: JSON.stringify(item.args, null, 2),
    kwargsText: JSON.stringify(item.kwargs, null, 2),
    expectedText: JSON.stringify(item.expected, null, 2),
  }));
}

function parseDrafts(drafts: CaseDraft[]): CustomTestCase[] {
  if (drafts.length < 1 || drafts.length > 50) {
    throw new Error("Add between 1 and 50 test cases.");
  }
  return drafts.map((draft, index) => {
    const number = index + 1;
    const name = draft.name.trim();
    if (!name) throw new Error(`Test ${number}: enter a case name.`);
    if (name.length > 100) throw new Error(`Test ${number}: case names are limited to 100 characters.`);
    let args: unknown;
    let kwargs: unknown;
    let expected: unknown;
    try { args = JSON.parse(draft.argsText); } catch { throw new Error(`Test ${number}: positional arguments must be valid JSON.`); }
    if (!Array.isArray(args)) throw new Error(`Test ${number}: positional arguments must be a JSON array.`);
    try { kwargs = JSON.parse(draft.kwargsText); } catch { throw new Error(`Test ${number}: keyword arguments must be valid JSON.`); }
    if (kwargs === null || typeof kwargs !== "object" || Array.isArray(kwargs)) {
      throw new Error(`Test ${number}: keyword arguments must be a JSON object.`);
    }
    if (!draft.expectedText.trim()) throw new Error(`Test ${number}: enter an expected JSON value; use null for JSON null.`);
    try { expected = JSON.parse(draft.expectedText); } catch { throw new Error(`Test ${number}: expected output must be valid JSON.`); }
    return { name, args, kwargs: kwargs as Record<string, unknown>, expected };
  });
}

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : fallback;
}

function formatBytes(bytes: number): string {
  return `${(bytes / 1024).toFixed(bytes % 1024 === 0 ? 0 : 1)} KiB`;
}

export function CustomEvaluatorPage() {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const importInputRef = useRef<HTMLInputElement>(null);
  const requestGeneration = useRef(0);
  const caseKey = useRef(2);
  const nextCaseKey = () => ++caseKey.current;

  const [source, setSource] = useState(INITIAL_SOURCE);
  const [filename, setFilename] = useState<string | null>(null);
  const [suiteName, setSuiteName] = useState("My custom evaluation");
  const [selectedFunction, setSelectedFunction] = useState("");
  const [comparisonMode, setComparisonMode] = useState<"exact" | "tolerance">("exact");
  const [toleranceText, setToleranceText] = useState("0.01");
  const [cases, setCases] = useState<CaseDraft[]>([
    { key: 1, name: "Basic multiplication", argsText: "[3, 4]", kwargsText: "{}", expectedText: "12" },
    newCase(2, "Zero input"),
  ].map((item, index) => index === 1 ? { ...item, argsText: "[0, 5]", expectedText: "0" } : item));
  const [suiteDirty, setSuiteDirty] = useState(false);
  const [inspection, setInspection] = useState<CustomSourceInspection | null>(null);
  const [inspectionBusy, setInspectionBusy] = useState(false);
  const [inspectionError, setInspectionError] = useState<string | null>(null);
  const [validatedSuite, setValidatedSuite] = useState<CustomTestSuite | null>(null);
  const [validationMessage, setValidationMessage] = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [importBusy, setImportBusy] = useState(false);
  const [reportId, setReportId] = useState("");
  const [report, setReport] = useState<CustomEvaluationReport | null>(null);
  const [reportBusy, setReportBusy] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);

  const sourceBytes = useMemo(() => new TextEncoder().encode(source).length, [source]);
  const sourceOverLimit = sourceBytes > MAX_SOURCE_BYTES;

  function invalidateSourceInspection(nextSource: string) {
    requestGeneration.current += 1;
    setSource(nextSource);
    setInspectionBusy(false);
    setInspection(null);
    setSelectedFunction("");
    setInspectionError(null);
    setValidationMessage(null);
    setValidationError(null);
    setValidatedSuite(null);
  }

  function invalidateSuite() {
    setSuiteDirty(true);
    setValidatedSuite(null);
    setValidationMessage(null);
    setValidationError(null);
  }

  async function runInspection(): Promise<CustomSourceInspection | null> {
    if (!source.trim()) {
      setInspectionError("Enter Python source before inspecting functions.");
      return null;
    }
    if (sourceOverLimit) {
      setInspectionError("Source is larger than the 32 KiB UTF-8 limit.");
      return null;
    }
    const generation = ++requestGeneration.current;
    setInspectionBusy(true);
    setInspectionError(null);
    setInspection(null);
    try {
      const result = await inspectCustomSource({ source_code: source, original_filename: filename });
      if (generation !== requestGeneration.current) return null;
      setInspection(result);
      const firstSelectable = result.functions.find((item) => !item.ambiguous);
      if (firstSelectable) setSelectedFunction(firstSelectable.name);
      else setSelectedFunction("");
      return result;
    } catch (error) {
      if (generation === requestGeneration.current) {
        setInspectionError(errorMessage(error, "Source inspection failed."));
      }
      return null;
    } finally {
      if (generation === requestGeneration.current) setInspectionBusy(false);
    }
  }

  function buildSuite(functionName: string): CustomTestSuite {
    const name = suiteName.trim();
    if (!name || name.length > 150) throw new Error("Evaluation name must contain 1–150 characters.");
    const testCases = parseDrafts(cases);
    const comparison: CustomTestSuite["comparison"] = comparisonMode === "exact"
      ? { mode: "exact" }
      : { mode: "tolerance", tolerance: Number(toleranceText) };
    if (comparisonMode === "tolerance") {
      const tolerance = Number(toleranceText);
      if (!toleranceText.trim() || !Number.isFinite(tolerance) || tolerance < 0) {
        throw new Error("Tolerance must be a finite, non-negative number.");
      }
    }
    return {
      format: "python-code-evaluator.test-suite",
      version: 1,
      name,
      function_name: functionName,
      comparison,
      test_cases: testCases,
    };
  }

  async function validateEvaluation() {
    setValidationMessage(null);
    setValidationError(null);
    setValidatedSuite(null);
    try {
      if (sourceOverLimit) throw new Error("Source is larger than the 32 KiB UTF-8 limit.");
      parseDrafts(cases);
      // Validate comparison and name before making any request.
      buildSuite(selectedFunction || "placeholder");
    } catch (error) {
      setValidationError(errorMessage(error, "Check the evaluation settings."));
      return;
    }
    const result = await runInspection();
    if (!result) {
      setValidationError("Source inspection did not complete. Review the source diagnostic before continuing.");
      return;
    }
    if (result.syntax_valid !== true) {
      const diagnostic = result.diagnostic;
      setValidationError(
        result.syntax_valid === false
          ? `Python syntax is invalid${diagnostic?.line ? ` near line ${diagnostic.line}` : ""}.`
          : "Static inspection could not complete because the source exceeded its complexity limit.",
      );
      return;
    }
    const chosen = selectedFunction || result.functions.find((item) => !item.ambiguous)?.name || "";
    const functionInfo = result.functions.find((item) => item.name === chosen);
    if (!functionInfo || functionInfo.ambiguous) {
      setValidationError("Select one unambiguous supported function from the detected functions.");
      return;
    }
    try {
      const localSuite = buildSuite(chosen);
      const rawSuite = JSON.stringify(localSuite);
      if (new TextEncoder().encode(rawSuite).length > MAX_IMPORT_BYTES) {
        throw new Error("The canonical suite exceeds the 256 KiB limit.");
      }
      const accepted = await validateCustomTestSuite(rawSuite);
      setSelectedFunction(chosen);
      setValidatedSuite(accepted);
      setSuiteDirty(false);
      setValidationMessage("Source inspection and test-suite validation passed. Execution is still unavailable.");
    } catch (error) {
      setValidationError(errorMessage(error, "Test-suite validation failed."));
    }
  }

  async function handleSourceFile(file?: File) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".py")) {
      setInspectionError("Choose a single .py file.");
      return;
    }
    if (file.size > MAX_SOURCE_BYTES) {
      setInspectionError("The selected Python file is larger than the 32 KiB limit.");
      return;
    }
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      if (source.length > 0 && !window.confirm("Replace the current editor contents with this file?")) return;
      invalidateSourceInspection(text);
      setFilename(file.name);
    } catch {
      setInspectionError("This file is not valid UTF-8 text and was not loaded.");
    }
  }

  function clearSource() {
    if (!window.confirm("Clear the Python source from the editor?")) return;
    invalidateSourceInspection("");
    setFilename(null);
  }

  function changeCase(key: number, field: keyof Omit<CaseDraft, "key">, value: string) {
    invalidateSuite();
    setCases((current) => current.map((item) => item.key === key ? { ...item, [field]: value } : item));
  }

  function moveCase(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (target < 0 || target >= cases.length) return;
    invalidateSuite();
    setCases((current) => {
      const updated = [...current];
      [updated[index], updated[target]] = [updated[target], updated[index]];
      return updated;
    });
  }

  async function importSuite(file?: File) {
    if (!file) return;
    setImportBusy(true);
    setValidationError(null);
    try {
      if (file.size > MAX_IMPORT_BYTES) throw new Error("JSON files are limited to 256 KiB.");
      const raw = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      const isLegacy = raw.trimStart().startsWith("[");
      if (isLegacy && (!suiteName.trim() || !selectedFunction)) {
        throw new Error("Inspect the Python source and select a function before importing a legacy positional suite.");
      }
      const imported = await validateCustomTestSuite(
        raw,
        isLegacy ? suiteName.trim() : undefined,
        isLegacy ? selectedFunction : undefined,
      );
      if ((suiteDirty || validatedSuite !== null) && !window.confirm("Replace the current test suite with the validated imported suite?")) return;
      const nextCases = draftsFromCases(imported.test_cases, nextCaseKey);
      setSuiteName(imported.name);
      setCases(nextCases);
      setComparisonMode(imported.comparison.mode);
      setToleranceText(imported.comparison.tolerance === undefined || imported.comparison.tolerance === null ? "0.01" : String(imported.comparison.tolerance));
      setSelectedFunction(imported.function_name);
      setValidatedSuite(imported);
      setSuiteDirty(false);
      setValidationMessage("Test suite imported and validated by the backend.");
      setValidationError(null);
    } catch (error) {
      setValidationError(errorMessage(error, "The test suite could not be imported."));
    } finally {
      setImportBusy(false);
      if (importInputRef.current) importInputRef.current.value = "";
    }
  }

  function exportSuite() {
    if (!validatedSuite) return;
    const blob = new Blob([`${JSON.stringify(validatedSuite, null, 2)}\n`], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${validatedSuite.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "custom-suite"}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function loadReport() {
    const id = Number(reportId);
    if (!Number.isSafeInteger(id) || id < 1) {
      setReportError("Enter a positive evaluation ID.");
      return;
    }
    setReportBusy(true);
    setReportError(null);
    setReport(null);
    try {
      setReport(await getCustomEvaluation(id));
    } catch (error) {
      setReportError(errorMessage(error, "Saved custom report could not be loaded."));
    } finally {
      setReportBusy(false);
    }
  }

  return (
    <div className="custom-evaluator-page">
      <PageHeader
        eyebrow="Custom workspace"
        title="Custom Evaluator"
        description="Prepare Python functions and your own JSON test cases. Validation is available; isolated execution is not connected yet."
      />

      <section className="custom-execution-notice" role="note">
        <AlertTriangle size={18} aria-hidden="true" />
        <div><strong>Execution integration pending</strong><p>Source and test suites can be validated, but this application does not currently expose a custom execution endpoint. No code will run from this page.</p></div>
      </section>

      <section className="surface-card custom-workspace-card" aria-labelledby="custom-source-heading">
        <div className="custom-section-header">
          <div><p className="eyebrow">01 · Source</p><h2 id="custom-source-heading">Python source</h2></div>
          <div className="custom-source-actions">
            <input ref={fileInputRef} className="visually-hidden" type="file" accept=".py,text/x-python,text/plain" aria-label="Choose Python source file" onChange={(event) => { void handleSourceFile(event.currentTarget.files?.[0]); }} />
            <button type="button" className="button-secondary" onClick={() => fileInputRef.current?.click()}><FileUp size={16} aria-hidden="true" /> Upload .py</button>
            <button type="button" className="button-secondary" onClick={clearSource} disabled={!source}>Clear source</button>
          </div>
        </div>
        <div className="custom-editor-caption"><span>{filename ?? "Manual Python source"}</span><span className={sourceOverLimit ? "custom-limit-exceeded" : ""}>{formatBytes(sourceBytes)} / 32 KiB UTF-8</span></div>
        <PythonCodeEditor value={source} onChange={(value) => { invalidateSourceInspection(value); setFilename(null); }} />
        {inspectionError ? <p className="custom-inline-error" role="alert">{inspectionError}</p> : null}
        <div className="custom-action-row">
          <button type="button" className="button-secondary" onClick={() => void runInspection()} disabled={inspectionBusy || sourceOverLimit}>{inspectionBusy ? "Inspecting…" : "Inspect functions"}</button>
          <p>Static inspection does not prove that source is safe or will run successfully.</p>
        </div>
      </section>

      {inspection ? (
        <section className="surface-card custom-inspection-card" aria-live="polite" aria-label="Source inspection result">
          <div className="custom-section-header"><div><p className="eyebrow">Source analysis</p><h2>Function selection</h2></div>
            <span className={`custom-inspection-state ${inspection.syntax_valid === true ? "is-valid" : inspection.syntax_valid === false ? "is-invalid" : "is-unknown"}`}>
              {inspection.syntax_valid === true ? "Syntax valid" : inspection.syntax_valid === false ? "Syntax error" : "Inspection incomplete"}
            </span>
          </div>
          {inspection.diagnostic ? <p className={inspection.syntax_valid === false ? "custom-inline-error" : "custom-inline-warning"} role={inspection.syntax_valid === false ? "alert" : "status"}>
            {inspection.diagnostic.message}{inspection.diagnostic.line ? ` (line ${inspection.diagnostic.line})` : ""}
          </p> : null}
          {inspection.functions.length ? <label className="custom-field custom-function-select"><span>Supported top-level functions</span>
            <select value={selectedFunction} onChange={(event) => { setSelectedFunction(event.currentTarget.value); setValidationMessage(null); setValidatedSuite(null); }} disabled={inspection.syntax_valid !== true}>
              <option value="">Choose a function</option>
              {inspection.functions.map((item, index) => <option key={`${item.name}-${index}`} value={item.name} disabled={item.ambiguous}>{item.signature}{item.ambiguous ? " · ambiguous" : ""}</option>)}
            </select>
          </label> : null}
          {inspection.functions.map((item, index) => <article className="custom-function-card" key={`${item.name}-${index}`}>
            <div><code>{item.signature}</code>{item.ambiguous ? <span className="custom-inline-warning">Duplicate definition; not selectable</span> : null}</div>
            {item.parameters.length ? <ul>{item.parameters.map((parameter, parameterIndex) => <li key={`${parameter.name}-${parameterIndex}`}><code>{parameter.name}</code><span>{parameter.kind.replaceAll("_", " ")}</span>{parameter.annotation ? <small>annotation: {parameter.annotation}</small> : null}{parameter.default_expression ? <small>default: {parameter.default_expression}</small> : null}</li>)}</ul> : <p>No parameters</p>}
          </article>)}
          {inspection.unsupported_targets.length ? <div className="custom-unsupported-list"><h3>Unsupported targets</h3><ul>{inspection.unsupported_targets.map((item, index) => <li key={`${item.name}-${index}`}><code>{item.name}</code><span>{item.reason.replaceAll("_", " ")}</span></li>)}</ul></div> : null}
          {!inspection.functions.length && !inspection.diagnostic ? <p className="custom-empty-note">No supported top-level synchronous functions were detected.</p> : null}
        </section>
      ) : null}

      <section className="surface-card custom-suite-card" aria-labelledby="custom-suite-heading">
        <div className="custom-section-header custom-suite-heading">
          <div><p className="eyebrow">02 · Test design</p><h2 id="custom-suite-heading">Custom test cases</h2></div>
          <div className="custom-source-actions">
            <input ref={importInputRef} className="visually-hidden" type="file" accept=".json,application/json" aria-label="Choose JSON test suite file" onChange={(event) => { void importSuite(event.currentTarget.files?.[0]); }} />
            <button type="button" className="button-secondary" onClick={() => importInputRef.current?.click()} disabled={importBusy}><FileJson2 size={16} aria-hidden="true" /> {importBusy ? "Validating…" : "Import JSON"}</button>
            <button type="button" className="button-secondary" onClick={exportSuite} disabled={!validatedSuite}><Download size={16} aria-hidden="true" /> Export validated suite</button>
          </div>
        </div>

        <div className="custom-settings-grid">
          <label className="custom-field"><span>Evaluation name</span><input value={suiteName} maxLength={150} onChange={(event) => { setSuiteName(event.currentTarget.value); invalidateSuite(); }} /></label>
          <label className="custom-field"><span>Comparison</span><select value={comparisonMode} onChange={(event) => { setComparisonMode(event.currentTarget.value as "exact" | "tolerance"); invalidateSuite(); }}><option value="exact">Exact comparison</option><option value="tolerance">Numeric tolerance</option></select></label>
          {comparisonMode === "tolerance" ? <label className="custom-field"><span>Numeric tolerance</span><input type="number" min="0" step="any" value={toleranceText} onChange={(event) => { setToleranceText(event.currentTarget.value); invalidateSuite(); }} aria-describedby="tolerance-help" /><small id="tolerance-help">Finite, non-negative absolute tolerance; zero is allowed.</small></label> : null}
        </div>

        <div className="custom-case-list">
          {cases.map((item, index) => <article className="custom-case-editor" key={item.key}>
            <div className="custom-case-titlebar"><h3>Test case {index + 1}</h3><div>
              <button type="button" className="custom-icon-button" aria-label={`Move ${item.name || `test ${index + 1}`} up`} onClick={() => moveCase(index, -1)} disabled={index === 0}><ArrowUp size={16} /></button>
              <button type="button" className="custom-icon-button" aria-label={`Move ${item.name || `test ${index + 1}`} down`} onClick={() => moveCase(index, 1)} disabled={index === cases.length - 1}><ArrowDown size={16} /></button>
              <button type="button" className="custom-icon-button" aria-label={`Duplicate ${item.name || `test ${index + 1}`}`} onClick={() => { invalidateSuite(); setCases((current) => { const copy = { ...item, key: nextCaseKey(), name: `${item.name} copy`.slice(0, 100) }; const updated = [...current]; updated.splice(index + 1, 0, copy); return updated; }); }} disabled={cases.length >= 50}><Copy size={16} /></button>
              <button type="button" className="custom-icon-button custom-delete-button" aria-label={`Delete ${item.name || `test ${index + 1}`}`} onClick={() => { invalidateSuite(); setCases((current) => current.filter((test) => test.key !== item.key)); }} disabled={cases.length === 1}><Trash2 size={16} /></button>
            </div></div>
            <div className="custom-case-fields">
              <label className="custom-field custom-case-name"><span>Case name</span><input value={item.name} maxLength={100} onChange={(event) => changeCase(item.key, "name", event.currentTarget.value)} /></label>
              <label className="custom-field"><span>Positional arguments · JSON array</span><textarea rows={3} spellCheck={false} value={item.argsText} onChange={(event) => changeCase(item.key, "argsText", event.currentTarget.value)} /></label>
              <label className="custom-field"><span>Keyword arguments · JSON object</span><textarea rows={3} spellCheck={false} value={item.kwargsText} onChange={(event) => changeCase(item.key, "kwargsText", event.currentTarget.value)} /></label>
              <label className="custom-field"><span>Expected output · JSON value</span><textarea rows={3} spellCheck={false} placeholder="Enter a JSON value, for example null" value={item.expectedText} onChange={(event) => changeCase(item.key, "expectedText", event.currentTarget.value)} /></label>
            </div>
          </article>)}
        </div>
        <button type="button" className="button-secondary custom-add-case" onClick={() => { invalidateSuite(); setCases((current) => [...current, newCase(nextCaseKey())]); }} disabled={cases.length >= 50}><Plus size={16} /> Add test case</button>
        {validationError ? <p className="custom-inline-error" role="alert">{validationError}</p> : null}
        {validationMessage ? <p className="custom-inline-success" role="status"><CheckCircle2 size={16} /> {validationMessage}</p> : null}
        <div className="custom-validation-footer">
          <p>{validatedSuite ? "Current source and suite passed backend validation." : "Validate the current source and suite before exporting it."}</p>
          <button type="button" className="button-primary" onClick={() => void validateEvaluation()} disabled={inspectionBusy || importBusy || sourceOverLimit}>Validate evaluation</button>
        </div>
      </section>

      <section className="surface-card custom-report-lookup" aria-labelledby="custom-saved-report-heading">
        <div><p className="eyebrow">03 · Saved reports</p><h2 id="custom-saved-report-heading">Open a saved custom report</h2><p>Enter an evaluation ID from an existing saved report. There is no custom history list yet.</p></div>
        <div className="custom-report-lookup-controls"><label className="custom-field"><span>Evaluation ID</span><input inputMode="numeric" value={reportId} onChange={(event) => setReportId(event.currentTarget.value)} /></label><button type="button" className="button-secondary" onClick={() => void loadReport()} disabled={reportBusy}>{reportBusy ? "Loading report…" : "Load report"}</button></div>
        {reportError ? <p className="custom-inline-error" role="alert">{reportError}</p> : null}
        {report ? <CustomEvaluationReportPanel report={report} /> : null}
      </section>
    </div>
  );
}
