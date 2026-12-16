import { useState, useEffect, useCallback, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Search,
  ChevronRight,
  ChevronLeft,
  CheckCircle2,
  Edit3,
  List,
  LayoutGrid,
  ArrowUpDown,
  Radio,
  RefreshCw,
  SearchX,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { usePreferences } from '../hooks/usePreferences';
import type { EggScan, FertilityClass, BatchSummary, ScanPage, ScanSearchParams } from '../types';
import { Badge } from '../components/Badge';
import { CandlingAperture } from '../components/CandlingAperture';
import { Sheet } from '../components/ui/sheet';
import { HumanInTheLoopOverrideModal } from '../components/HumanInTheLoopOverrideModal';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import './ScanExplorerPage.css';

type ViewMode = 'TABLE' | 'GRID';
type SortField = 'sequence_number' | 'confidence' | 'inference_ms' | 'scanned_at';
type SortOrder = 'asc' | 'desc';
type ConfidenceFilter = NonNullable<ScanSearchParams['confidence']>;

const scanNumber = (scan: EggScan) => Number.isFinite(scan.sequence_number)
  ? `#${String(scan.sequence_number).padStart(3, '0')}`
  : null;
const scanLabel = (scan: EggScan) => `Scan ${scanNumber(scan) ?? scan.scan_id}`;

const formatConfidence = (value: number) => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : '—';
const formatInference = (value: number) => Number.isFinite(value) ? `${value.toFixed(1)} ms` : '—';
const hasLowConfidence = (scan: EggScan) => Number.isFinite(scan.confidence) && scan.confidence < 0.75;

function normalizeScanSearch(input: string) {
  return input.trim().replace(/^(?:scan\s+)?#0*(\d+)$/i, '$1');
}

const scanDateFormatter = new Intl.DateTimeFormat('en-PH', {
  month: 'short', day: 'numeric', year: 'numeric',
  hour: '2-digit', minute: '2-digit', second: '2-digit',
});

function formatScannedAt(value: string) {
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? scanDateFormatter.format(timestamp) : null;
}

const routingDetails = {
  MANUAL_REVIEW: { label: 'Operator inspection', tone: 'text-amber-900' },
  ACCEPT: { label: 'Accept to incubation tray', tone: 'text-emerald-800' },
  REJECT: { label: 'Divert to Penoy salvage tray', tone: 'text-red-800' },
};

export function ScanExplorerPage() {
  const [searchParams] = useSearchParams();
  const { pollingInterval, defaultPageSize } = usePreferences();
  const requestRef = useRef<AbortController | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const resultsHeadingRef = useRef<HTMLHeadingElement>(null);
  const [page, setPage] = useState<ScanPage | null>(null);
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [viewMode, setViewMode] = useState<ViewMode>(() => window.matchMedia('(max-width: 639px)').matches ? 'GRID' : 'TABLE');
  const [isLoading, setIsLoading] = useState(true);
  const [isError, setIsError] = useState(false);

  // Filters
  const [classFilter, setClassFilter] = useState<FertilityClass | 'ALL'>('ALL');
  const [batchFilter, setBatchFilter] = useState<string>(() => searchParams.get('batch') || searchParams.get('batch_id') || 'ALL');
  const [confidenceFilter, setConfidenceFilter] = useState<ConfidenceFilter>(() => searchParams.get('review') === '1' ? 'REVIEW' : 'ALL');
  const [searchQuery, setSearchQuery] = useState('');

  // Sorting & Pagination
  const [sortField, setSortField] = useState<SortField>('scanned_at');
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc');
  const [currentPage, setCurrentPage] = useState(1);
  const [rowsPerPage, setRowsPerPage] = useState<number>(() => defaultPageSize);

  // Live Auto-Refresh
  const [selectedScan, setSelectedScan] = useState<EggScan | null>(null);
  const [isSheetOpen, setIsSheetOpen] = useState(false);
  const [isLiveAutoRefresh, setIsLiveAutoRefresh] = useState(false);

  // Human-in-the-Loop Override Prompt Modal State
  const [isOverrideModalOpen, setIsOverrideModalOpen] = useState(false);
  const [pendingOverrideClass, setPendingOverrideClass] = useState<FertilityClass | null>(null);
  const [overrideToast, setOverrideToast] = useState<string | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>();

  const fetchScans = useCallback(async (background = false) => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    if (!background) setIsLoading(true);
    try {
      const page = await apiClient.searchScans({
        final_class: classFilter === 'ALL' ? undefined : classFilter,
        batch_id: batchFilter === 'ALL' ? undefined : batchFilter,
        confidence: confidenceFilter,
        q: debouncedSearch,
        sort: sortField,
        order: sortOrder,
        limit: rowsPerPage,
        offset: (currentPage - 1) * rowsPerPage,
      }, controller.signal);
      if (controller.signal.aborted) return;
      setIsError(false);
      const lastPage = Math.max(1, Math.ceil(page.total / rowsPerPage));
      if (currentPage > lastPage) {
        setCurrentPage(lastPage);
      } else {
        setPage(page);
      }
    } catch {
      if (!controller.signal.aborted) setIsError(true);
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        if (!controller.signal.aborted && !background) setIsLoading(false);
      }
    }
  }, [classFilter, batchFilter, confidenceFilter, debouncedSearch, sortField, sortOrder, rowsPerPage, currentPage]);

  useEffect(() => {
    const query = normalizeScanSearch(searchQuery);
    if (query === debouncedSearch) return;
    const timer = setTimeout(() => {
      setDebouncedSearch(query);
      setCurrentPage(1);
    }, 250);
    return () => clearTimeout(timer);
  }, [searchQuery, debouncedSearch]);

  const fetchBatches = async () => {
    try {
      const data = await apiClient.getAllBatches();
      if (Array.isArray(data)) {
        setBatches(data);
      }
    } catch (err) {
      console.error('Error fetching batches:', err);
    }
  };

  useEffect(() => {
    fetchBatches();
  }, []);

  useEffect(() => {
    void fetchScans();
    return () => requestRef.current?.abort();
  }, [fetchScans]);

  const autoRefreshEnabled = isLiveAutoRefresh && pollingInterval > 0;
  useEffect(() => {
    if (!autoRefreshEnabled) return;
    const timer = setInterval(() => {
      if (!requestRef.current) void fetchScans(true);
    }, pollingInterval * 1000);
    return () => clearInterval(timer);
  }, [fetchScans, autoRefreshEnabled, pollingInterval]);

  useEffect(() => () => clearTimeout(toastTimer.current), []);

  const clearFilters = () => {
    setSearchQuery('');
    setDebouncedSearch('');
    setClassFilter('ALL');
    setBatchFilter('ALL');
    setConfidenceFilter('ALL');
    setCurrentPage(1);
    searchRef.current?.focus();
  };

  const inspectScan = (scan: EggScan) => {
    setSelectedScan(scan);
    setIsSheetOpen(true);
  };

  const handlePromptOverride = (targetClass: FertilityClass) => {
    if (!selectedScan) return;
    setPendingOverrideClass(targetClass);
    setIsOverrideModalOpen(true);
  };

  const handleConfirmOverride = async (targetClass: FertilityClass, reason: string) => {
    if (!selectedScan) return;
    const updated = await apiClient.overrideScanClassification(selectedScan.scan_id, targetClass, reason);
    setSelectedScan(updated);
    void fetchScans();
    setOverrideToast(`Classification saved for ${scanLabel(updated)}.`);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setOverrideToast(null), 4000);
  };

  const scans = page?.items ?? [];
  const totalScans = page?.total ?? 0;
  const displayedPage = page ? Math.floor(page.offset / page.limit) + 1 : 1;
  const displayedTotalPages = page ? Math.max(1, Math.ceil(page.total / page.limit)) : 1;
  const hasFilters = Boolean(searchQuery.trim()) || classFilter !== 'ALL' || batchFilter !== 'ALL' || confidenceFilter !== 'ALL';
  const searchPending = normalizeScanSearch(searchQuery) !== debouncedSearch;
  const resultSummary = scans.length && page
    ? `${(page.offset + 1).toLocaleString()}–${(page.offset + scans.length).toLocaleString()} of ${totalScans.toLocaleString()} ${totalScans === 1 ? 'scan' : 'scans'}`
    : '0 scans';
  const routing = selectedScan && routingDetails[selectedScan.routing_action];
  const selectedTimestamp = selectedScan && formatScannedAt(selectedScan.scanned_at);
  const correctionNotice = overrideToast && (
    <div role="status" className="flex items-center gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
      <CheckCircle2 aria-hidden="true" className="h-4 w-4 shrink-0" />
      <span>{overrideToast}</span>
    </div>
  );

  const changePage = (nextPage: number) => {
    setCurrentPage(nextPage);
    resultsHeadingRef.current?.focus();
  };

  const closeInspector = () => {
    setIsSheetOpen(false);
    if (selectedScan && !scans.some(scan => scan.scan_id === selectedScan.scan_id)) {
      // A correction can remove the originating card from the active filter.
      requestAnimationFrame(() => resultsHeadingRef.current?.focus());
    }
  };

  const toggleSort = (field: SortField) => {
    setCurrentPage(1);
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortOrder('desc');
    }
  };

  return (
    <div className="scan-explorer min-w-0 space-y-6 pb-8">
      <header className="page-header">
        <div>
          <h1>Candling Scan Explorer</h1>
          <p className="page-description">
            Find Day 10 egg scans, inspect confidence, and record classification corrections.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" onClick={() => { void fetchScans(); }} className="secondary-action" disabled={isLoading}>
            <RefreshCw className={`w-4 h-4 ${isLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>{isLoading ? 'Refreshing…' : 'Refresh'}</span>
          </button>
          <button
            type="button"
            onClick={() => setIsLiveAutoRefresh(previous => !previous)}
            className="secondary-action"
            aria-label="Auto-refresh"
            aria-pressed={autoRefreshEnabled}
            disabled={pollingInterval === 0}
            title={pollingInterval === 0 ? 'Auto-refresh is disabled in Settings' : 'Uses the refresh interval selected in Settings'}
          >
            <Radio aria-hidden="true" />
            <span>{autoRefreshEnabled ? 'Auto-refresh on' : 'Auto-refresh off'}</span>
          </button>
        </div>
      </header>

      {!isSheetOpen && correctionNotice}

      <div className="filter-panel">
        <div className="scan-filter-fields">
          <div>
            <label htmlFor="scan-search">Search scans</label>
            <div className="relative">
              <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                ref={searchRef}
                id="scan-search"
                type="search"
                maxLength={200}
                placeholder="Scan number, batch, or ID"
                value={searchQuery}
                onChange={event => setSearchQuery(event.target.value)}
              />
            </div>
          </div>

          <div>
            <label htmlFor="scan-class">Classification</label>
            <select
              id="scan-class"
              value={classFilter}
              onChange={event => {
                setClassFilter(event.target.value as FertilityClass | 'ALL');
                setCurrentPage(1);
              }}
            >
              <option value="ALL">All classes</option>
              <option value="FERTILE">Fertile</option>
              <option value="INFERTILE">Infertile</option>
            </select>
          </div>

          <div>
            <label htmlFor="scan-batch">Batch</label>
            <select
              id="scan-batch"
              value={batchFilter}
              onChange={event => {
                setBatchFilter(event.target.value);
                setCurrentPage(1);
              }}
            >
              <option value="ALL">All batches</option>
              {batches.map(batch => (
                <option key={batch.batch_id} value={batch.batch_id}>{batch.batch_code}</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="scan-confidence">Confidence &amp; review</label>
            <select
              id="scan-confidence"
              value={confidenceFilter}
              onChange={event => {
                setConfidenceFilter(event.target.value as ConfidenceFilter);
                setCurrentPage(1);
              }}
            >
              <option value="ALL">All levels</option>
              <option value="HIGH">High (90% or above)</option>
              <option value="MID">Medium (75% to under 90%)</option>
              <option value="LOW">Low (under 75%)</option>
              <option value="REVIEW">Needs manual review</option>
            </select>
          </div>
        </div>
      </div>

      <section aria-labelledby="scan-results-heading" className="space-y-3">
        <div className="section-header">
          <div>
            <h2 id="scan-results-heading" ref={resultsHeadingRef} tabIndex={-1} className="section-heading">Scan results</h2>
            <p role="status" className="text-sm text-slate-600 tabular-nums">
              {isLoading || searchPending ? (page ? 'Updating scans…' : 'Loading scans…')
                : isError ? (scans.length > 0 ? 'Showing previous results' : 'Results unavailable') : resultSummary}
            </p>
          </div>
          <div className="scan-result-actions">
            {hasFilters && (
              <button type="button" className="action-link" onClick={clearFilters}>Clear filters</button>
            )}
            <div className="view-switch" role="group" aria-label="Results view">
              <button type="button" className="secondary-action" aria-pressed={viewMode === 'TABLE'} onClick={() => setViewMode('TABLE')}>
                <List aria-hidden="true" /> Table
              </button>
              <button type="button" className="secondary-action" aria-pressed={viewMode === 'GRID'} onClick={() => setViewMode('GRID')}>
                <LayoutGrid aria-hidden="true" /> Grid
              </button>
            </div>
          </div>
        </div>

        {isError && scans.length > 0 && (
          <p role="alert" className="feedback-warning">Scan results could not be refreshed. Use Refresh to try again.</p>
        )}

        <div aria-busy={isLoading || searchPending}>
          {isError && scans.length === 0 ? (
            <DataUnavailableState
              title="Scan records unavailable"
              description="The dashboard could not load scan records. Check the connection and try again."
              onRetry={fetchScans}
              isRetrying={isLoading}
            />
          ) : (isLoading || searchPending) && scans.length === 0 ? (
            <div className="fu-card scan-loading" aria-hidden="true">
              <span /><span /><span />
            </div>
          ) : scans.length === 0 ? (
            <div className="fu-card scan-empty">
              <SearchX aria-hidden="true" className="h-6 w-6 text-slate-500" />
              <h3 className="text-base font-semibold">{hasFilters ? 'No scans match your filters' : 'No scans have synced yet'}</h3>
              <p className="text-sm text-slate-600">
                {hasFilters ? 'Try a different search or clear the filters to see all scans.' : 'Day 10 candling scans appear here after a sorter station syncs them.'}
              </p>
              {hasFilters && <button type="button" className="secondary-action mt-2" onClick={clearFilters}>Clear filters</button>}
            </div>
          ) : viewMode === 'TABLE' ? (
            <div className="bordered-table overflow-hidden">
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Candling scans, scroll horizontally on smaller screens">
                <table className="scan-table min-w-[1000px]">
                  <thead>
                    <tr>
                      <th scope="col" aria-sort={sortField === 'sequence_number' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : undefined}>
                        <button className="action-link" onClick={() => toggleSort('sequence_number')}
                          aria-label={`Sort scan number ${sortField === 'sequence_number' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                          Scan <ArrowUpDown aria-hidden="true" />
                        </button>
                      </th>
                      <th scope="col">Batch</th>
                      <th scope="col">Classification</th>
                      <th scope="col" aria-sort={sortField === 'confidence' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : undefined}>
                        <button className="action-link" onClick={() => toggleSort('confidence')}
                          aria-label={`Sort confidence ${sortField === 'confidence' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                          Confidence <ArrowUpDown aria-hidden="true" />
                        </button>
                      </th>
                      <th scope="col" aria-sort={sortField === 'inference_ms' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : undefined}>
                        <button className="action-link" onClick={() => toggleSort('inference_ms')}
                          aria-label={`Sort inference ${sortField === 'inference_ms' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                          Inference <ArrowUpDown aria-hidden="true" />
                        </button>
                      </th>
                      <th scope="col">Routing</th>
                      <th scope="col" aria-sort={sortField === 'scanned_at' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : undefined}>
                        <button className="action-link" onClick={() => toggleSort('scanned_at')}
                          aria-label={`Sort timestamp ${sortField === 'scanned_at' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                          Captured <ArrowUpDown aria-hidden="true" />
                        </button>
                      </th>
                      <th scope="col" className="text-right"><span className="sr-only">Inspect</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {scans.map(scan => {
                      const scannedAt = formatScannedAt(scan.scanned_at);
                      return (
                        <tr
                          key={scan.scan_id}
                          className="table-row-hover cursor-pointer"
                          onClick={event => {
                            event.currentTarget.querySelector('button')?.focus();
                            inspectScan(scan);
                          }}
                        >
                          <td className="whitespace-nowrap font-semibold">
                            {scanNumber(scan) ?? '—'}
                          </td>
                          <td className="scan-table-batch font-medium">
                            <span>{scan.batch_id || '—'}</span>
                            {scan.set_number != null && (
                              <span className={`ml-2 status-badge status-small ${scan.set_number >= 2 ? 'status-brand' : 'status-neutral'}`}>
                                Set {scan.set_number}
                              </span>
                            )}
                          </td>
                          <td>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge type="fertility" value={scan.final_class} />
                              {scan.is_overridden && <Badge value="OVERRIDDEN" size="sm" />}
                            </div>
                          </td>
                          <td>
                            <span className="font-semibold">{formatConfidence(scan.confidence)}</span>
                            {hasLowConfidence(scan) && <span className="block whitespace-nowrap text-xs text-slate-600">Low confidence</span>}
                          </td>
                          <td className="whitespace-nowrap">{formatInference(scan.inference_ms)}</td>
                          <td>
                            {scan.routing_action === 'MANUAL_REVIEW' && <Badge value="MANUAL_REVIEW" size="sm" />}
                            {scan.routing_action === 'ACCEPT' && <span className="status-badge status-small status-success">Accept</span>}
                            {scan.routing_action === 'REJECT' && <span className="status-badge status-small status-danger">Reject</span>}
                            {!routingDetails[scan.routing_action] && <span className="text-slate-600">Unavailable</span>}
                          </td>
                          <td className="whitespace-nowrap text-sm text-slate-600">
                            {scannedAt ? <time dateTime={scan.scanned_at}>{scannedAt}</time> : '—'}
                          </td>
                          <td className="text-right">
                            <button
                              type="button"
                              aria-label={`Inspect ${[scanLabel(scan), scan.batch_id, scannedAt].filter(Boolean).join(', ')}`}
                              onClick={event => {
                                event.stopPropagation();
                                inspectScan(scan);
                              }}
                              className="secondary-action scan-table-inspect"
                            >
                              Inspect <ChevronRight aria-hidden="true" />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="scan-grid">
              {scans.map(scan => {
                const label = scanLabel(scan);
                const scannedAt = formatScannedAt(scan.scanned_at);
                const statusId = `scan-status-${scan.scan_id}`;
                return (
                  <button
                    key={scan.scan_id}
                    type="button"
                    className="scan-card"
                    aria-label={`Inspect ${[label, scan.batch_id, scannedAt].filter(Boolean).join(', ')}`}
                    aria-describedby={statusId}
                    onClick={() => inspectScan(scan)}
                  >
                    <CandlingAperture imageUrl={scan.thumbnail_url || scan.image_url} alt="" />
                    <span className="scan-card-body">
                      <span className="scan-card-heading">
                        <span className="min-w-0">
                          <span className="block text-base font-semibold tabular-nums [overflow-wrap:anywhere]">{label}</span>
                          <span className="block text-xs text-slate-600 [overflow-wrap:anywhere]">
                            {scan.batch_id || 'Batch unavailable'}
                            {scan.set_number != null ? ` · Set ${scan.set_number}` : ''}
                          </span>
                          {scannedAt && (
                            <span className="block text-xs text-slate-500 mt-0.5 tabular-nums">{scannedAt}</span>
                          )}
                        </span>
                        <span className="scan-card-inspect" aria-hidden="true">Inspect <ChevronRight aria-hidden="true" className="h-4 w-4" /></span>
                      </span>
                      <span id={statusId} className="scan-card-status">
                        <span className="flex flex-wrap items-center gap-1.5">
                          <Badge type="fertility" value={scan.final_class} size="sm" />
                          {scan.routing_action === 'MANUAL_REVIEW' && <Badge value="MANUAL_REVIEW" size="sm" />}
                          {scan.is_overridden && <Badge value="OVERRIDDEN" size="sm" />}
                        </span>
                        <span className="scan-card-metrics">
                          <span>
                            <span className="scan-metric-label">Confidence</span>
                            <span className="block font-semibold">{formatConfidence(scan.confidence)}</span>
                            {hasLowConfidence(scan) && <span className="scan-metric-label">Low confidence</span>}
                          </span>
                          <span>
                            <span className="scan-metric-label">Inference</span>
                            <span className="block font-semibold">{formatInference(scan.inference_ms)}</span>
                          </span>
                        </span>
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {scans.length > 0 && (
          <nav aria-label="Scan results pages" className="table-pagination">
            <div className="table-pagination-meta">
              <span>Showing {scans.length} of {totalScans} scans</span>
              <label htmlFor="scan-page-size" className="text-xs">Scans per page:</label>
              <select
                id="scan-page-size"
                value={rowsPerPage}
                onChange={event => {
                  setRowsPerPage(Number(event.target.value));
                  setCurrentPage(1);
                }}
                className="select-compact bg-card border border-border rounded-md text-foreground hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/20 transition-colors cursor-pointer"
              >
                <option value={8}>8</option>
                <option value={10}>10</option>
                <option value={20}>20</option>
                <option value={50}>50</option>
              </select>
            </div>
            <div className="table-pagination-controls">
              <button
                type="button"
                onClick={() => changePage(displayedPage - 1)}
                aria-label="Previous page"
                disabled={isLoading || isError || searchPending || displayedPage === 1}
                className="secondary-action"
              >
                <ChevronLeft aria-hidden="true" />
              </button>
              <span className="table-pagination-page">Page {displayedPage} of {displayedTotalPages}</span>
              <button
                type="button"
                onClick={() => changePage(displayedPage + 1)}
                aria-label="Next page"
                disabled={isLoading || isError || searchPending || displayedPage === displayedTotalPages}
                className="secondary-action"
              >
                <ChevronRight aria-hidden="true" />
              </button>
            </div>
          </nav>
        )}
      </section>

      <Sheet
        isOpen={isSheetOpen}
        onClose={closeInspector}
        title={selectedScan ? scanLabel(selectedScan) : 'Scan details'}
        description={selectedScan ? selectedScan.batch_id || 'Batch unavailable' : undefined}
      >
        {selectedScan && (
          <div className="scan-details min-w-0 space-y-5 text-sm">
            <CandlingAperture
              imageUrl={selectedScan.image_url || selectedScan.thumbnail_url}
              alt="Candling capture for this scan"
              loading="eager"
            />
            <dl className="scan-detail-metrics">
              <div>
                <dt className="scan-metric-label">Classification</dt>
                <dd className="mt-1"><Badge type="fertility" value={selectedScan.final_class} size="sm" /></dd>
              </div>
              <div>
                <dt className="scan-metric-label">Confidence</dt>
                <dd className="mt-1 font-semibold">{formatConfidence(selectedScan.confidence)}</dd>
                {hasLowConfidence(selectedScan) && <dd className="scan-metric-label">Low confidence</dd>}
              </div>
              <div>
                <dt className="scan-metric-label">Inference</dt>
                <dd className="mt-1 font-semibold">{formatInference(selectedScan.inference_ms)}</dd>
              </div>
            </dl>

            <section className="space-y-2 border-t border-border pt-4" aria-labelledby="scan-routing-heading">
              <h4 id="scan-routing-heading" className="font-semibold">Recorded routing</h4>
              {routing
                ? <p className={routing.tone}>{routing.label}</p>
                : <p className="text-slate-600">No conveyor routing action was recorded for this scan.</p>}
              {selectedScan.is_overridden && (
                <div className="space-y-1">
                  <Badge value="OVERRIDDEN" size="sm" />
                  <p className="text-slate-600">{selectedScan.override_reason || 'Correction reason unavailable'}</p>
                </div>
              )}
            </section>

            <section className="space-y-2.5 border-t border-border pt-4" aria-labelledby="scan-correction-heading">
              <h4 id="scan-correction-heading" className="flex items-center gap-2 font-semibold">
                <Edit3 aria-hidden="true" className="h-4 w-4" /> Correct classification
              </h4>
              <p className="text-slate-600">A correction updates batch yield and records your reason in the audit trail.</p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className="secondary-action" onClick={() => handlePromptOverride('FERTILE')}>Set fertile</button>
                <button type="button" className="secondary-action" onClick={() => handlePromptOverride('INFERTILE')}>Set infertile</button>
              </div>
              {correctionNotice}
            </section>

            <details className="border-t border-border pt-1">
              <summary tabIndex={0} className="flex min-h-11 cursor-pointer items-center gap-2 font-medium text-brand">
                <ChevronRight aria-hidden="true" className="h-4 w-4" /> Scan metadata
              </summary>
              <dl className="space-y-2 pb-3">
                <div>
                  <dt className="scan-metric-label">Captured</dt>
                  <dd>{selectedTimestamp ? <time dateTime={selectedScan.scanned_at}>{selectedTimestamp}</time> : '—'}</dd>
                </div>
                <div>
                  <dt className="scan-metric-label">Scan ID</dt>
                  <dd className="[overflow-wrap:anywhere]">{selectedScan.scan_id}</dd>
                </div>
              </dl>
              <h4 className="mb-1 font-semibold">Detection telemetry</h4>
              {Array.isArray(selectedScan.detections) && selectedScan.detections.length > 0 ? (
                <pre className="max-h-40 overflow-auto rounded-lg bg-slate-50 p-3 text-xs text-slate-700" tabIndex={0}>
                  {JSON.stringify(selectedScan.detections, null, 2)}
                </pre>
              ) : (
                <p className="text-slate-600">Detection telemetry unavailable. No raw detections were recorded for this scan.</p>
              )}
            </details>
          </div>
        )}
      </Sheet>

      <HumanInTheLoopOverrideModal
        isOpen={isOverrideModalOpen}
        scan={selectedScan}
        targetClass={pendingOverrideClass}
        onClose={() => {
          setIsOverrideModalOpen(false);
          setPendingOverrideClass(null);
        }}
        onConfirm={handleConfirmOverride}
      />
    </div>
  );
}
