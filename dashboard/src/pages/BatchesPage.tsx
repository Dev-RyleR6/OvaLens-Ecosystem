import { Link, useSearchParams } from 'react-router-dom';
import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import {
  Plus,
  Search,
  Download,
  Layers,
  ChevronRight,
  ChevronLeft,
  FastForward,
  Clock,
  User,
  Zap,
  FileText,
  List,
  LayoutGrid,
  ArrowUpDown,
  ChevronDown,
  ShieldCheck,
  RotateCcw,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { BatchInventory, BatchSummary, BreedItem, DuckBreed, BatchStage, CandlingSession } from '../types';
import { useAuth } from '../context/AuthContext';
import { ActionsMenu } from '../components/ActionsMenu';
import { SessionThroughput } from '../components/SessionThroughput';
import { formatReadableDuration, formatRunDuration, formatRunTimeWindow, summarizeRunDurations } from '../utils/sessionMetrics';
import { BatchIncubationStatus } from '../components/BatchIncubationStatus';
import { BatchProgressTimeline } from '../components/BatchProgressTimeline';
import { BreedSelect } from '../components/BreedSelect';
import { Dialog } from '../components/ui/dialog';
import { Sheet } from '../components/ui/sheet';
import { CandlingCertificateModal } from '../components/CandlingCertificateModal';
import { BatchAnalyticsModal } from '../components/BatchAnalyticsModal';
import { FinalizeHatchModal } from '../components/FinalizeHatchModal';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import { EmptyState } from '../components/ui/EmptyState';
import { ConfirmationModal } from '../components/ui/ConfirmationModal';
import { usePreferences } from '../hooks/usePreferences';
import { Activity, Trash2, CheckCircle2, RefreshCw } from 'lucide-react';

function escapeCsvCell(value: unknown): string {
  const str = String(value ?? '');
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
  return `"${safe.replace(/"/g, '""')}"`;
}

type ViewMode = 'TABLE' | 'GRID';
type SortField = 'batch_code' | 'set_date' | 'initial_egg_count' | 'fertility_rate';
type SortOrder = 'asc' | 'desc';

export const BatchesPage: React.FC = () => {
  const { user } = useAuth();
  const canManage = user?.role === 'ADMIN' || user?.role === 'MANAGER';
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedBatch = searchParams.get("batch");
  const handledRequestedBatch = useRef<string | null>(null);
  const { pollingInterval, defaultPageSize } = usePreferences();
  const batchRequest = useRef(0);
  const [actionError, setActionError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [sessionError, setSessionError] = useState(false);
  const [isSessionLoading, setIsSessionLoading] = useState(false);
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isError, setIsError] = useState<boolean>(false);
  const [viewMode, setViewMode] = useState<ViewMode>(() => window.matchMedia('(max-width: 639px)').matches ? 'GRID' : 'TABLE');
  const [filtersExpanded, setFiltersExpanded] = useState(() => window.matchMedia('(min-width: 640px)').matches);
  const [searchQuery, setSearchQuery] = useState('');
  const [breedFilter, setBreedFilter] = useState<string>('ALL');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [stageFilter, setStageFilter] = useState<string>('ALL');

  // Sorting & Pagination
  const [sortField, setSortField] = useState<SortField>('set_date');
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc');
  const [currentPage, setCurrentPage] = useState(1);
  const [rowsPerPage, setRowsPerPage] = useState<number>(() => defaultPageSize);
  const [selectedBatchIds, setSelectedBatchIds] = useState<string[]>([]);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [isDrawerOpen, setIsDrawerOpen] = useState(false);
  const [selectedBatch, setSelectedBatch] = useState<BatchSummary | null>(null);
  const [batchSessions, setBatchSessions] = useState<CandlingSession[]>([]);
  const [batchInventory, setBatchInventory] = useState<BatchInventory | null>(null);
  const [isInventoryLoading, setIsInventoryLoading] = useState(false);
  const [recheckReason, setRecheckReason] = useState('');
  const [isUpdatingRecheck, setIsUpdatingRecheck] = useState(false);
  const [isAdvancing, setIsAdvancing] = useState(false);
  const [isCertificateOpen, setIsCertificateOpen] = useState(false);
  const [certificateBatch, setCertificateBatch] = useState<BatchSummary | null>(null);

  // New Analytics & Finalize Modals
  const [isAnalyticsOpen, setIsAnalyticsOpen] = useState(false);
  const [analyticsBatchId, setAnalyticsBatchId] = useState<string | null>(null);
  const [isFinalizeOpen, setIsFinalizeOpen] = useState(false);
  const [finalizeBatch, setFinalizeBatch] = useState<BatchSummary | null>(null);
  const [milestoneMsg, setMilestoneMsg] = useState<string | null>(null);
  const [isCheckingMilestones, setIsCheckingMilestones] = useState(false);
  const [penoyUnitPrice, setPenoyUnitPrice] = useState(14.0);
  const [isExportingCsv, setIsExportingCsv] = useState(false);
  const [deleteTargets, setDeleteTargets] = useState<BatchSummary[]>([]);
  const [isDeletingBatches, setIsDeletingBatches] = useState(false);

  // New Batch Form State
  const [batchCode, setBatchCode] = useState('');
  const [breed, setBreed] = useState<DuckBreed>('KAYUMANGGI');
  const [breeds, setBreeds] = useState<BreedItem[]>([
    { breed_code: 'KAYUMANGGI', display_name: 'IP-Kayumanggi', is_active: true },
    { breed_code: 'ITIM', display_name: 'IP-Itim', is_active: true },
    { breed_code: 'KHAKI', display_name: 'IP-Khaki', is_active: true },
  ]);
  const [showAddBreed, setShowAddBreed] = useState(false);
  const [newBreedCode, setNewBreedCode] = useState('');
  const [newBreedName, setNewBreedName] = useState('');
  const [breedError, setBreedError] = useState('');
  const [isAddingBreed, setIsAddingBreed] = useState(false);
  const [breedToDelete, setBreedToDelete] = useState<BreedItem | null>(null);
  const [isDeletingBreed, setIsDeletingBreed] = useState(false);
  const defaultBreedCodes = useMemo(() => new Set(['KAYUMANGGI', 'ITIM', 'KHAKI']), []);
  const customBreeds = useMemo(
    () => breeds.filter((item) => !defaultBreedCodes.has(item.breed_code)),
    [breeds, defaultBreedCodes],
  );
  const handleConfirmDeleteBreed = async () => {
    if (!breedToDelete) return;
    const code = breedToDelete.breed_code;
    setIsDeletingBreed(true);
    setBreedError('');
    try {
      await apiClient.deleteBreed(code);
      setBreeds((prev) => {
        const next = prev.filter((item) => item.breed_code !== code);
        if (breed === code) {
          setBreed((next[0]?.breed_code || 'KAYUMANGGI') as DuckBreed);
        }
        return next;
      });
      if (breedFilter === code) {
        setBreedFilter('ALL');
      }
      setBreedToDelete(null);
    } catch (err: any) {
      setBreedError(err?.response?.data?.detail || 'Could not delete breed. It may still be in use by a batch.');
      setBreedToDelete(null);
    } finally {
      setIsDeletingBreed(false);
    }
  };
  const formatBreed = useCallback(
    (code: string) => breeds.find((item) => item.breed_code === code)?.display_name || code,
    [breeds],
  );
  const handleAddBreed = async () => {
    const code = newBreedCode.trim().toUpperCase().replace(/[^A-Z0-9_]+/g, '_').replace(/^_+|_+$/g, '');
    const name = newBreedName.trim();
    if (code.length < 2 || name.length < 2) {
      setBreedError('Enter a breed code and display name (at least 2 characters each).');
      return;
    }
    setIsAddingBreed(true);
    setBreedError('');
    try {
      const created = await apiClient.createBreed({ breed_code: code, display_name: name });
      setBreeds((prev) => (prev.some((b) => b.breed_code === created.breed_code) ? prev : [...prev, created]));
      setBreed(created.breed_code);
      setNewBreedCode('');
      setNewBreedName('');
      setShowAddBreed(false);
    } catch (err: any) {
      setBreedError(err?.response?.data?.detail || 'Could not add breed. Check your permissions and try again.');
    } finally {
      setIsAddingBreed(false);
    }
  };
  const [incubatorId, setIncubatorId] = useState('INCUBATOR-A1');
  const [initialCount, setInitialCount] = useState(500);
  const [setDate, setSetDate] = useState(() => {
    const today = new Date();
    return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  });
  const [notes, setNotes] = useState('');

  const fetchBatches = useCallback(async (background = false) => {
    const request = ++batchRequest.current;
    if (!background) setIsLoading(true);
    setIsError(false);
    try {
      const data = await apiClient.getAllBatches();
      if (request !== batchRequest.current) return;
      setBatches(data || []);
      setSelectedBatch(current => current ? data.find(batch => batch.batch_id === current.batch_id) ?? current : null);
      setSelectedBatchIds(prev => prev.filter(id => (data || []).some(batch => batch.batch_id === id)));
    } catch (err) {
      if (request !== batchRequest.current) return;
      console.error('Failed to fetch batches:', err);
      setIsError(true);
    } finally {
      if (request === batchRequest.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchBatches();
    apiClient.getBreeds().then((list) => {
      if (Array.isArray(list) && list.length > 0) setBreeds(list);
    }).catch(() => {});
    const timer = pollingInterval > 0 ? setInterval(() => { void fetchBatches(true); }, pollingInterval * 1000) : undefined;
    return () => { clearInterval(timer); batchRequest.current++; };
  }, [fetchBatches, pollingInterval]);

  useEffect(() => {
    let active = true;
    apiClient.getSettings()
      .then((settings) => {
        const price = Number(settings?.penoy_unit_price_php ?? settings?.penoy_unit_price);
        if (active && Number.isFinite(price) && price >= 0) {
          setPenoyUnitPrice(price);
        }
      })
      .catch(() => {
        // Fallback to default ₱14.00 if settings cannot be fetched.
      });
    return () => { active = false; };
  }, []);

  const selectedBatchId = selectedBatch?.batch_id;
  useEffect(() => {
    if (!isDrawerOpen || !selectedBatchId) return;
    setBatchSessions([]);
    setBatchInventory(null);
    setSessionError(false);
    setIsSessionLoading(true);
    setIsInventoryLoading(true);
    let active = true, busy = false;
    const refreshSessions = async () => {
      if (busy) return;
      busy = true;
      try {
        const [sessions, inventory] = await Promise.all([
          apiClient.getSessions(selectedBatchId),
          apiClient.getBatchInventory(selectedBatchId).catch(() => null),
        ]);
        if (active) {
          setBatchSessions(sessions);
          if (inventory) setBatchInventory(inventory);
          setSessionError(false);
        }
      } catch {
        if (active) setSessionError(true);
      } finally {
        busy = false;
        if (active) {
          setIsSessionLoading(false);
          setIsInventoryLoading(false);
        }
      }
    };
    void refreshSessions();
    const timer = pollingInterval > 0 ? setInterval(() => { void refreshSessions(); }, pollingInterval * 1000) : undefined;
    return () => { active = false; clearInterval(timer); };
  }, [isDrawerOpen, selectedBatchId, pollingInterval]);

  const handleSelectBatch = (b: BatchSummary) => {
    setSelectedBatch(b);
    setIsDrawerOpen(true);
    setBatchSessions([]);
    setBatchInventory(null);
    setRecheckReason('');
    setActionError(null);
    setSessionError(false);
  };

  const handleRecheckAction = async (action: 'REQUEST' | 'RESOLVE') => {
    if (!selectedBatch || isUpdatingRecheck) return;
    setIsUpdatingRecheck(true);
    setActionError(null);
    try {
      const updated = await apiClient.recheckBatch(selectedBatch.batch_id, {
        action,
        reason: action === 'REQUEST' ? (recheckReason.trim() || 'Classification double-check requested by supervisor.') : undefined,
      });
      const updatedSummary: BatchSummary = { ...selectedBatch, ...updated };
      setSelectedBatch(updatedSummary);
      setRecheckReason('');
      const inv = await apiClient.getBatchInventory(selectedBatch.batch_id).catch(() => null);
      if (inv) setBatchInventory(inv);
      void fetchBatches(true);
    } catch {
      setActionError('Could not update batch recheck status. Check your permissions and try again.');
    } finally {
      setIsUpdatingRecheck(false);
    }
  };

  const handleOpenCertificate = (b: BatchSummary, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setCertificateBatch(b);
    setIsCertificateOpen(true);
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isCreating) return;
    setIsCreating(true); setActionError(null);
    try {
      await apiClient.createBatch({ batch_code: batchCode, breed, incubator_id: incubatorId, initial_egg_count: Number(initialCount), set_date: new Date(`${setDate}T00:00:00`).toISOString(), notes });
      setIsCreateOpen(false); setBatchCode(''); setNotes('');
      void fetchBatches();
    } catch { setActionError('The batch could not be created. Check that its code is unique and try again. Your entries are retained.'); }
    finally { setIsCreating(false); }
  };

  const getNextStage = (stage: BatchStage): BatchStage | null => {
    switch (stage) {
      case 'SETTING': return 'DAY_10';
      case 'DAY_10': return 'HATCHED';
      default: return null;
    }
  };

  useEffect(() => {
    if (!requestedBatch) {
      handledRequestedBatch.current = null;
      return;
    }
    if (handledRequestedBatch.current === requestedBatch) return;
    const requested = batches.find(batch => batch.batch_id === requestedBatch);
    if (requested) {
      handledRequestedBatch.current = requestedBatch;
      handleSelectBatch(requested);
    }
  }, [requestedBatch, batches]);

  const handleAdvanceStage = async () => {
    if (!selectedBatch) return;
    const next = getNextStage(selectedBatch.current_stage);
    if (!next) return;

    setIsAdvancing(true);
    try {
      const updated = await apiClient.advanceBatchStage(selectedBatch.batch_id, next);
      setSelectedBatch((prev) => (prev ? { ...prev, ...updated } : null));
      fetchBatches();
    } catch { setActionError('The batch stage could not be updated. Try again.'); } finally {
      setIsAdvancing(false);
    }
  };

  const handleOpenAnalytics = (b: BatchSummary, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setAnalyticsBatchId(b.batch_id);
    setIsAnalyticsOpen(true);
  };

  const handleOpenFinalize = (b: BatchSummary, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setFinalizeBatch(b);
    setIsFinalizeOpen(true);
  };

  const handleCheckMilestones = async () => {
    setIsCheckingMilestones(true);
    try {
      const res = await apiClient.checkBatchMilestones();
      setMilestoneMsg(`Evaluated ${res.evaluated_batches} active cohorts. ${res.updated_batches} milestone alerts updated.`);
      fetchBatches();
      setTimeout(() => setMilestoneMsg(null), 4000);
    } catch { setActionError('Milestones could not be checked. Try again.'); } finally {
      setIsCheckingMilestones(false);
    }
  };

  const handleDeleteBatch = (batch: BatchSummary, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setDeleteTargets([batch]);
  };

  const handleConfirmDeleteBatches = async () => {
    if (deleteTargets.length === 0 || isDeletingBatches) return;
    setIsDeletingBatches(true);
    setActionError(null);
    const failedCodes: string[] = [];
    const deletedIds = new Set<string>();
    for (const target of deleteTargets) {
      try {
        await apiClient.deleteBatch(target.batch_id);
        deletedIds.add(target.batch_id);
      } catch {
        failedCodes.push(target.batch_code);
      }
    }
    if (selectedBatch && deletedIds.has(selectedBatch.batch_id)) {
      setSelectedBatch(null);
      setIsDrawerOpen(false);
    }
    if (deletedIds.size > 0) {
      setSelectedBatchIds(prev => prev.filter(id => !deletedIds.has(id)));
      void fetchBatches();
    }
    if (failedCodes.length > 0) {
      setActionError(`Could not delete ${failedCodes.join(', ')}. Refresh the list and try again.`);
    }
    setIsDeletingBatches(false);
    setDeleteTargets([]);
  };

  const handleDownloadBatchCsv = async (batch: BatchSummary) => {
    if (isExportingCsv) return;
    setIsExportingCsv(true);
    setActionError(null);
    try {
      const blob = await apiClient.downloadBatchCSV(batch.batch_id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${batch.batch_code}_scans.csv`;
      document.body.appendChild(link);
      try {
        link.click();
      } finally {
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch {
      setActionError(`Could not export CSV for ${batch.batch_code}. Check your connection and try again.`);
    } finally {
      setIsExportingCsv(false);
    }
  };

  const handleExportSelectedSummaryCsv = () => {
    const selectedRows = batches.filter(b => selectedBatchIds.includes(b.batch_id));
    if (selectedRows.length === 0) return;
    const headers = [
      'batch_code',
      'breed',
      'incubator_id',
      'set_date',
      'current_stage',
      'status',
      'initial_egg_count',
      'total_scanned',
      'fertile_count',
      'infertile_count',
      'fertility_rate',
      'estimated_penoy_salvage_php',
    ];
    const lines = [
      headers.map(escapeCsvCell).join(','),
      ...selectedRows.map(b => [
        b.batch_code,
        b.breed,
        b.incubator_id,
        b.set_date,
        b.current_stage,
        b.status,
        b.initial_egg_count,
        b.total_scanned,
        b.fertile_count,
        b.infertile_count,
        b.fertility_rate,
        (b.infertile_count * penoyUnitPrice).toFixed(2),
      ].map(escapeCsvCell).join(',')),
    ];
    const blob = new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `ovalens-selected-batches-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    try {
      link.click();
    } finally {
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  };

  // Filtered & Sorted Batches
  const processedBatches = useMemo(() => {
    let result = [...batches];

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      result = result.filter(
        (b) =>
          b.batch_code.toLowerCase().includes(q) ||
          b.incubator_id.toLowerCase().includes(q) ||
          b.breed.toLowerCase().includes(q)
      );
    }

    if (breedFilter !== 'ALL') {
      result = result.filter((b) => b.breed === breedFilter);
    }

    if (statusFilter !== 'ALL') {
      result = result.filter((b) => b.status === statusFilter);
    }

    if (stageFilter !== 'ALL') {
      result = result.filter((b) => b.current_stage === stageFilter);
    }

    // Sort
    result.sort((a, b) => {
      let aVal = a[sortField];
      let bVal = b[sortField];

      if (typeof aVal === 'string') {
        return sortOrder === 'asc'
          ? (aVal as string).localeCompare(bVal as string)
          : (bVal as string).localeCompare(aVal as string);
      }
      return sortOrder === 'asc'
        ? ((aVal as number) || 0) - ((bVal as number) || 0)
        : ((bVal as number) || 0) - ((aVal as number) || 0);
    });

    return result;
  }, [batches, searchQuery, breedFilter, statusFilter, stageFilter, sortField, sortOrder]);

  // Paginated Batches
  const paginatedBatches = useMemo(() => {
    const start = (currentPage - 1) * rowsPerPage;
    return processedBatches.slice(start, start + rowsPerPage);
  }, [processedBatches, currentPage, rowsPerPage]);

  const totalPages = Math.ceil(processedBatches.length / rowsPerPage) || 1;

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortOrder('desc');
    }
  };

  const allPageSelected = paginatedBatches.length > 0 && paginatedBatches.every(batch => selectedBatchIds.includes(batch.batch_id));
  const somePageSelected = paginatedBatches.some(batch => selectedBatchIds.includes(batch.batch_id));
  const toggleSelectAll = () => {
    const pageIds = paginatedBatches.map(batch => batch.batch_id);
    setSelectedBatchIds(previous => allPageSelected
      ? previous.filter(id => !pageIds.includes(id))
      : [...new Set([...previous, ...pageIds])]);
  };

  const toggleSelectBatch = (id: string) => {
    setSelectedBatchIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  useEffect(() => {
    setCurrentPage(page => Math.min(page, totalPages));
  }, [totalPages]);

  return (
    <div className="batch-workspace min-w-0 space-y-6 pb-8" aria-busy={isLoading}>
      {actionError && !isCreateOpen && <p role="alert" className="p-4 bg-red-50 text-red-800 border border-red-300 rounded-xl">{actionError}</p>}
      {/* Page Header */}
      <div className="page-header">
        <div>
          <h1>
            Incubation batches
          </h1>
          <p className="page-description">
            Track incubation batches, Day 10 candling results, hatch outcomes, and printable records.
          </p>
        </div>

        <div className="page-actions">
          <button
            onClick={handleCheckMilestones}
            disabled={isCheckingMilestones}
            className="secondary-action"
            title="Evaluate elapsed incubation days and flag due candling/transfer milestones"
          >
            <RefreshCw aria-hidden="true" className={`w-4 h-4 ${isCheckingMilestones ? 'animate-spin' : ''}`} />
            <span>{isCheckingMilestones ? 'Checking…' : 'Check milestones'}</span>
          </button>

          <button
            onClick={() => { setActionError(null); setIsCreateOpen(true); }}
            className="primary-action"
          >
            <Plus aria-hidden="true" className="w-4 h-4" />
            <span>New batch</span>
          </button>
        </div>
      </div>

      {milestoneMsg && (
        <div role="status" className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg text-sm text-emerald-800 flex items-center gap-2.5">
          <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
          <span>{milestoneMsg}</span>
        </div>
      )}

      {/* Enterprise Filter Toolbar */}
      <div className="filter-panel batch-filters space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
          <div className="relative w-full sm:max-w-md">
            <Search aria-hidden="true" className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              aria-label="Search batches"
              placeholder="Search batch code or incubator unit..."
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full min-w-0 h-11 pl-9 pr-3 text-sm bg-card border border-input rounded-lg text-foreground placeholder-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10"
            />
          </div>

          <div className="view-switch" role="group" aria-label="Batches view">
            <button
              type="button"
              onClick={() => setViewMode('TABLE')}
              className="secondary-action"
              aria-pressed={viewMode === 'TABLE'}
              aria-label="Table View"
              title="Table View"
            >
              <List aria-hidden="true" className="w-3.5 h-3.5" />
              <span>Table</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode('GRID')}
              className="secondary-action"
              aria-pressed={viewMode === 'GRID'}
              aria-label="Grid Cards View"
              title="Grid Cards View"
            >
              <LayoutGrid aria-hidden="true" className="w-3.5 h-3.5" />
              <span>Grid</span>
            </button>
          </div>
        </div>

        <details className="batch-filter-disclosure" open={filtersExpanded} onToggle={event => setFiltersExpanded(event.currentTarget.open)}>
          <summary>Filters<ChevronDown aria-hidden="true" className="w-4 h-4" />{[breedFilter, stageFilter, statusFilter].filter(value => value !== 'ALL').length > 0 && <span> · {[breedFilter, stageFilter, statusFilter].filter(value => value !== 'ALL').length} applied</span>}</summary>
          <div className="batch-filter-fields grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
          <div><label className="batch-filter-label" htmlFor="batch-filter-breed">Breed</label>
            <select id="batch-filter-breed"
              aria-label="Breed" value={breedFilter}
              onChange={(e) => {
                setBreedFilter(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full min-w-0 h-11 pl-3 pr-9 bg-card border border-input rounded-lg text-foreground font-medium hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors cursor-pointer"
            >
              <option value="ALL">All Duck Breeds</option>
              {breeds.map((item) => (
                <option key={item.breed_code} value={item.breed_code}>{item.display_name}</option>
              ))}
            </select>
          </div>

          <div><label className="batch-filter-label" htmlFor="batch-filter-stage">Stage</label>
            <select id="batch-filter-stage"
              aria-label="Incubation stage" value={stageFilter}
              onChange={(e) => {
                setStageFilter(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full min-w-0 h-11 pl-3 pr-9 bg-card border border-input rounded-lg text-foreground font-medium hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors cursor-pointer"
            >
              <option value="ALL">All Incubation Stages</option>
              <option value="SETTING">Setting (Day 0-9)</option>
              <option value="DAY_10">Day 10 (Candling)</option>
              <option value="HATCHED">Hatched</option>
              <option value="COMPLETED">Completed</option>
            </select>
          </div>

          <div><label className="batch-filter-label" htmlFor="batch-filter-status">Status</label>
            <select id="batch-filter-status"
              aria-label="Batch status" value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full min-w-0 h-11 pl-3 pr-9 bg-card border border-input rounded-lg text-foreground font-medium hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors cursor-pointer"
            >
              <option value="ALL">All Statuses</option>
              <option value="INCUBATING">Incubating</option>
              <option value="CANDLING_DUE">Candling due</option>
              <option value="ARCHIVED">Archived</option>
              <option value="COMPLETED">Completed</option>
            </select>
          </div>
          </div>
        </details>
      </div>

      <div className="batch-results-heading">
        <p role="status"><strong>{processedBatches.length}</strong> {processedBatches.length === 1 ? 'batch' : 'batches'}
          {selectedBatchIds.length > 0 && <span> · {selectedBatchIds.length} selected</span>}
        </p>
        <div className="page-actions">
          {selectedBatchIds.length > 0 && (
            <>
              <button
                type="button"
                className="secondary-action"
                onClick={handleExportSelectedSummaryCsv}
              >
                <Download aria-hidden="true" className="w-4 h-4" />
                <span>Export selected CSV</span>
              </button>
              <button
                type="button"
                className="secondary-action text-red-700"
                onClick={() => setDeleteTargets(batches.filter(b => selectedBatchIds.includes(b.batch_id)))}
              >
                <Trash2 aria-hidden="true" className="w-4 h-4" />
                <span>Delete selected</span>
              </button>
              <button
                type="button"
                className="action-link"
                onClick={() => setSelectedBatchIds([])}
              >
                Clear selection
              </button>
            </>
          )}
          {(searchQuery || breedFilter !== 'ALL' || stageFilter !== 'ALL' || statusFilter !== 'ALL') &&
            <button className="action-link" onClick={() => {setSearchQuery(''); setBreedFilter('ALL'); setStageFilter('ALL'); setStatusFilter('ALL'); setCurrentPage(1);}}>Clear filters</button>}
        </div>
      </div>

      {/* View Mode: Table vs Grid */}
      {isError && batches.length === 0 ? (
        <DataUnavailableState
          title="Batches Service Unavailable"
          description="Unable to load incubation cohorts from the PostgreSQL database. Ensure the backend REST service is reachable."
          onRetry={fetchBatches}
          isRetrying={isLoading}
        />
      ) : isLoading && batches.length === 0 ? (
        <div role="status" className="py-12 text-center text-slate-600">Loading batches…</div>
      ) : !isLoading && batches.length === 0 ? (
        <EmptyState
          title="No Incubation Batches Found"
          description="There are currently no active or historical egg batches in the database. Initialize your first incubation batch to begin candling tracking."
          actionLabel="Initialize First Batch"
          onAction={() => setIsCreateOpen(true)}
        />
      ) : processedBatches.length === 0 ? (
        <EmptyState title="No matching batches" description="No batches match your search and filters." actionLabel="Clear filters" onAction={() => {setSearchQuery(''); setBreedFilter('ALL'); setStageFilter('ALL'); setStatusFilter('ALL'); setCurrentPage(1);}} />
      ) : viewMode === 'TABLE' ? (
        <div className="bordered-table overflow-hidden">
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Incubation batches, scroll horizontally on smaller screens">
            <table className="batch-table w-full text-left">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold text-slate-500 uppercase tracking-wider">
                  <th scope="col" className="py-3 px-4 w-10 text-center">
                    <label className="inline-flex min-h-11 min-w-11 items-center justify-center">
                      <input type="checkbox" aria-label="Select all batches on this page" checked={allPageSelected}
                        ref={element => { if (element) element.indeterminate = somePageSelected && !allPageSelected; }}
                        onChange={toggleSelectAll} />
                    </label>
                  </th>
                  <th scope="col" className="py-3 px-4" aria-sort={sortField === 'batch_code' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button className="action-link" onClick={() => toggleSort('batch_code')}
                      aria-label={`Sort batch code ${sortField === 'batch_code' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                      <span>Batch / incubator</span><ArrowUpDown aria-hidden="true" className="w-4 h-4" />
                    </button>
                  </th>

                  <th scope="col" className="py-3 px-4" aria-sort={sortField === 'initial_egg_count' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button className="action-link" onClick={() => toggleSort('initial_egg_count')}
                      aria-label={`Sort initial set ${sortField === 'initial_egg_count' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                      <span>Eggs set</span><ArrowUpDown aria-hidden="true" className="w-4 h-4" />
                    </button>
                  </th>
                  <th scope="col" className="py-3 px-4">Incubation</th>
                  <th scope="col" className="py-3 px-4" aria-sort={sortField === 'fertility_rate' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button className="action-link" onClick={() => toggleSort('fertility_rate')}
                      aria-label={`Sort fertility rate ${sortField === 'fertility_rate' && sortOrder === 'desc' ? 'ascending' : 'descending'}`}>
                      <span>Fertility</span><ArrowUpDown aria-hidden="true" className="w-4 h-4" />
                    </button>
                  </th>
                  <th scope="col" className="py-3 px-4">Scan duration</th>
                  <th scope="col" className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {paginatedBatches.map((b) => {
                  const isSelected = selectedBatchIds.includes(b.batch_id);
                  return (
                    <tr
                      key={b.batch_id}
                      data-selected={isSelected || undefined}
                      className="table-row-hover transition-colors"
                    >
                      <td className="px-4 text-center" onClick={e => e.stopPropagation()}>
                        <label className="inline-flex min-h-11 min-w-11 items-center justify-center">
                          <input type="checkbox" aria-label={`Select batch ${b.batch_code}`} checked={isSelected} onChange={() => toggleSelectBatch(b.batch_id)} />
                        </label>
                      </td>
                      <td className="px-4 batch-identity">
                        <button className="action-link text-left" onClick={() => { void handleSelectBatch(b); }} aria-label={`Open batch details for ${b.batch_code}`}>{b.batch_code}</button>
                        <p>{b.breed === 'KAYUMANGGI' ? 'IP-Kayumanggi' : b.breed === 'ITIM' ? 'IP-Itim' : 'IP-Khaki'} · {b.incubator_id}</p>
                        <p>Set {new Date(b.set_date).toLocaleDateString()}{b.elapsed_days !== undefined ? ` · Day ${b.elapsed_days}` : ''}</p>
                      </td>
                      <td className="px-4 batch-numbers">
                        <strong>{b.initial_egg_count.toLocaleString()}</strong>
                        <p>
                          {b.total_scanned.toLocaleString()} / {b.initial_egg_count.toLocaleString()} scanned
                          {b.candling_status === 'PARTIAL' ? ' (Partial)' : b.candling_status === 'COMPLETED' ? ' (Done)' : ''}
                        </p>
                      </td>
                      <td className="px-4">
                        <div className="batch-stage">
                          <BatchIncubationStatus batch={b} />
                          {b.recheck_requested && (
                            <span className="status-badge status-warning status-small">Recheck flagged</span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 batch-numbers">
                        {b.total_scanned > 0 ? <><strong>{b.fertility_rate}%</strong><p>{b.fertile_count.toLocaleString()} fertile</p></> : <span className="text-slate-500">Awaiting scans</span>}
                      </td>
                      <td className="px-4 batch-numbers">
                        {b.total_scan_duration_seconds != null ? (
                          <strong title={formatRunDuration(b.total_scan_duration_seconds)} className="cursor-help underline decoration-dotted underline-offset-4 decoration-slate-400">
                            {formatReadableDuration(b.total_scan_duration_seconds)}
                          </strong>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}
                      </td>
                      <td className="px-4 text-right">
                        <div className="batch-row-actions">
                          <button onClick={e => handleOpenAnalytics(b, e)} className="secondary-action" aria-label={`Analytics for ${b.batch_code}`}><Activity aria-hidden="true" className="w-4 h-4" />Analytics</button>
                          <ActionsMenu label={`More actions for ${b.batch_code}`} actions={[
                            { label: 'Batch details', icon: <Layers aria-hidden="true" className="w-4 h-4" />, onSelect: () => { void handleSelectBatch(b); } },
                            { label: 'Candling record', icon: <FileText aria-hidden="true" className="w-4 h-4" />, onSelect: () => handleOpenCertificate(b) },
                            ...((b.current_stage === 'HATCHED' || b.current_stage === 'COMPLETED') ? [{ label: 'Record hatch', icon: <CheckCircle2 aria-hidden="true" className="w-4 h-4" />, onSelect: () => handleOpenFinalize(b) }] : []),
                            { label: 'Delete batch', icon: <Trash2 aria-hidden="true" className="w-4 h-4" />, destructive: true, onSelect: () => { handleDeleteBatch(b); } },
                          ]} />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        /* Grid / Card View */
        <div className="batch-card-grid">
          {paginatedBatches.map((b) => (
            <div
              key={b.batch_id}
              className="batch-card min-w-0 bg-card border border-border rounded-xl p-5 space-y-4 flex flex-col justify-between"
            >
              <div>
                <div className="flex flex-wrap items-start justify-between gap-2 pb-3 border-b border-slate-100">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <Layers aria-hidden="true" className="w-4 h-4 text-brand" />
                      <h3 className="font-semibold text-foreground text-base break-words">{b.batch_code}</h3>
                    </div>
                    <span className="text-sm text-slate-600 mt-1 block">
                      Breed: <strong>{b.breed === 'KAYUMANGGI' ? 'IP-Kayumanggi' : b.breed === 'ITIM' ? 'IP-Itim' : 'IP-Khaki'}</strong> • Incubator: <strong>{b.incubator_id}</strong>
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center justify-end gap-1.5">
                    <BatchIncubationStatus batch={b} />
                    {b.recheck_requested && (
                      <span className="status-badge status-warning status-small">Recheck flagged</span>
                    )}
                  </div>
                </div>

                {/* Classification Breakdown */}
                <p className="text-sm text-slate-600 mt-3">Set {new Date(b.set_date).toLocaleDateString()}{b.elapsed_days !== undefined ? ` · Day ${b.elapsed_days}` : ''}</p>
                <div className="batch-classification grid grid-cols-2 gap-4 mt-4">
                  <div className="text-agri-green">
                    <span className="text-sm text-slate-600 block">Fertile</span>
                    <span className="text-2xl font-semibold text-agri-green">{b.fertile_count}</span>
                  </div>
                  <div className="text-red-700">
                    <span className="text-sm text-slate-600 block">Penoy</span>
                    <span className="text-2xl font-semibold text-red-700">{b.infertile_count}</span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs pt-3 text-slate-600">
                  <span>
                    Candled: <strong>{b.total_scanned.toLocaleString()} / {b.initial_egg_count.toLocaleString()}</strong>
                    {b.candling_status === 'PARTIAL' ? ' · Partial' : b.candling_status === 'COMPLETED' ? ' · Complete' : ''}
                  </span>
                  {b.total_scan_duration_seconds != null && (
                    <span className="tabular-nums">
                      Scan duration:{' '}
                      <strong title={formatRunDuration(b.total_scan_duration_seconds)} className="cursor-help underline decoration-dotted underline-offset-4 decoration-slate-400">
                        {formatReadableDuration(b.total_scan_duration_seconds)}
                      </strong>
                    </span>
                  )}
                  <span className="font-bold text-emerald-700">{b.total_scanned > 0 ? `${b.fertility_rate}% Fertile` : 'Pending'}</span>
                </div>
              </div>

              <div className="pt-3 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-slate-500">Day 10 Salvage: <strong>₱{(b.infertile_count * penoyUnitPrice).toFixed(2)}</strong></span>
                <button
                  onClick={(e) => handleOpenCertificate(b, e)}
                  className="action-link"
                >
                  <FileText aria-hidden="true" className="w-3.5 h-3.5" />
                  <span>Candling record</span>
                </button>
              </div>
              <div className="page-actions">
                <button className="secondary-action" onClick={() => { void handleSelectBatch(b); }} aria-label={`Inspect batch ${b.batch_code}`}><ChevronRight aria-hidden="true" className="w-4 h-4" />Inspect</button>
                <button className="secondary-action" onClick={() => handleOpenAnalytics(b)}><Activity aria-hidden="true" className="w-4 h-4" />Analytics</button>
                {(b.current_stage === 'HATCHED' || b.current_stage === 'COMPLETED') && <button className="secondary-action" onClick={() => handleOpenFinalize(b)}><CheckCircle2 aria-hidden="true" className="w-4 h-4" />Hatch</button>}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Pagination Controls */}
      <nav aria-label="Batches pagination" className="table-pagination">
        <div className="table-pagination-meta">
          <span>Showing {paginatedBatches.length} of {processedBatches.length} batches</span>
          <label htmlFor="batches-per-page" className="text-xs">Rows per page:</label>
          <select
            id="batches-per-page"
            aria-label="Rows per page" value={rowsPerPage}
            onChange={(e) => {
              setRowsPerPage(Number(e.target.value));
              setCurrentPage(1);
            }}
            className="select-compact bg-card border border-border rounded-md text-foreground hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/20 transition-colors cursor-pointer"
          >
            <option value={5}>5</option>
            <option value={10}>10</option>
            <option value={20}>20</option>
            <option value={25}>25</option>
            <option value={50}>50</option>
          </select>
        </div>

        <div className="table-pagination-controls">
          <button
            onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
            aria-label="Previous page" disabled={currentPage === 1}
            className="secondary-action"
          >
            <ChevronLeft aria-hidden="true" className="w-4 h-4" />
          </button>
          <span className="table-pagination-page">
            Page {currentPage} of {totalPages}
          </span>
          <button
            onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
            aria-label="Next page" disabled={currentPage === totalPages}
            className="secondary-action"
          >
            <ChevronRight aria-hidden="true" className="w-4 h-4" />
          </button>
        </div>
      </nav>

      {/* New Batch Modal Dialog */}
      <Dialog
        isOpen={isCreateOpen}
        onClose={() => { if (!isCreating) setIsCreateOpen(false); }}
        title="Set New Incubation Batch"
        description="Register a new 28-day duck egg incubation batch in the hatchery."
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4 text-sm">
          {actionError && <p role="alert" className="text-red-800">{actionError}</p>}
          <div className="space-y-1.5">
            <label htmlFor="batchespage-field-1" className="font-semibold text-xs text-slate-700">Batch Code / Identifier</label>
            <input id="batchespage-field-1"
              required
              placeholder="e.g. BATCH-2026-08-KAY-03"
              value={batchCode}
              onChange={(e) => setBatchCode(e.target.value)}
              className="w-full min-w-0 h-11 px-3 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand"
            />
          </div>

          <div className="space-y-3">
            <div className="space-y-1.5 min-w-0">
              <label htmlFor="batchespage-field-2" className="font-semibold text-xs text-slate-700 block">Duck Breed</label>
              <div className="flex items-center gap-2 min-w-0">
                <BreedSelect
                  id="batchespage-field-2"
                  breeds={breeds}
                  value={breed}
                  defaultCodes={defaultBreedCodes}
                  canDelete={canManage}
                  onChange={(code) => setBreed(code as DuckBreed)}
                  onRequestDelete={(item) => {
                    setBreedError('');
                    setBreedToDelete(item);
                  }}
                />
                {canManage && (
                  <button
                    type="button"
                    onClick={() => { setShowAddBreed((v) => !v); setBreedError(''); }}
                    aria-expanded={showAddBreed}
                    aria-label={showAddBreed ? 'Close new breed form' : 'Add new breed'}
                    title={showAddBreed ? 'Close new breed form' : 'Add new breed'}
                    className={`inline-flex items-center justify-center gap-1.5 h-11 px-3.5 shrink-0 rounded-lg border text-xs font-semibold whitespace-nowrap transition-colors cursor-pointer ${
                      showAddBreed
                        ? 'bg-slate-200 border-slate-300 text-slate-900'
                        : 'bg-slate-50 hover:bg-slate-100 border-border text-slate-700'
                    }`}
                  >
                    <Plus aria-hidden="true" className={`w-3.5 h-3.5 transition-transform ${showAddBreed ? 'rotate-45' : ''}`} />
                    <span>{showAddBreed ? 'Close' : 'New Breed'}</span>
                  </button>
                )}
              </div>
            </div>

            {showAddBreed && (
              <div className="p-3 rounded-xl border border-brand/20 bg-slate-50/90 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-800">Add a new duck breed</span>
                  <button
                    type="button"
                    onClick={() => { setShowAddBreed(false); setBreedError(''); }}
                    className="text-[11px] font-medium text-slate-500 hover:text-slate-800 cursor-pointer"
                  >
                    Cancel
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <input
                    type="text"
                    placeholder="Breed code (e.g. MUSCOVY)"
                    value={newBreedCode}
                    onChange={(e) => setNewBreedCode(e.target.value)}
                    className="w-full h-9 px-3 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand"
                  />
                  <input
                    type="text"
                    placeholder="Display name (e.g. Muscovy Duck)"
                    value={newBreedName}
                    onChange={(e) => setNewBreedName(e.target.value)}
                    className="w-full h-9 px-3 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand"
                  />
                </div>
                {breedError && <p role="alert" className="text-[11px] font-medium text-red-700">{breedError}</p>}
                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={isAddingBreed}
                    onClick={handleAddBreed}
                    className="h-8 px-4 rounded-lg bg-primary hover:bg-[var(--primary-dark)] text-white text-xs font-semibold transition-colors disabled:opacity-50 cursor-pointer"
                  >
                    {isAddingBreed ? 'Saving…' : 'Save breed'}
                  </button>
                </div>
                {customBreeds.length > 0 && (
                  <div className="pt-2 border-t border-slate-200/80 space-y-1">
                    <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 block">Added breeds</span>
                    <div className="flex flex-wrap gap-1.5">
                      {customBreeds.map((item) => (
                        <span
                          key={item.breed_code}
                          className="inline-flex items-center gap-1 h-6 pl-2 pr-1 rounded-md bg-white border border-slate-200/90 text-[11px] font-medium text-slate-700"
                        >
                          <span className="leading-none">{item.display_name}</span>
                          <button
                            type="button"
                            disabled={isDeletingBreed && breedToDelete?.breed_code === item.breed_code}
                            onClick={() => {
                              setBreedError('');
                              setBreedToDelete(item);
                            }}
                            aria-label={`Delete ${item.display_name}`}
                            title={`Delete ${item.display_name}`}
                            className="!min-w-0 !min-h-0 !p-0 w-4 h-4 inline-flex items-center justify-center shrink-0 bg-transparent hover:bg-transparent text-slate-400 hover:text-red-600 transition-colors disabled:opacity-50 cursor-pointer"
                          >
                            <Trash2 aria-hidden="true" className="w-3 h-3" />
                          </button>
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div className="space-y-1.5 min-w-0">
              <label htmlFor="batchespage-field-3" className="font-semibold text-xs text-slate-700 block">Incubator Unit</label>
              <input id="batchespage-field-3"
                required
                value={incubatorId}
                onChange={(e) => setIncubatorId(e.target.value)}
                className="w-full min-w-0 h-11 px-3 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand"
              />
            </div>
            <div className="space-y-1.5 min-w-0">
              <label htmlFor="batchespage-field-4" className="font-semibold text-xs text-slate-700 block">Initial Egg Count</label>
              <input id="batchespage-field-4"
                type="number"
                min="1"
                required
                value={initialCount}
                onChange={(e) => setInitialCount(Number(e.target.value))}
                className="w-full min-w-0 h-11 px-3 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="batch-set-date" className="font-semibold text-xs text-slate-700">Set Date</label>
            <input id="batch-set-date" type="date" required value={setDate} onChange={event => setSetDate(event.target.value)}
              className="w-full min-w-0 max-w-full h-11 px-3 py-2.5 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand" />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="batchespage-field-5" className="font-semibold text-xs text-slate-700">Source Notes & Farm Origin</label>
            <textarea id="batchespage-field-5"
              rows={3}
              placeholder="Breeder farm source, flock age, initial candling condition..."
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full min-w-0 px-3 py-2 text-xs bg-card border border-input rounded-lg text-foreground focus:outline-none focus:border-brand"
            />
          </div>

          <div className="page-actions justify-end pt-3 border-t border-slate-200">
            <button
              type="button"
              disabled={isCreating} onClick={() => setIsCreateOpen(false)}
              className="secondary-action"
            >
              Cancel
            </button>
            <button
              type="submit" disabled={isCreating}
              className="primary-action"
            >
              {isCreating ? 'Saving…' : 'Create batch'}
            </button>
          </div>
        </form>
      </Dialog>

      {/* Batch Details Drawer (Sheet) */}
      <Sheet
        isOpen={isDrawerOpen}
        onClose={() => {
          setIsDrawerOpen(false);
          if (searchParams.has('batch')) {
            const next = new URLSearchParams(searchParams);
            next.delete('batch');
            setSearchParams(next, { replace: true });
          }
        }}
        title={selectedBatch ? `Batch: ${selectedBatch.batch_code}` : ''}
        description="Incubation progress, operator candling shifts, and yield metrics"
      >
        {selectedBatch && (
          <div className="min-w-0 space-y-5 text-sm break-words">
            {sessionError && <p role="alert" className="text-amber-800">Session records could not be loaded. Close and reopen this batch to retry.</p>}
            {actionError && <p role="alert" className="text-red-800">{actionError}</p>}
            {/* Timeline */}
            <div className="p-4 bg-slate-50 rounded-xl border border-slate-200">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <span className="font-bold text-slate-800">28-Day Milestone Progress</span>
                {getNextStage(selectedBatch.current_stage) && (
                  <button
                    onClick={handleAdvanceStage}
                    disabled={isAdvancing}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-primary hover:bg-[var(--primary-dark)] text-white text-[11px] font-bold cursor-pointer disabled:opacity-50"
                  >
                    <FastForward aria-hidden="true" className="w-3 h-3" />
                    <span>Advance to {getNextStage(selectedBatch.current_stage)}</span>
                  </button>
                )}
              </div>
              <BatchProgressTimeline
                currentStage={selectedBatch.current_stage}
                setDate={selectedBatch.set_date}
              />
            </div>

            {/* Core Stats */}
            <div className="grid grid-cols-2 gap-2.5">
              <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                <span className="text-[10px] text-slate-500 font-semibold uppercase block">Breed</span>
                <span className="text-sm font-bold text-foreground mt-0.5 block">{formatBreed(selectedBatch.breed)}</span>
              </div>
              <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                <span className="text-[10px] text-slate-500 font-semibold uppercase block">Incubator Unit</span>
                <span className="text-sm font-bold text-foreground mt-0.5 block">{selectedBatch.incubator_id}</span>
              </div>
              <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                <span className="text-[10px] text-slate-500 font-semibold uppercase block">Initial Egg Set</span>
                <span className="text-sm font-bold text-foreground mt-0.5 block">{selectedBatch.initial_egg_count} eggs</span>
              </div>
              <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
                <span className="text-[10px] text-slate-500 font-semibold uppercase block">Fertility Rate</span>
                <span className="text-sm font-bold text-emerald-700 mt-0.5 block">{selectedBatch.fertility_rate}%</span>
              </div>
            </div>

            {/* Classification Yield Breakdown */}
            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-bold text-slate-800">Candling Yield Summary</h4>
                <span className="text-xs font-semibold text-slate-600 tabular-nums">
                  {(selectedBatch.total_scanned ?? 0).toLocaleString()} / {(selectedBatch.initial_egg_count ?? 0).toLocaleString()} scanned ·{' '}
                  {selectedBatch.current_stage === 'DAY_10' || selectedBatch.current_stage === 'HATCHED' || selectedBatch.current_stage === 'COMPLETED'
                    ? 'Day 10 complete'
                    : selectedBatch.total_scanned > 0
                      ? 'Partially candled'
                      : 'Not candled'}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-center">
                <div className="text-agri-green">
                  <span className="text-[10px] text-emerald-700 font-semibold block">Fertile</span>
                  <span className="text-2xl font-semibold text-agri-green">{selectedBatch.fertile_count}</span>
                </div>
                <div className="text-red-700">
                  <span className="text-[10px] text-amber-700 font-semibold block">Penoy</span>
                  <span className="text-2xl font-semibold text-red-700">{selectedBatch.infertile_count}</span>
                </div>
              </div>
            </div>

            {/* Inventory & Proof Reconciliation */}
            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-bold text-slate-800 flex items-center gap-1.5">
                  <ShieldCheck aria-hidden="true" className="w-4 h-4 text-brand" />
                  <span>Inventory &amp; Proof Reconciliation</span>
                </h4>
                {batchInventory && (
                  <span className="text-xs font-medium text-slate-600 tabular-nums">
                    {batchInventory.proof_coverage_pct.toFixed(1)}% photo proof
                  </span>
                )}
              </div>
              {isInventoryLoading && !batchInventory ? (
                <p role="status" className="text-xs text-muted-foreground">Calculating inventory proof summary…</p>
              ) : batchInventory ? (
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="p-2.5 bg-card rounded-lg border border-slate-200">
                    <span className="text-slate-500 block">Retained Fertile Tray</span>
                    <strong className="text-sm text-emerald-700 tabular-nums">{batchInventory.fertile_retained_count.toLocaleString()} eggs</strong>
                  </div>
                  <div className="p-2.5 bg-card rounded-lg border border-slate-200">
                    <span className="text-slate-500 block">Penoy Salvaged</span>
                    <strong className="text-sm text-red-700 tabular-nums">{batchInventory.penoy_salvaged_count.toLocaleString()} eggs</strong>
                  </div>
                  <div className="p-2.5 bg-card rounded-lg border border-slate-200">
                    <span className="text-slate-500 block">
                      {batchInventory.repeat_scan_excess > 0 ? 'Repeat Scans Over Set' : 'Unscanned Remaining'}
                    </span>
                    <strong className="text-sm text-foreground tabular-nums">
                      {(batchInventory.repeat_scan_excess > 0
                        ? batchInventory.repeat_scan_excess
                        : batchInventory.unscanned_or_variance).toLocaleString()} eggs
                    </strong>
                  </div>
                  <div className="p-2.5 bg-card rounded-lg border border-slate-200">
                    <span className="text-slate-500 block">Captures &amp; Overrides</span>
                    <strong className="text-sm text-foreground tabular-nums">
                      {batchInventory.photos_recorded_count.toLocaleString()} photos · {batchInventory.overridden_count.toLocaleString()} corrected
                    </strong>
                  </div>
                  {(batchInventory.hatched_count > 0 || batchInventory.unhatched_count > 0 || batchInventory.current_stage === 'HATCHED' || batchInventory.current_stage === 'COMPLETED') && (
                    <div className="col-span-2 p-2.5 bg-card rounded-lg border border-slate-200 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-slate-600">
                        Hatch tally: <strong>{batchInventory.hatched_count.toLocaleString()} hatched</strong> /{' '}
                        <strong>{batchInventory.unhatched_count.toLocaleString()} unhatched</strong>
                      </span>
                      <span className="text-slate-500 tabular-nums">
                        Day 28 variance: <strong>{batchInventory.hatch_unaccounted_variance.toLocaleString()}</strong>
                      </span>
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">Inventory breakdown unavailable for this batch.</p>
              )}
            </div>

            {/* Classification Retry / Double-Check Workflow */}
            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-bold text-slate-800 flex items-center gap-1.5">
                  <RotateCcw aria-hidden="true" className="w-4 h-4 text-brand" />
                  <span>Classification Double-Check</span>
                </h4>
                {selectedBatch.recheck_requested ? (
                  <span className="status-badge status-warning status-small">Recheck active</span>
                ) : (
                  <span className="status-badge status-neutral status-small">No recheck flagged</span>
                )}
              </div>

              {selectedBatch.recheck_requested ? (
                <div className="space-y-2.5">
                  <p className="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg p-2.5 leading-relaxed">
                    <strong>Reason:</strong> {selectedBatch.recheck_reason || 'Double-check requested.'}
                    {selectedBatch.recheck_requested_by ? ` (by ${selectedBatch.recheck_requested_by})` : ''}
                  </p>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Link
                      to={`/scans?batch=${encodeURIComponent(selectedBatch.batch_id)}&review=1`}
                      className="action-link text-xs"
                    >
                      Inspect flagged scans →
                    </Link>
                    {canManage && (
                      <button
                        type="button"
                        disabled={isUpdatingRecheck}
                        onClick={() => { void handleRecheckAction('RESOLVE'); }}
                        className="secondary-action text-xs"
                      >
                        <CheckCircle2 aria-hidden="true" className="w-3.5 h-3.5" />
                        <span>{isUpdatingRecheck ? 'Updating…' : 'Resolve recheck'}</span>
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="text-xs text-slate-600">
                    Flag this batch for manual scan re-verification or tray re-candling if fertility variance or camera haze looks abnormal.
                  </p>
                  {canManage && (
                    <div className="flex flex-col sm:flex-row gap-2">
                      <input
                        type="text"
                        maxLength={250}
                        placeholder="Optional note (e.g., verify Day 10 borderline embryos)…"
                        value={recheckReason}
                        onChange={(e) => setRecheckReason(e.target.value)}
                        aria-label="Classification recheck reason"
                        className="flex-1 min-w-0 px-3 py-2 text-xs bg-card border border-input rounded-lg text-foreground"
                      />
                      <button
                        type="button"
                        disabled={isUpdatingRecheck}
                        onClick={() => { void handleRecheckAction('REQUEST'); }}
                        className="secondary-action text-xs shrink-0"
                      >
                        <RotateCcw aria-hidden="true" className="w-3.5 h-3.5" />
                        <span>{isUpdatingRecheck ? 'Flagging…' : 'Request recheck'}</span>
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Candling Sessions Shift Log with Throughput Speed */}
            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200 space-y-2.5">
              {(() => {
                const durationSummary = summarizeRunDurations(batchSessions);
                const totalDuration = durationSummary.totalDurationSeconds ?? selectedBatch.total_scan_duration_seconds ?? null;
                return (
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="font-bold text-slate-800 flex items-center gap-1.5">
                      <Clock aria-hidden="true" className="w-3.5 h-3.5 text-slate-600" />
                      <span>Operator Candling Sessions & Throughput</span>
                    </h4>
                    <span className="text-xs font-medium text-slate-600 tabular-nums">
                      {batchSessions.length} recorded
                      {totalDuration !== null && (
                        <>
                          {' · Total '}
                          <span title={formatRunDuration(totalDuration)} className="cursor-help underline decoration-dotted underline-offset-4 decoration-slate-400">
                            {formatReadableDuration(totalDuration)}
                          </span>
                        </>
                      )}
                      {durationSummary.untimedRuns > 0 && durationSummary.timedRuns > 0
                        ? ` (${durationSummary.timedRuns}/${durationSummary.totalRuns} timed)`
                        : ''}
                    </span>
                  </div>
                );
              })()}

              {isSessionLoading ? <p role="status" className="text-sm text-muted-foreground">Loading saved runs…</p> : batchSessions.length > 0 ? (
                <div className="space-y-2">
                  {batchSessions.map((s) => (
                    <div key={s.session_id} className="p-2.5 bg-card rounded-lg border border-slate-200 space-y-1.5 ">
                      <div className="flex flex-wrap items-center justify-between gap-2 font-medium">
                        <span className="font-bold text-foreground">
                          {s.stage} · Set {s.set_number ?? 1} · {s.ended_at ? 'Finished' : 'In progress'}
                        </span>
                        <span className="inline-flex items-center gap-1 text-[10px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200 px-2 py-0.5 rounded">
                          <Zap aria-hidden="true" className="w-3 h-3 text-emerald-600" />
                          {s.total_scanned} scans recorded
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600" title={formatRunTimeWindow(s.started_at, s.ended_at) ?? undefined}>
                        <span className="flex items-center gap-1">
                          <User aria-hidden="true" className="w-3 h-3 text-slate-400" />
                          {s.operator_name} • {s.device_id}
                        </span>
                        <span className="font-bold text-emerald-700">
                          {s.fertile_count} / {s.total_scanned} Fertile ({s.avg_inference_ms.toFixed(1)}ms)
                        </span>
                      </div>
                      <SessionThroughput session={s} />
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">{sessionError ? 'Saved runs are unavailable. Close and reopen this batch to retry.' : 'No candling sessions logged yet for this batch.'}</p>
              )}
            </div>

            {/* Official Report Exports & Certificate Trigger */}
            <div className="page-actions justify-end pt-3 border-t border-slate-200">
              <button
                type="button"
                onClick={() => handleOpenCertificate(selectedBatch)}
                className="secondary-action"
              >
                <FileText aria-hidden="true" className="w-3.5 h-3.5" />
                <span>View candling record</span>
              </button>

              <button
                type="button"
                onClick={() => { void handleDownloadBatchCsv(selectedBatch); }}
                disabled={isExportingCsv}
                className="secondary-action"
              >
                <Download aria-hidden="true" className="w-3.5 h-3.5" />
                <span>{isExportingCsv ? 'Exporting…' : 'Export CSV'}</span>
              </button>
            </div>
          </div>
        )}
      </Sheet>

      {/* Official Candling Quality Certificate Modal */}
      <CandlingCertificateModal
        isOpen={isCertificateOpen}
        onClose={() => setIsCertificateOpen(false)}
        batch={certificateBatch}
        penoyUnitPrice={penoyUnitPrice}
      />

      <ConfirmationModal
        isOpen={Boolean(breedToDelete)}
        onClose={() => { if (!isDeletingBreed) setBreedToDelete(null); }}
        onConfirm={handleConfirmDeleteBreed}
        title={breedToDelete ? `Delete "${breedToDelete.display_name}"?` : 'Delete breed?'}
        description="This removes the custom breed from all breed dropdowns. Breeds currently used by existing incubation batches cannot be deleted."
        confirmText="Delete breed"
        variant="danger"
        isLoading={isDeletingBreed}
      />

      <ConfirmationModal
        isOpen={deleteTargets.length > 0}
        onClose={() => { if (!isDeletingBatches) setDeleteTargets([]); }}
        onConfirm={handleConfirmDeleteBatches}
        title={deleteTargets.length === 1 ? `Delete ${deleteTargets[0].batch_code}?` : `Delete ${deleteTargets.length} selected batches?`}
        description="This permanently deletes the selected incubation batch records and any associated sessions or scans."
        confirmText={deleteTargets.length === 1 ? 'Delete batch' : `Delete ${deleteTargets.length} batches`}
        variant="danger"
        isLoading={isDeletingBatches}
      />

      {/* Deep Batch Analytics & Embryo Mortality Modal */}
      <BatchAnalyticsModal
        isOpen={isAnalyticsOpen}
        batchId={analyticsBatchId}
        onClose={() => {
          setIsAnalyticsOpen(false);
          setAnalyticsBatchId(null);
        }}
      />

      {/* Finalize Day 28 Hatch Modal */}
      <FinalizeHatchModal
        isOpen={isFinalizeOpen}
        batch={finalizeBatch}
        onClose={() => {
          setIsFinalizeOpen(false);
          setFinalizeBatch(null);
        }}
        onSuccess={() => {
          fetchBatches();
        }}
      />
    </div>
  );
};
