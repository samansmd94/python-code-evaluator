import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Clock3, FileSearch2 } from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError, getUnifiedHistory } from "../api/client";
import { PageHeader } from "../components/PageHeader";
import { StatePanel } from "../components/StatePanel";
import type { EvaluationStatus, HistorySort, KindFilter, UnifiedHistoryPage } from "../types/api";
import { formatLocalTimestamp } from "../utils/dateTime";
import { evaluationReportPath, statusLabels } from "../utils/evaluation";

const PAGE_SIZE = 20;

export function HistoryPage() {
  const [kind, setKind] = useState<KindFilter>("all");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<EvaluationStatus | "">("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [sort, setSort] = useState<HistorySort>("newest");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<UnifiedHistoryPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const invalidDates = Boolean(start && end && start > end);
  const filtered = kind !== "all" || Boolean(search.trim() || status || start || end);

  useEffect(() => {
    let active = true;
    setPage(null);
    setError(null);
    if (invalidDates) {
      setLoading(false);
      return () => { active = false; };
    }
    setLoading(true);
    getUnifiedHistory({ kind, search: search.trim(), status: status || undefined,
      start_date: start, end_date: end, sort, limit: PAGE_SIZE, offset })
      .then((result) => { if (active) setPage(result); })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof ApiError ? cause.message : "Evaluation history could not be loaded.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [kind, search, status, start, end, sort, offset, retry, invalidDates]);

  function resetPage() { setOffset(0); }
  function clearFilters() {
    setKind("all"); setSearch(""); setStatus(""); setStart(""); setEnd(""); setSort("newest"); resetPage();
  }

  return (
    <>
      <PageHeader eyebrow="Your activity" title="Evaluation history"
        description="Browse official and custom evaluations and open their saved reports." />
      <section className="surface-card unified-filters" aria-label="History filters">
        <label><span>Evaluation type</span><select value={kind} onChange={(e) => { setKind(e.target.value as KindFilter); resetPage(); }}>
          <option value="all">All</option><option value="official">Official</option><option value="custom">Custom</option>
        </select></label>
        <label><span>Search by name</span><input type="search" maxLength={150} value={search}
          onChange={(e) => { setSearch(e.target.value); resetPage(); }} placeholder="Evaluation name" /></label>
        <label><span>Status</span><select value={status} onChange={(e) => { setStatus(e.target.value as EvaluationStatus | ""); resetPage(); }}>
          <option value="">All statuses</option>{Object.entries(statusLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label><span>From (UTC)</span><input type="date" value={start} onChange={(e) => { setStart(e.target.value); resetPage(); }} /></label>
        <label><span>Through (UTC)</span><input type="date" value={end} onChange={(e) => { setEnd(e.target.value); resetPage(); }} /></label>
        <label><span>Sort</span><select value={sort} onChange={(e) => { setSort(e.target.value as HistorySort); resetPage(); }}>
          <option value="newest">Newest first</option><option value="oldest">Oldest first</option>
        </select></label>
        {filtered || sort !== "newest" ? <button className="button-secondary" type="button" onClick={clearFilters}>Clear filters</button> : null}
      </section>
      {invalidDates ? <p className="inline-warning" role="alert">The start date must be on or before the end date.</p> : error ? (
        <StatePanel kind="error" title="History unavailable" message={error} action={
          <button type="button" className="button-secondary" onClick={() => setRetry(retry + 1)}>Try again</button>} />
      ) : loading ? <StatePanel kind="loading" title="Loading evaluation history" message="Retrieving saved evaluations." />
        : page && page.items.length === 0 ? (
          <section className="history-empty surface-card"><span className="history-empty-icon"><FileSearch2 size={23} /></span>
            <p className="eyebrow">Saved activity</p><h2>{filtered ? "No matching evaluations" : "No evaluations yet"}</h2>
            <p>{filtered ? "Try changing the search or filters." : "Evaluation attempts will appear here after you run tests from an exercise."}</p>
            {filtered ? <button type="button" className="button-secondary" onClick={clearFilters}>Clear filters</button> :
              <Link className="history-capability" to="/exercises"><Clock3 size={15} /> Browse exercises</Link>}
          </section>
        ) : page ? <>
          <p className="history-total">{page.total} saved {page.total === 1 ? "evaluation" : "evaluations"}</p>
          <div className="history-table-wrap surface-card"><table className="history-table unified-history-table">
            <thead><tr><th scope="col">Evaluation</th><th scope="col">Type</th><th scope="col">Created</th>
              <th scope="col">Status</th><th scope="col">Recorded outcomes</th><th scope="col">Success</th>
              <th scope="col">Duration</th><th scope="col"><span className="sr-only">Report</span></th></tr></thead>
            <tbody>{page.items.map((item) => <tr key={`${item.kind}-${item.id}`}>
              <td data-label="Evaluation"><strong>{item.name}</strong><small>{item.test_suite_name ?? item.function_name}</small></td>
              <td data-label="Type"><span className={`evaluation-kind kind-${item.kind}`}>{item.kind === "official" ? "Official" : "Custom"}</span></td>
              <td data-label="Created"><time dateTime={item.created_at}>{formatLocalTimestamp(item.created_at)}</time></td>
              <td data-label="Status"><span className={`history-status history-status-${item.status}`}>{statusLabels[item.status]}</span></td>
              <td data-label="Recorded outcomes"><span className="history-test-counts"><strong className="history-passed">{item.passed_tests} passed</strong>
                <strong className="history-failed">{item.failed_tests} failed</strong><small>{item.error_tests} errors · {item.total_tests} recorded</small></span></td>
              <td data-label="Success">{item.success_rate === null ? "N/A" : `${item.success_rate.toFixed(1)}%`}</td>
              <td data-label="Duration">{item.status === "running" ? "N/A" : `${item.duration_ms} ms`}</td>
              <td data-label="Report"><Link className="history-report-link" to={evaluationReportPath(item.kind, item.id)}
                aria-label={`View ${item.kind} report for ${item.name}, evaluation ${item.id}`}>View report <ArrowRight size={14} /></Link></td>
            </tr>)}</tbody>
          </table></div>
          <nav className="history-pagination" aria-label="History pagination">
            <span>Page {Math.floor(page.offset / PAGE_SIZE) + 1} of {Math.max(1, Math.ceil(page.total / PAGE_SIZE))}</span>
            <div><button className="button-secondary" type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ArrowLeft size={14} /> Previous</button>
              <button className="button-secondary" type="button" disabled={offset + PAGE_SIZE >= page.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next <ArrowRight size={14} /></button></div>
          </nav>
        </> : null}
    </>
  );
}
