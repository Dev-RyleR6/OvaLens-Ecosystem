import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import {
  Search,
  RefreshCw,
  Download,
  List,
  LayoutGrid,
  ArrowUp,
  ArrowDown,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { usePreferences } from '../hooks/usePreferences';
import { AuditLog } from '../types';
import { Badge } from '../components/Badge';
import { Sheet } from '../components/ui/sheet';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import { EmptyState } from '../components/ui/EmptyState';

type ViewMode = 'TABLE' | 'GRID';
type SortField = 'created_at' | 'severity' | 'action' | 'operator_name';
type SortOrder = 'asc' | 'desc';

const SEVERITY_RANK: Record<string, number> = {
  SECURITY: 3,
  WARNING: 2,
  INFO: 1,
};

const timestampFormatter = new Intl.DateTimeFormat('en-PH', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

function formatTimestamp(value: string): string {
  const ts = Date.parse(value);
  return Number.isFinite(ts) ? timestampFormatter.format(ts) : value;
}

function formatActionLabel(action: string): string {
  return action
    .toLowerCase()
    .split('_')
    .filter(Boolean)
    .map(part => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function formatEntityLabel(entityType: string): string {
  return entityType
    .toLowerCase()
    .split('_')
    .filter(Boolean)
    .map(part => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function summarizeAuditDetails(log: AuditLog): string {
  const d = log.details || {};
  if (log.action === 'MANUAL_CLASSIFICATION_OVERRIDE') {
    const prev = d.previous_class ?? '—';
    const next = d.new_class ?? '—';
    const reason = d.reason ? ` (${d.reason})` : '';
    return `${prev} -> ${next}${reason}`;
  }
  if (log.action === 'MODEL_UPLOADED') {
    const m = (d.metrics && typeof d.metrics === 'object' ? d.metrics : {}) as Record<string, any>;
    const formatLabel = d.source_format === 'PT_EXPORTED' ? 'PT -> ONNX' : (d.source_format || 'ONNX');
    const parts = [`${formatLabel}${d.precision ? ` (${d.precision})` : ''}`];
    if (typeof m.map50 === 'number') parts.push(`mAP@50 ${m.map50.toFixed(1)}%`);
    if (typeof m.f1 === 'number') parts.push(`F1 ${m.f1.toFixed(1)}%`);
    if (typeof m.epochs === 'number') parts.push(`${m.epochs} epochs`);
    if (typeof m.benchmark_ms === 'number') parts.push(`${m.benchmark_ms} ms`);
    return parts.join(' · ');
  }
  if (log.action === 'MODEL_UPDATED') {
    const m = (d.metrics && typeof d.metrics === 'object' ? d.metrics : {}) as Record<string, any>;
    const parts = [d.updated_by ? `Edited by ${d.updated_by}` : 'Updated model metadata'];
    if (typeof m.map50 === 'number') parts.push(`mAP@50 ${m.map50.toFixed(1)}%`);
    if (typeof m.f1 === 'number') parts.push(`F1 ${m.f1.toFixed(1)}%`);
    return parts.join(' · ');
  }
  if (log.action === 'MODEL_DELETED') {
    return d.deleted_by ? `Deleted by ${d.deleted_by}` : 'Removed unused model release';
  }
  if (log.action === 'DEVICE_MODEL_STAGED') {
    return `Pushed ${d.version_tag || 'model'} (rev #${d.revision ?? 1}) for station approval`;
  }
  if (log.action === 'DEVICE_MODEL_ACCEPTED' || log.action === 'DEVICE_MODEL_DECLINED') {
    const verb = log.action === 'DEVICE_MODEL_ACCEPTED' ? 'Installed' : 'Declined';
    const by = d.operator ? ` by ${d.operator}` : '';
    const reason = d.reason ? ` (${d.reason})` : '';
    return `${verb} ${d.version_tag || 'model'} (rev #${d.revision ?? 1})${by}${reason}`;
  }
  if (log.action === 'DEVICE_CALIBRATION_STAGED') {
    const count = d.requested && typeof d.requested === 'object' ? Object.keys(d.requested).length : 0;
    return `Staged calibration rev #${d.revision ?? 1}${count > 0 ? ` (${count} parameter${count === 1 ? '' : 's'})` : ''}`;
  }
  if (log.action === 'DEVICE_CALIBRATION_ACCEPTED' || log.action === 'DEVICE_CALIBRATION_DECLINED') {
    const verb = log.action === 'DEVICE_CALIBRATION_ACCEPTED' ? 'Applied' : 'Declined';
    const by = d.operator ? ` by ${d.operator}` : '';
    const reason = d.reason ? ` (${d.reason})` : '';
    return `${verb} calibration rev #${d.revision ?? 1}${by}${reason}`;
  }
  if (log.action === 'DEVICE_UPDATED' && d.old_name && d.new_name) {
    return `Renamed "${d.old_name}" -> "${d.new_name}"`;
  }
  if (log.action === 'DEVICE_DELETED' && d.device_name) {
    return `Removed station "${d.device_name}"`;
  }
  if (log.action === 'BATCH_RECHECK_REQUESTED') {
    return d.reason ? `Flagged for double-check (${d.reason})` : 'Flagged for double-check';
  }
  if (log.action === 'BATCH_RECHECK_RESOLVED') {
    return d.resolved_by ? `Double-check resolved by ${d.resolved_by}` : 'Double-check resolved';
  }
  if (log.action === 'STAGE_ADVANCED' && d.new_stage) {
    return `Stage advanced to ${d.new_stage}`;
  }
  if (log.action === 'BATCH_HATCH_FINALIZED') {
    return `Hatched ${d.hatched_count ?? 0}, unhatched ${d.unhatched_count ?? 0}`;
  }
  if (log.action === 'DATABASE_BACKUP_CREATED' && d.filename) {
    const size = d.file_size_kb != null ? ` (${d.file_size_kb} KB)` : '';
    return `${d.filename}${size}`;
  }
  if (Array.isArray(d.updated_fields) && d.updated_fields.length > 0) {
    return `Updated: ${d.updated_fields.join(', ')}`;
  }
  if (Array.isArray(d.changed_fields) && d.changed_fields.length > 0) {
    return `Changed: ${d.changed_fields.join(', ')}`;
  }
  if (d.new_status && d.target_email) {
    return `${d.target_email} -> ${d.new_status}`;
  }
  if (d.created_email) {
    return `Created ${d.created_email}${d.role ? ` (${d.role})` : ''}`;
  }
  if (d.reason) return String(d.reason);
  if (d.email) return `${d.email}${d.role ? ` · ${d.role}` : ''}`;
  if (d.source) return `Source: ${d.source}${d.device_id ? ` (${d.device_id})` : ''}`;

  const entries = Object.entries(d).filter(([key]) => key !== 'severity' && key !== 'sha256');
  if (entries.length === 0) return 'No extra metadata recorded';
  return entries
    .slice(0, 3)
    .map(([k, v]) => {
      const label = k.replace(/_/g, ' ');
      if (v !== null && typeof v === 'object') {
        const count = Array.isArray(v) ? v.length : Object.keys(v).length;
        return `${label}: ${count} ${Array.isArray(v) ? 'items' : 'fields'}`;
      }
      const str = String(v);
      return `${label}: ${str.length > 28 ? `${str.slice(0, 25)}…` : str}`;
    })
    .join(' · ');
}

function escapeCsvCell(value: unknown): string {
  const str = String(value ?? '');
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
  return `"${safe.replace(/"/g, '""')}"`;
}

export const AuditLogsPage: React.FC = () => {
  const { pollingInterval, defaultPageSize } = usePreferences();
  const generation = useRef(0);
  const resultsHeadingRef = useRef<HTMLHeadingElement>(null);

  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isError, setIsError] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const [viewMode, setViewMode] = useState<ViewMode>(() => window.matchMedia('(max-width: 639px)').matches ? 'GRID' : 'TABLE');
  const [searchQuery, setSearchQuery] = useState('');
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [entityFilter, setEntityFilter] = useState('ALL');
  const [actionFilter, setActionFilter] = useState('ALL');

  const [sortField, setSortField] = useState<SortField>('created_at');
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc');
  const [currentPage, setCurrentPage] = useState(1);
  const [rowsPerPage, setRowsPerPage] = useState<number>(() => defaultPageSize);

  const [selectedLog, setSelectedLog] = useState<AuditLog | null>(null);

  const fetchLogs = useCallback(async () => {
    const request = ++generation.current;
    setIsLoading(true);
    setIsError(false);
    try {
      const data = await apiClient.getAuditLogs({ limit: 200 });
      if (request !== generation.current) return;
      setLogs(data || []);
      setHasLoaded(true);
      setLastUpdated(new Date());
    } catch (err) {
      if (request !== generation.current) return;
      console.error('Failed to fetch audit logs:', err);
      setIsError(true);
    } finally {
      if (request === generation.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchLogs();
    const timer = pollingInterval > 0 ? setInterval(() => { void fetchLogs(); }, pollingInterval * 1000) : undefined;
    return () => {
      if (timer) clearInterval(timer);
      generation.current++;
    };
  }, [fetchLogs, pollingInterval]);

  const entityOptions = useMemo(() => {
    return Array.from(new Set(logs.map(l => l.entity_type).filter(Boolean))).sort();
  }, [logs]);

  const actionOptions = useMemo(() => {
    return Array.from(new Set(logs.map(l => l.action).filter(Boolean))).sort();
  }, [logs]);

  const processedLogs = useMemo(() => {
    let result = [...logs];
    const q = searchQuery.trim().toLowerCase();
    if (q) {
      result = result.filter(log => {
        const summary = summarizeAuditDetails(log).toLowerCase();
        return (
          log.action.toLowerCase().includes(q) ||
          formatActionLabel(log.action).toLowerCase().includes(q) ||
          log.entity_type.toLowerCase().includes(q) ||
          log.entity_id.toLowerCase().includes(q) ||
          (log.operator_name || '').toLowerCase().includes(q) ||
          (log.ip_address || '').toLowerCase().includes(q) ||
          summary.includes(q)
        );
      });
    }

    if (severityFilter !== 'ALL') {
      result = result.filter(log => log.severity === severityFilter);
    }
    if (entityFilter !== 'ALL') {
      result = result.filter(log => log.entity_type === entityFilter);
    }
    if (actionFilter !== 'ALL') {
      result = result.filter(log => log.action === actionFilter);
    }

    result.sort((a, b) => {
      let cmp = 0;
      if (sortField === 'created_at') {
        const ta = Date.parse(a.created_at) || 0;
        const tb = Date.parse(b.created_at) || 0;
        cmp = ta === tb ? a.log_id - b.log_id : ta - tb;
      } else if (sortField === 'severity') {
        cmp = (SEVERITY_RANK[a.severity] || 0) - (SEVERITY_RANK[b.severity] || 0);
      } else if (sortField === 'action') {
        cmp = a.action.localeCompare(b.action);
      } else if (sortField === 'operator_name') {
        cmp = (a.operator_name || 'System Automated').localeCompare(b.operator_name || 'System Automated');
      }
      return sortOrder === 'asc' ? cmp : -cmp;
    });

    return result;
  }, [logs, searchQuery, severityFilter, entityFilter, actionFilter, sortField, sortOrder]);

  const counts = useMemo(() => {
    let info = 0;
    let warning = 0;
    let security = 0;
    for (const log of processedLogs) {
      if (log.severity === 'SECURITY') security += 1;
      else if (log.severity === 'WARNING') warning += 1;
      else info += 1;
    }
    return { matching: processedLogs.length, loaded: logs.length, info, warning, security };
  }, [processedLogs, logs.length]);

  const totalPages = Math.max(1, Math.ceil(processedLogs.length / rowsPerPage));
  useEffect(() => {
    setCurrentPage(page => Math.min(page, totalPages));
  }, [totalPages]);

  const paginatedLogs = useMemo(() => {
    const start = (currentPage - 1) * rowsPerPage;
    return processedLogs.slice(start, start + rowsPerPage);
  }, [processedLogs, currentPage, rowsPerPage]);

  const hasFilters = Boolean(searchQuery.trim()) || severityFilter !== 'ALL' || entityFilter !== 'ALL' || actionFilter !== 'ALL';

  const clearFilters = () => {
    setSearchQuery('');
    setSeverityFilter('ALL');
    setEntityFilter('ALL');
    setActionFilter('ALL');
    setCurrentPage(1);
  };

  const changePage = (nextPage: number) => {
    setCurrentPage(nextPage);
    resultsHeadingRef.current?.focus();
  };

  const toggleSort = (field: SortField) => {
    setCurrentPage(1);
    if (sortField === field) {
      setSortOrder(order => (order === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortField(field);
      setSortOrder(field === 'created_at' || field === 'severity' ? 'desc' : 'asc');
    }
  };

  const sortHeader = (field: SortField, label: string) => {
    const selected = sortField === field;
    const nextDirection = selected && sortOrder === 'asc' ? 'descending' : 'ascending';
    const Icon = selected ? (sortOrder === 'asc' ? ArrowUp : ArrowDown) : ArrowUpDown;
    return (
      <th scope="col" aria-sort={selected ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'} className="py-1 px-4">
        <button
          type="button"
          onClick={() => toggleSort(field)}
          aria-label={`Sort ${label} ${nextDirection}`}
          className="action-link"
        >
          {label}
          <Icon aria-hidden="true" className="w-4 h-4 shrink-0" />
        </button>
      </th>
    );
  };

  const handleExportCsv = () => {
    if (processedLogs.length === 0) return;
    const headers = ['log_id', 'created_at', 'severity', 'action', 'operator_name', 'entity_type', 'entity_id', 'ip_address', 'summary', 'details'];
    const lines = [
      headers.map(escapeCsvCell).join(','),
      ...processedLogs.map(log => [
        log.log_id,
        log.created_at,
        log.severity,
        log.action,
        log.operator_name || 'System Automated',
        log.entity_type,
        log.entity_id,
        log.ip_address || '',
        summarizeAuditDetails(log),
        JSON.stringify(log.details || {}),
      ].map(escapeCsvCell).join(',')),
    ];
    const blob = new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `ovalens-audit-logs-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const startOffset = (currentPage - 1) * rowsPerPage;
  const resultSummary = !hasLoaded && isLoading
    ? 'Loading audit events…'
    : isError && !hasLoaded
      ? 'Results unavailable'
      : processedLogs.length > 0
        ? `${(startOffset + 1).toLocaleString()}–${(startOffset + paginatedLogs.length).toLocaleString()} of ${processedLogs.length.toLocaleString()} ${processedLogs.length === 1 ? 'event' : 'events'}`
        : '0 events';

  return (
    <div className="space-y-6 pb-8 min-w-0" aria-busy={isLoading}>
      <header className="page-header">
        <div>
          <h1>Activity &amp; audit logs</h1>
          <p className="page-description">Immutable record of authentication events, batch milestones, scan corrections, and facility configuration updates.</p>
          <p className="refresh-status" role="status">
            {lastUpdated
              ? `Last refreshed ${lastUpdated.toLocaleTimeString('en-PH', { hour: '2-digit', minute: '2-digit' })}`
              : isLoading
                ? 'Loading audit records…'
                : 'No audit records loaded'}
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!hasLoaded || processedLogs.length === 0}
            className="secondary-action"
          >
            <Download aria-hidden="true" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={() => { void fetchLogs(); }}
            disabled={isLoading}
            className="secondary-action"
          >
            <RefreshCw className={`w-4 h-4 ${isLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
            {isLoading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </header>

      <div className="filter-panel">
        <div className="filter-toolbar">
          <div>
            <label htmlFor="audit-search">Search audit logs</label>
            <div className="relative">
              <Search aria-hidden="true" className="pointer-events-none w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                id="audit-search"
                type="search"
                maxLength={200}
                placeholder="Action, actor, entity ID, or IP"
                value={searchQuery}
                onChange={e => { setSearchQuery(e.target.value); setCurrentPage(1); }}
                className="w-full pl-10 pr-3 py-2.5 bg-card border border-input rounded-lg text-foreground hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors"
              />
            </div>
          </div>
          <div>
            <label htmlFor="audit-severity">Severity</label>
            <select
              id="audit-severity"
              value={severityFilter}
              onChange={e => { setSeverityFilter(e.target.value); setCurrentPage(1); }}
            >
              <option value="ALL">All severities</option>
              <option value="INFO">Info</option>
              <option value="WARNING">Warning</option>
              <option value="SECURITY">Security</option>
            </select>
          </div>
          <div>
            <label htmlFor="audit-entity">Entity type</label>
            <select
              id="audit-entity"
              value={entityFilter}
              onChange={e => { setEntityFilter(e.target.value); setCurrentPage(1); }}
            >
              <option value="ALL">All entities</option>
              {entityOptions.map(entity => (
                <option key={entity} value={entity}>{formatEntityLabel(entity)}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="audit-action">Action</label>
            <select
              id="audit-action"
              value={actionFilter}
              onChange={e => { setActionFilter(e.target.value); setCurrentPage(1); }}
            >
              <option value="ALL">All actions</option>
              {actionOptions.map(action => (
                <option key={action} value={action}>{formatActionLabel(action)}</option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {hasLoaded && (
        <dl className="summary-strip" aria-label="Audit log summary">
          <div>
            <dt>Matching events</dt>
            <dd>{counts.matching.toLocaleString()}</dd>
            <dd className="text-xs text-slate-500 mt-2">
              {hasFilters
                ? `Filtered from ${counts.loaded.toLocaleString()} loaded`
                : counts.loaded >= 200
                  ? 'Showing most recent 200 entries (API limit)'
                  : 'All loaded persisted entries'}
            </dd>
          </div>
          <div>
            <dt>Informational</dt>
            <dd>{counts.info.toLocaleString()}</dd>
            <dd className="text-xs text-slate-500 mt-2">Routine logins, batches, and backups</dd>
          </div>
          <div>
            <dt>Warnings &amp; overrides</dt>
            <dd>{counts.warning.toLocaleString()}</dd>
            <dd className="text-xs text-slate-500 mt-2">Manual scan edits and settings changes</dd>
          </div>
          <div>
            <dt>Security events</dt>
            <dd>{counts.security.toLocaleString()}</dd>
            <dd className="text-xs text-slate-500 mt-2">Failed sign-ins, role edits, and suspensions</dd>
          </div>
        </dl>
      )}

      <section aria-labelledby="audit-results-heading" className="space-y-3">
        <div className="section-header">
          <div>
            <h2 id="audit-results-heading" ref={resultsHeadingRef} tabIndex={-1} className="section-heading">Audit events</h2>
            <p role="status" className="text-sm text-slate-600 tabular-nums">
              {isLoading && hasLoaded ? 'Refreshing audit events… Previously loaded records remain visible.' : resultSummary}
            </p>
          </div>
          <div className="page-actions">
            {hasFilters && (
              <button type="button" onClick={clearFilters} className="action-link">
                <RotateCcw aria-hidden="true" />
                Clear filters
              </button>
            )}
            <div className="view-switch" role="group" aria-label="Audit log view">
              <button
                type="button"
                onClick={() => setViewMode('TABLE')}
                aria-pressed={viewMode === 'TABLE'}
                className="secondary-action"
              >
                <List aria-hidden="true" />
                Table
              </button>
              <button
                type="button"
                onClick={() => setViewMode('GRID')}
                aria-pressed={viewMode === 'GRID'}
                className="secondary-action"
              >
                <LayoutGrid aria-hidden="true" />
                Grid
              </button>
            </div>
          </div>
        </div>

        {isError && hasLoaded && (
          <p role="alert" className="feedback-warning">
            Audit logs could not be refreshed. Previously loaded records are shown and may be out of date. Use Refresh to try again.
          </p>
        )}

        {isError && !hasLoaded ? (
          <DataUnavailableState
            title="Audit log service offline"
            description="Unable to load audit records from PostgreSQL. Ensure the backend REST service is reachable."
            onRetry={fetchLogs}
            isRetrying={isLoading}
          />
        ) : !hasLoaded ? (
          <div role="status" aria-busy="true" className="fu-card p-5 sm:p-6 space-y-4">
            <p className="text-slate-600">Loading audit logs…</p>
            <div aria-hidden="true" className="space-y-3 animate-pulse">
              {[1, 2, 3, 4].map(row => <div key={row} className="h-11 bg-slate-100 rounded" />)}
            </div>
          </div>
        ) : processedLogs.length === 0 ? (
          <EmptyState
            title={hasFilters ? 'No matching audit logs' : 'No audit logs recorded'}
            description={hasFilters
              ? 'No audit records match your current search or filter criteria. Clear filters to view all recorded events.'
              : 'System events such as logins, batch transitions, and scan overrides will appear here once recorded.'}
            actionLabel={hasFilters ? 'Clear filters' : 'Refresh'}
            onAction={hasFilters ? clearFilters : fetchLogs}
          />
        ) : viewMode === 'TABLE' ? (
          <div className="bordered-table overflow-hidden">
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Audit logs table, scroll horizontally on smaller screens" aria-busy={isLoading}>
              <table className="w-full min-w-[1040px] text-left">
                <thead>
                  <tr>
                    {sortHeader('created_at', 'Timestamp')}
                    {sortHeader('severity', 'Severity')}
                    {sortHeader('action', 'Action')}
                    {sortHeader('operator_name', 'Actor')}
                    <th scope="col">Target entity</th>
                    <th scope="col">Summary</th>
                    <th scope="col" className="text-right"><span className="sr-only">Inspect</span></th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedLogs.map(log => {
                    const formattedTime = formatTimestamp(log.created_at);
                    return (
                      <tr
                        key={log.log_id}
                        className="table-row-hover cursor-pointer"
                        onClick={event => {
                          event.currentTarget.querySelector('button')?.focus();
                          setSelectedLog(log);
                        }}
                      >
                        <td className="text-slate-600 whitespace-nowrap">
                          <time dateTime={log.created_at}>{formattedTime}</time>
                        </td>
                        <td><Badge type="severity" value={log.severity} /></td>
                        <th scope="row" className="font-medium text-foreground normal-case">
                          <span className="block">{formatActionLabel(log.action)}</span>
                          <span className="block text-xs font-normal text-slate-500">{log.action}</span>
                        </th>
                        <td>
                          <span className="block font-medium text-foreground max-w-52 [overflow-wrap:anywhere]">
                            {log.operator_name || 'System Automated'}
                          </span>
                          {log.ip_address && (
                            <span className="block text-xs text-slate-500 font-mono">{log.ip_address}</span>
                          )}
                        </td>
                        <td>
                          <span className="block text-sm text-foreground">{formatEntityLabel(log.entity_type)}</span>
                          <span className="block text-xs font-mono text-slate-500 max-w-44 [overflow-wrap:anywhere]">{log.entity_id}</span>
                        </td>
                        <td className="text-slate-600 max-w-xs [overflow-wrap:anywhere]">
                          {summarizeAuditDetails(log)}
                        </td>
                        <td className="text-right">
                          <button
                            type="button"
                            onClick={event => {
                              event.stopPropagation();
                              setSelectedLog(log);
                            }}
                            aria-label={`Inspect audit event #${log.log_id}: ${formatActionLabel(log.action)}`}
                            className="secondary-action"
                          >
                            Inspect
                            <ChevronRight aria-hidden="true" />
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
          <div className="scan-grid" aria-busy={isLoading}>
            {paginatedLogs.map(log => {
              const formattedTime = formatTimestamp(log.created_at);
              return (
                <button
                  key={log.log_id}
                  type="button"
                  onClick={() => setSelectedLog(log)}
                  aria-label={`Inspect audit event #${log.log_id}: ${formatActionLabel(log.action)}`}
                  className="fu-card p-5 text-left min-w-0 flex flex-col gap-3 hover:border-slate-400 transition-colors"
                >
                  <span className="flex items-center justify-between gap-2 w-full">
                    <Badge type="severity" value={log.severity} size="sm" />
                    <span className="text-xs text-slate-500 tabular-nums">#{log.log_id}</span>
                  </span>
                  <span className="min-w-0 block">
                    <span className="block text-base font-semibold text-foreground [overflow-wrap:anywhere]">
                      {formatActionLabel(log.action)}
                    </span>
                    <span className="block text-xs text-slate-500 mt-0.5 [overflow-wrap:anywhere]">
                      {formatEntityLabel(log.entity_type)} · {log.entity_id}
                    </span>
                  </span>
                  <span className="text-sm text-slate-600 [overflow-wrap:anywhere]">
                    {summarizeAuditDetails(log)}
                  </span>
                  <span className="mt-auto pt-3 border-t border-border flex items-center justify-between gap-2 w-full text-xs">
                    <span className="text-slate-600 [overflow-wrap:anywhere]">
                      {log.operator_name || 'System Automated'} · <time dateTime={log.created_at}>{formattedTime}</time>
                    </span>
                    <span className="inline-flex items-center gap-1 font-medium text-brand shrink-0" aria-hidden="true">
                      Inspect <ChevronRight aria-hidden="true" className="w-4 h-4" />
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {hasLoaded && processedLogs.length > 0 && (
          <nav aria-label="Audit logs pagination" className="table-pagination">
            <div className="table-pagination-meta">
              <span>Showing {paginatedLogs.length} of {processedLogs.length} events</span>
              <label htmlFor="audit-per-page" className="text-xs">Events per page:</label>
              <select
                id="audit-per-page"
                aria-label="Events per page"
                value={rowsPerPage}
                onChange={e => { setRowsPerPage(Number(e.target.value)); setCurrentPage(1); }}
                className="select-compact bg-card border border-border rounded-md text-foreground hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/20 transition-colors cursor-pointer"
              >
                <option value={10}>10</option>
                <option value={20}>20</option>
                <option value={25}>25</option>
                <option value={50}>50</option>
              </select>
            </div>
            <div className="table-pagination-controls">
              <button
                type="button"
                onClick={() => changePage(Math.max(1, currentPage - 1))}
                aria-label="Previous page"
                disabled={currentPage === 1}
                className="secondary-action"
              >
                <ChevronLeft aria-hidden="true" />
              </button>
              <span className="table-pagination-page" aria-live="polite">Page {currentPage} of {totalPages}</span>
              <button
                type="button"
                onClick={() => changePage(Math.min(totalPages, currentPage + 1))}
                aria-label="Next page"
                disabled={currentPage >= totalPages}
                className="secondary-action"
              >
                <ChevronRight aria-hidden="true" />
              </button>
            </div>
          </nav>
        )}
      </section>

      <Sheet
        isOpen={selectedLog !== null}
        onClose={() => setSelectedLog(null)}
        title={selectedLog ? `Audit event #${selectedLog.log_id}` : 'Audit event details'}
        description={selectedLog ? formatTimestamp(selectedLog.created_at) : undefined}
      >
        {selectedLog && (
          <div className="min-w-0 space-y-5 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge type="severity" value={selectedLog.severity} size="sm" />
              <span className="text-xs font-mono text-slate-600">{selectedLog.action}</span>
            </div>

            <section className="space-y-2 border-t border-border pt-4" aria-labelledby="audit-summary-heading">
              <h4 id="audit-summary-heading" className="font-semibold">Event summary</h4>
              <p className="text-slate-600 [overflow-wrap:anywhere]">{summarizeAuditDetails(selectedLog)}</p>
            </section>

            <section className="space-y-2 border-t border-border pt-4" aria-labelledby="audit-metadata-heading">
              <h4 id="audit-metadata-heading" className="font-semibold">Recorded metadata</h4>
              <dl className="border border-border rounded-lg divide-y divide-border bg-card">
                <div className="px-4 py-3 flex justify-between gap-4">
                  <dt className="text-slate-500">Action</dt>
                  <dd className="font-medium text-foreground text-right">{formatActionLabel(selectedLog.action)}</dd>
                </div>
                <div className="px-4 py-3 flex justify-between gap-4">
                  <dt className="text-slate-500">Actor</dt>
                  <dd className="font-medium text-foreground text-right [overflow-wrap:anywhere]">{selectedLog.operator_name || 'System Automated'}</dd>
                </div>
                {selectedLog.user_id && (
                  <div className="px-4 py-3 flex justify-between gap-4">
                    <dt className="text-slate-500">User ID</dt>
                    <dd className="font-mono text-xs text-slate-600 text-right [overflow-wrap:anywhere]">{selectedLog.user_id}</dd>
                  </div>
                )}
                <div className="px-4 py-3 flex justify-between gap-4">
                  <dt className="text-slate-500">Entity type</dt>
                  <dd className="font-medium text-foreground text-right">{formatEntityLabel(selectedLog.entity_type)}</dd>
                </div>
                <div className="px-4 py-3 flex justify-between gap-4">
                  <dt className="text-slate-500">Entity ID</dt>
                  <dd className="font-mono text-xs text-slate-600 text-right [overflow-wrap:anywhere]">{selectedLog.entity_id}</dd>
                </div>
                <div className="px-4 py-3 flex justify-between gap-4">
                  <dt className="text-slate-500">Source IP</dt>
                  <dd className="font-mono text-xs text-slate-600 text-right">{selectedLog.ip_address || 'Not recorded'}</dd>
                </div>
                <div className="px-4 py-3 flex justify-between gap-4">
                  <dt className="text-slate-500">Recorded at</dt>
                  <dd className="text-slate-600 text-right">
                    <time dateTime={selectedLog.created_at}>{formatTimestamp(selectedLog.created_at)}</time>
                  </dd>
                </div>
              </dl>
            </section>

            <section className="space-y-2 border-t border-border pt-4" aria-labelledby="audit-payload-heading">
              <h4 id="audit-payload-heading" className="font-semibold">Recorded payload</h4>
              <pre className="p-3.5 rounded-lg border border-border bg-slate-50 text-xs font-mono text-foreground overflow-x-auto leading-relaxed">
                {JSON.stringify(selectedLog.details || {}, null, 2)}
              </pre>
            </section>
          </div>
        )}
      </Sheet>
    </div>
  );
};

export default AuditLogsPage;
