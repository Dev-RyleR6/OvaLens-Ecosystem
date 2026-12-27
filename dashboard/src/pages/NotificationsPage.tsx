import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertOctagon,
  AlertTriangle,
  ArrowUpRight,
  Bell,
  CalendarClock,
  Check,
  CheckCheck,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Radio,
  RefreshCw,
  Search,
  ShieldAlert,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import { EmptyState } from '../components/ui/EmptyState';
import { useAuth } from '../context/AuthContext';
import { usePreferences } from '../hooks/usePreferences';
import type { NotificationCategory, NotificationItem, NotificationSeverity } from '../types';

const CATEGORY_LABELS: Record<NotificationCategory, string> = {
  MILESTONE: 'Milestone',
  REVIEW: 'Review',
  DEVICE: 'Device',
  DEFECT: 'Defect',
  ACCOUNTABILITY: 'Accountability',
  ADAPT: 'Adapt',
};

const SEVERITY_LABELS: Record<NotificationSeverity, string> = {
  error: 'Critical',
  warning: 'Warning',
  info: 'Info',
};

const SEVERITY_BADGE_CLASSES: Record<NotificationSeverity, string> = {
  error: 'status-badge status-small status-danger',
  warning: 'status-badge status-small status-warning',
  info: 'status-badge status-small status-brand',
};

const DERIVED_ID_PREFIXES = ['milestone:', 'defect:', 'accountability:', 'review:', 'device:'];

function isPersistentAdaptAlert(item: NotificationItem): boolean {
  return !DERIVED_ID_PREFIXES.some(prefix => item.notification_id.startsWith(prefix));
}

function formatAlertDate(iso: string): string {
  const parsed = Date.parse(iso);
  if (!Number.isFinite(parsed)) return '';
  return new Date(parsed).toLocaleString('en-PH', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export const NotificationsPage: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { pollingInterval, defaultPageSize } = usePreferences();

  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isError, setIsError] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [isMarkingAll, setIsMarkingAll] = useState(false);

  const [searchQuery, setSearchQuery] = useState('');
  const [readFilter, setReadFilter] = useState<'ALL' | 'UNREAD' | 'READ'>('ALL');
  const [categoryFilter, setCategoryFilter] = useState<'ALL' | NotificationCategory>('ALL');
  const [severityFilter, setSeverityFilter] = useState<'ALL' | NotificationSeverity>('ALL');
  const [rowsPerPage, setRowsPerPage] = useState<number>(() => defaultPageSize);
  const [currentPage, setCurrentPage] = useState(1);

  const canResolveAdapt = user?.role === 'ADMIN' || user?.role === 'MANAGER';

  const fetchNotifications = useCallback(async (background = false) => {
    if (background) {
      setIsRefreshing(true);
    } else {
      setIsLoading(true);
    }
    try {
      const feed = await apiClient.getNotifications();
      setItems(feed.items);
      setUnreadCount(feed.unread_count);
      setIsError(false);
    } catch {
      setIsError(true);
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void fetchNotifications(false);
    const onUpdated = () => { void fetchNotifications(true); };
    window.addEventListener('ovalens:notifications-updated', onUpdated);
    const timer = pollingInterval > 0
      ? setInterval(() => { void fetchNotifications(true); }, pollingInterval * 1000)
      : undefined;
    return () => {
      window.removeEventListener('ovalens:notifications-updated', onUpdated);
      if (timer) clearInterval(timer);
    };
  }, [pollingInterval, fetchNotifications]);

  const counts = useMemo(() => {
    let critical = 0;
    let warning = 0;
    for (const item of items) {
      if (item.severity === 'error') critical += 1;
      else if (item.severity === 'warning') warning += 1;
    }
    return { total: items.length, unread: unreadCount, critical, warning };
  }, [items, unreadCount]);

  const filteredItems = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return items.filter(item => {
      if (readFilter === 'UNREAD' && item.is_read) return false;
      if (readFilter === 'READ' && !item.is_read) return false;
      if (categoryFilter !== 'ALL' && item.category !== categoryFilter) return false;
      if (severityFilter !== 'ALL' && item.severity !== severityFilter) return false;
      if (!query) return true;
      return (
        item.title.toLowerCase().includes(query)
        || item.message.toLowerCase().includes(query)
        || (item.entity_id ?? '').toLowerCase().includes(query)
        || CATEGORY_LABELS[item.category].toLowerCase().includes(query)
      );
    });
  }, [items, searchQuery, readFilter, categoryFilter, severityFilter]);

  const hasFilters = Boolean(
    searchQuery.trim() || readFilter !== 'ALL' || categoryFilter !== 'ALL' || severityFilter !== 'ALL'
  );

  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, readFilter, categoryFilter, severityFilter, rowsPerPage]);

  const totalPages = Math.max(1, Math.ceil(filteredItems.length / rowsPerPage));
  const safePage = Math.min(currentPage, totalPages);
  const paginatedItems = useMemo(
    () => filteredItems.slice((safePage - 1) * rowsPerPage, safePage * rowsPerPage),
    [filteredItems, safePage, rowsPerPage],
  );

  const handleMarkRead = async (item: NotificationItem) => {
    if (item.is_read || busyId) return;
    setActionError(null);
    setBusyId(item.notification_id);
    setItems(prev => prev.map(entry => (
      entry.notification_id === item.notification_id ? { ...entry, is_read: true } : entry
    )));
    setUnreadCount(prev => Math.max(0, prev - 1));
    try {
      await apiClient.markNotificationRead(item.notification_id);
      window.dispatchEvent(new CustomEvent('ovalens:notifications-updated'));
    } catch {
      setActionError('Could not update notification read state.');
      void fetchNotifications(true);
    } finally {
      setBusyId(null);
    }
  };

  const handleOpenTarget = async (item: NotificationItem) => {
    if (!item.is_read) {
      await handleMarkRead(item);
    }
    navigate(item.href || '/');
  };

  const handleMarkAllRead = async () => {
    if (isMarkingAll || unreadCount === 0) return;
    setActionError(null);
    setIsMarkingAll(true);
    try {
      await apiClient.markAllNotificationsRead();
      setItems(prev => prev.map(entry => ({ ...entry, is_read: true })));
      setUnreadCount(0);
      window.dispatchEvent(new CustomEvent('ovalens:notifications-updated'));
    } catch {
      setActionError('Could not mark all notifications as read.');
      void fetchNotifications(true);
    } finally {
      setIsMarkingAll(false);
    }
  };

  const handleResolveAdapt = async (item: NotificationItem) => {
    if (!canResolveAdapt || busyId) return;
    setActionError(null);
    setBusyId(item.notification_id);
    try {
      await apiClient.resolveAdaptNotification(item.notification_id);
      setItems(prev => prev.filter(entry => entry.notification_id !== item.notification_id));
      if (!item.is_read) {
        setUnreadCount(prev => Math.max(0, prev - 1));
      }
      window.dispatchEvent(new CustomEvent('ovalens:notifications-updated'));
    } catch {
      setActionError(`Could not resolve alert "${item.title}".`);
      void fetchNotifications(true);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6" aria-busy={isRefreshing}>
      <header className="page-header">
        <div>
          <h1>Notifications</h1>
          <p className="page-description">
            Active operational alerts for Day 10 candling milestones, review queues, device health, and hatchery warnings.
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="secondary-action"
            onClick={() => { void fetchNotifications(true); }}
            disabled={isRefreshing}
          >
            <RefreshCw className={isRefreshing ? 'animate-spin' : undefined} aria-hidden="true" />
            <span>{isRefreshing ? 'Refreshing…' : 'Refresh'}</span>
          </button>
          <button
            type="button"
            className="primary-action"
            onClick={() => { void handleMarkAllRead(); }}
            disabled={unreadCount === 0 || isMarkingAll}
          >
            <CheckCheck aria-hidden="true" />
            <span>{isMarkingAll ? 'Marking…' : 'Mark all read'}</span>
          </button>
        </div>
      </header>

      <dl className="fu-card overflow-hidden summary-strip" aria-label="Notification summary">
        <div>
          <dt className="text-xs font-medium">Active alerts</dt>
          <dd>{counts.total}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium">Unread</dt>
          <dd className={counts.unread > 0 ? 'text-brand' : undefined}>{counts.unread}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium">Critical</dt>
          <dd className={counts.critical > 0 ? 'text-red-700' : undefined}>{counts.critical}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium">Warnings</dt>
          <dd className={counts.warning > 0 ? 'text-amber-800' : undefined}>{counts.warning}</dd>
        </div>
      </dl>

      <section className="filter-panel" aria-label="Filter notifications">
        <div className="filter-toolbar">
          <div>
            <label htmlFor="notif-search" className="text-xs text-slate-600">Search</label>
            <div className="relative">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true" />
              <input
                id="notif-search"
                type="search"
                value={searchQuery}
                onChange={event => setSearchQuery(event.target.value)}
                placeholder="Search title, batch, station, or alert…"
                className="w-full min-h-11 border border-[var(--input)] rounded-lg pl-9 pr-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label htmlFor="notif-read-filter" className="text-xs text-slate-600">Status</label>
            <select
              id="notif-read-filter"
              value={readFilter}
              onChange={event => setReadFilter(event.target.value as 'ALL' | 'UNREAD' | 'READ')}
              className="min-h-11 text-sm"
            >
              <option value="ALL">All alerts</option>
              <option value="UNREAD">Unread only</option>
              <option value="READ">Read</option>
            </select>
          </div>

          <div>
            <label htmlFor="notif-category-filter" className="text-xs text-slate-600">Category</label>
            <select
              id="notif-category-filter"
              value={categoryFilter}
              onChange={event => setCategoryFilter(event.target.value as 'ALL' | NotificationCategory)}
              className="min-h-11 text-sm"
            >
              <option value="ALL">All categories</option>
              <option value="MILESTONE">Milestone</option>
              <option value="REVIEW">Review</option>
              <option value="DEVICE">Device</option>
              <option value="DEFECT">Defect</option>
              <option value="ACCOUNTABILITY">Accountability</option>
              <option value="ADAPT">Adapt</option>
            </select>
          </div>

          <div>
            <label htmlFor="notif-severity-filter" className="text-xs text-slate-600">Severity</label>
            <select
              id="notif-severity-filter"
              value={severityFilter}
              onChange={event => setSeverityFilter(event.target.value as 'ALL' | NotificationSeverity)}
              className="min-h-11 text-sm"
            >
              <option value="ALL">All severities</option>
              <option value="error">Critical</option>
              <option value="warning">Warning</option>
              <option value="info">Info</option>
            </select>
          </div>
        </div>
      </section>

      {actionError && (
        <p role="alert" className="feedback-warning text-sm">
          {actionError}
        </p>
      )}

      {isError && items.length === 0 ? (
        <DataUnavailableState
          title="Notifications unavailable"
          description="Could not load active operational alerts from the backend."
          onRetry={() => { void fetchNotifications(false); }}
          isRetrying={isRefreshing}
        />
      ) : isLoading ? (
        <div className="fu-card p-8 text-center text-sm text-slate-500" role="status">
          Loading active notifications…
        </div>
      ) : filteredItems.length === 0 ? (
        <EmptyState
          icon={Bell}
          title={hasFilters ? 'No matching alerts' : 'All caught up'}
          description={
            hasFilters
              ? 'No active notifications match the current filters.'
              : 'There are no active milestone, review, device, or operational warnings right now.'
          }
          actionLabel={hasFilters ? 'Clear filters' : undefined}
          onAction={
            hasFilters
              ? () => {
                  setSearchQuery('');
                  setReadFilter('ALL');
                  setCategoryFilter('ALL');
                  setSeverityFilter('ALL');
                }
              : undefined
          }
        />
      ) : (
        <section className="fu-card overflow-hidden" aria-label="Operational alert list">
          <ul className="divide-y divide-border">
            {paginatedItems.map(item => {
              const Icon = item.category === 'ACCOUNTABILITY'
                ? ShieldAlert
                : item.category === 'DEVICE'
                  ? Cpu
                  : item.category === 'ADAPT'
                    ? Radio
                    : item.severity === 'error'
                      ? AlertOctagon
                      : item.severity === 'warning'
                        ? AlertTriangle
                        : CalendarClock;
              const iconColor = item.severity === 'error'
                ? 'text-red-600'
                : item.severity === 'warning'
                  ? 'text-amber-600'
                  : 'text-brand';
              const isBusy = busyId === item.notification_id;
              const resolvable = canResolveAdapt && isPersistentAdaptAlert(item);

              return (
                <li
                  key={item.notification_id}
                  className={`px-4 py-3.5 sm:px-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 transition-colors hover:bg-slate-50/70 ${item.is_read ? '' : 'bg-maroon-50/50'}`}
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <Icon className={`w-4 h-4 shrink-0 mt-1 ${iconColor}`} aria-hidden="true" />
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {!item.is_read && <span className="w-2 h-2 rounded-full bg-[#800000] shrink-0" aria-label="Unread" />}
                        <span className={`text-sm ${item.is_read ? 'font-medium text-foreground' : 'font-semibold text-foreground'}`}>
                          {item.title}
                        </span>
                        <span className={SEVERITY_BADGE_CLASSES[item.severity]}>
                          {SEVERITY_LABELS[item.severity]}
                        </span>
                        <span className="status-badge status-small status-neutral">
                          {CATEGORY_LABELS[item.category]}
                        </span>
                      </div>
                      <p className="text-xs sm:text-sm text-slate-600 leading-relaxed max-w-prose">
                        {item.message}
                      </p>
                      <p className="text-xs text-slate-500 tabular-nums">
                        {formatAlertDate(item.created_at)}
                        {item.entity_id ? ` · ${item.entity_id}` : ''}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0 pl-7 sm:pl-0">
                    {!item.is_read && (
                      <button
                        type="button"
                        onClick={() => { void handleMarkRead(item); }}
                        disabled={isBusy}
                        className="secondary-action text-xs px-3 min-h-11"
                      >
                        <Check className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Mark read</span>
                      </button>
                    )}
                    {resolvable && (
                      <button
                        type="button"
                        onClick={() => { void handleResolveAdapt(item); }}
                        disabled={isBusy}
                        className="secondary-action text-xs px-3 min-h-11"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Resolve</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => { void handleOpenTarget(item); }}
                      disabled={isBusy}
                      className="secondary-action text-xs px-3 min-h-11 text-brand border-[var(--maroon-border)]"
                    >
                      <span>Open</span>
                      <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
          <nav aria-label="Notifications pagination" className="table-pagination px-4 py-3 sm:px-5">
            <div className="table-pagination-meta">
              <span className="tabular-nums">
                Showing {paginatedItems.length} of {filteredItems.length} alert{filteredItems.length === 1 ? '' : 's'}
              </span>
              <label htmlFor="notifications-per-page" className="text-xs">Alerts per page:</label>
              <select
                id="notifications-per-page"
                aria-label="Alerts per page"
                value={rowsPerPage}
                onChange={e => setRowsPerPage(Number(e.target.value))}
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
                onClick={() => setCurrentPage(Math.max(1, safePage - 1))}
                aria-label="Previous page"
                disabled={safePage === 1}
                className="secondary-action"
              >
                <ChevronLeft aria-hidden="true" />
              </button>
              <span className="table-pagination-page" aria-live="polite">
                Page {safePage} of {totalPages}
              </span>
              <button
                type="button"
                onClick={() => setCurrentPage(Math.min(totalPages, safePage + 1))}
                aria-label="Next page"
                disabled={safePage >= totalPages}
                className="secondary-action"
              >
                <ChevronRight aria-hidden="true" />
              </button>
            </div>
          </nav>
        </section>
      )}
    </div>
  );
};
