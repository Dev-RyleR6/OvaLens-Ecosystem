import { CloseButton } from './ui/CloseButton';
import { useDialogAccessibility } from '@/hooks/useDialogAccessibility';
import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import {
  TrendingUp,
  Coins,
  Zap,
  Egg,
  Calendar,
  Layers,
  Activity,
  Award,
  CheckCircle2,
  Clock,
  User,
  PieChart as PieIcon,
} from 'lucide-react';
import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
} from 'recharts';
import { apiClient } from '../api/client';
import { BatchAnalyticsResponse } from '../types';
import { formatReadableDuration, formatRunDuration, formatRunTimeWindow, summarizeRunDurations } from '../utils/sessionMetrics';
import { useModalAnimation } from '@/hooks/useModalAnimation';
import { cn } from '@/lib/utils';

interface BatchAnalyticsModalProps {
  batchId: string | null;
  isOpen: boolean;
  onClose: () => void;
}

const COLORS = ['var(--success-ink)', 'var(--chart-reject)', 'var(--brand-ink)'];

export const BatchAnalyticsModal: React.FC<BatchAnalyticsModalProps> = ({
  batchId,
  isOpen,
  onClose,
}) => {
  const lastBatchIdRef = React.useRef(batchId);
  if (batchId) lastBatchIdRef.current = batchId;
  const displayBatchId = batchId || lastBatchIdRef.current;

  const [error, setError] = useState(false);
  const [data, setData] = useState<BatchAnalyticsResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const { shouldRender, isClosing } = useModalAnimation(isOpen, 220);
  const dialogRef = useDialogAccessibility(isOpen && shouldRender, onClose, 'Batch details');

  useEffect(() => {
    if (isOpen && displayBatchId) {
      setIsLoading(true);
      setError(false);
      setData(null);
      apiClient
        .getBatchAnalytics(displayBatchId)
        .then((res) => setData(res))
        .catch(() => setError(true))
        .finally(() => setIsLoading(false));
    }
  }, [isOpen, displayBatchId]);

  if (!shouldRender || !displayBatchId) return null;

  const pieData = data
    ? [
        { name: 'Fertile', value: data.fertile_day_10, color: 'var(--success-ink)' },
        { name: 'Infertile', value: data.infertile_penoy_day_10, color: 'var(--chart-reject)' },
      ]
    : [];

  return createPortal(
    <div ref={dialogRef} className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6 overflow-y-auto">
      {/* Backdrop */}
      <div
        className={cn(
          "fixed inset-0 bg-slate-900/65  transition-opacity",
          isClosing ? "animate-modal-backdrop-exit" : "animate-modal-backdrop"
        )}
        onClick={onClose}
      />

      <div
        className={cn(
          "bg-card border border-slate-200/90 rounded-2xl shadow-2xl max-w-4xl w-full max-h-[calc(100dvh-1.5rem)] sm:max-h-[90vh] flex flex-col overflow-hidden z-10 my-auto",
          isClosing ? "animate-modal-content-exit" : "animate-modal-content"
        )}
      >
        {/* Modal Header */}
        <div className="p-4 sm:p-6 border-b border-slate-100 flex items-center justify-between bg-card/95  flex-shrink-0 z-10">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-maroon-50 border border-maroon-200 text-brand flex items-center justify-center font-semibold flex-shrink-0">
              <Activity className="w-4 h-4 sm:w-5 sm:h-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                <h2 className="text-base sm:text-lg font-bold text-slate-900 leading-tight">
                  {data?.batch_code || displayBatchId} Analytics
                </h2>
                <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-maroon-50 text-brand border border-maroon-200">
                  {data?.breed || 'Breed unavailable'}
                </span>
                <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-700">
                  {data?.incubator_id}
                </span>
              </div>
              <p className="text-[11px] sm:text-xs text-slate-500 mt-0.5">
                Embryo viability, Day 10 candling breakdown, and financial salvage metrics.
              </p>
            </div>
          </div>

          <CloseButton aria-label="Close batch details" onClick={onClose} />
        </div>

        {/* Modal Content */}
        <div className="p-4 sm:p-6 overflow-y-auto custom-scrollbar flex-1 space-y-6">
          {error && <p role="alert" className="text-red-800">Batch details could not be loaded. Close and reopen the batch to retry.</p>}
          {isLoading ? (
            <div className="py-20 text-center text-xs text-slate-500 font-medium">
              Loading deep batch analytics...
            </div>
          ) : data ? (
            <>
              {/* Top KPI Cards Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
                <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 space-y-1">
                  <div className="flex items-center justify-between text-slate-500 text-[11px] font-semibold">
                    <span>Day 10 Fertility</span>
                    <TrendingUp className="w-4 h-4 text-emerald-600" />
                  </div>
                  <div className="text-2xl font-semibold text-slate-900 tracking-tight">
                    {data.day_10_fertility_rate}%
                  </div>
                  <p className="text-[10px] text-slate-500">
                    {data.fertile_day_10} viable / {data.total_scanned_day_10} eggs
                  </p>
                </div>

                <div className="bg-amber-50/50 border border-amber-200 rounded-xl p-4 space-y-1">
                  <div className="flex items-center justify-between text-amber-700 text-[11px] font-semibold">
                    <span>Penoy Salvaged</span>
                    <Coins className="w-4 h-4 text-amber-600" />
                  </div>
                  <div className="text-2xl font-semibold text-amber-900 tracking-tight">
                    ₱{data.penoy_salvage_value_php.toLocaleString('en-PH', { minimumFractionDigits: 2 })}
                  </div>
                  <p className="text-[10px] text-amber-700">
                    {data.infertile_penoy_day_10} eggs @ ₱14.00/ea
                  </p>
                </div>

                <div className="bg-emerald-50/50 border border-emerald-200 rounded-xl p-4 space-y-1">
                  <div className="flex items-center justify-between text-emerald-700 text-[11px] font-semibold">
                    <span>Power Saved</span>
                    <Zap className="w-4 h-4 text-emerald-600" />
                  </div>
                  <div className="text-2xl font-semibold text-emerald-900 tracking-tight">
                    ₱{data.electricity_saved_php.toLocaleString('en-PH', { minimumFractionDigits: 2 })}
                  </div>
                  <p className="text-[10px] text-emerald-700">
                    Day 10 early cull savings
                  </p>
                </div>

                <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 space-y-1">
                  <div className="flex items-center justify-between text-slate-500 text-[11px] font-semibold">
                    <span>Hatchability Rate</span>
                    <Award className="w-4 h-4 text-brand" />
                  </div>
                  <div className="text-2xl font-semibold text-slate-900 tracking-tight">
                    {data.current_stage === 'HATCHED' || data.status === 'COMPLETED' ? `${data.actual_hatchability_rate}%` : 'Pending'}
                  </div>
                  <p className="text-[10px] text-slate-500">
                    {data.hatched_count} hatched / {data.initial_egg_count} set
                  </p>
                </div>
              </div>

              {/* Visual Distribution Charts */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* Donut Chart */}
                <div className="bg-card border border-slate-200 rounded-xl p-4  space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold text-slate-900">
                      Day 10 Class Distribution
                    </h3>
                    <span className="text-[11px] text-slate-500 font-medium">
                      Total: {data.total_scanned_day_10} eggs
                    </span>
                  </div>

                  <div className="h-48 w-full flex items-center justify-center">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={pieData}
                          dataKey="value"
                          nameKey="name"
                          cx="50%"
                          cy="50%"
                          innerRadius={45}
                          outerRadius={70}
                          paddingAngle={3}
                        >
                          {pieData.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={entry.color} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            backgroundColor: 'var(--card)',
                            borderColor: 'var(--border)',
                            color: 'var(--foreground)',
                            borderRadius: 8,
                            fontSize: 13,
                          }}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100 text-center text-xs">
                    <div>
                      <div className="text-emerald-700 font-bold">{data.fertile_day_10}</div>
                      <div className="text-[10px] text-slate-500 font-medium">Fertile</div>
                    </div>
                    <div>
                      <div className="text-red-700 font-semibold">{data.infertile_penoy_day_10}</div>
                      <div className="text-[10px] text-slate-500 font-medium">Infertile (Penoy)</div>
                    </div>
                  </div>
                </div>

                {/* Batch Timeline & Incubation Parameters */}
                <div className="bg-card border border-slate-200 rounded-xl p-4  space-y-3 flex flex-col justify-between">
                  <div>
                    <h3 className="text-xs font-bold text-slate-900 pb-2 border-b border-slate-100">
                      Incubation Progress & Lifecycle
                    </h3>
                    <div className="space-y-3 pt-3 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="text-slate-500">Current Stage:</span>
                        <span className="font-bold text-slate-800 bg-slate-100 px-2 py-0.5 rounded">
                          {data.current_stage}
                        </span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-slate-500">Elapsed Time:</span>
                        <span className="font-bold text-slate-800">
                          {data.elapsed_days} / 28 Days
                        </span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-slate-500">Set Date:</span>
                        <span className="font-semibold text-slate-800">
                          {new Date(data.set_date).toLocaleDateString()}
                        </span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-slate-500">Target Hatch Date:</span>
                        <span className="font-semibold text-slate-800">
                          {new Date(data.target_hatch_date).toLocaleDateString()}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="p-3 bg-slate-50 rounded-lg border border-slate-200 text-xs text-slate-600">
                    <p className="font-bold text-slate-800 mb-0.5">Commercial Recommendation:</p>
                    {data.infertile_penoy_day_10 > 0 ? (
                      <p>
                        Transfer {data.infertile_penoy_day_10} culled penoy eggs immediately to cold room (10-15°C) to maintain market freshness @ ₱14.00.
                      </p>
                    ) : (
                      <p>Continue the hatchery's post-candling incubation protocol.</p>
                    )}
                  </div>
                </div>
              </div>

              {/* Candling Sessions Log */}
              <div className="bg-card border border-slate-200 rounded-xl p-4 space-y-3">
                {(() => {
                  const summary = summarizeRunDurations(data.sessions);
                  const totalDuration = data.total_scan_duration_seconds ?? summary.totalDurationSeconds;
                  return (
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-bold text-slate-900">
                        Candling Runs & Conveyor Throughput
                      </h3>
                      {data.sessions.length > 0 && (
                        <span className="text-xs text-slate-600 tabular-nums">
                          Total scan duration:{' '}
                          <strong
                            title={totalDuration != null ? formatRunDuration(totalDuration) : undefined}
                            className="text-slate-900 cursor-help underline decoration-dotted underline-offset-4 decoration-slate-400"
                          >
                            {formatReadableDuration(totalDuration ?? null)}
                          </strong>
                          {summary.untimedRuns > 0 && summary.timedRuns > 0
                            ? ` (${summary.timedRuns} of ${summary.totalRuns} runs timed)`
                            : ''}
                        </span>
                      )}
                    </div>
                  );
                })()}

                {data.sessions.length === 0 ? (
                  <p className="text-xs text-slate-400 py-4 text-center">
                    No candling runs recorded yet for this batch.
                  </p>
                ) : (
                  <div className="table-scroll" tabIndex={0} role="region" aria-label="Candling runs table, scroll horizontally on smaller screens">
                    <table className="w-full min-w-[680px] text-xs text-left">
                      <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
                        <tr>
                          <th scope="col" className="py-2 px-3 font-semibold">Stage</th>
                          <th scope="col" className="py-2 px-3 font-semibold">Operator</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Duration</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Throughput</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Scanned</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Fertile</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Penoy</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Fertility Rate</th>
                          <th scope="col" className="py-2 px-3 font-semibold text-right">Avg ONNX Latency</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {data.sessions.map((s) => {
                          const windowText = formatRunTimeWindow(s.started_at, s.ended_at);
                          const exactDuration = formatRunDuration(s.duration_seconds);
                          const durationTitle = windowText ? `${exactDuration} · ${windowText}` : exactDuration;
                          return (
                          <tr key={s.session_id} className="hover:bg-slate-50/50">
                            <td className="py-2 px-3 font-bold text-slate-900">{s.stage} · Set {s.set_number ?? 1}</td>
                            <td className="py-2 px-3 text-slate-600">{s.operator_name}</td>
                            <td className="py-2 px-3 text-right tabular-nums text-slate-700">
                              <span title={durationTitle} className="cursor-help underline decoration-dotted underline-offset-4 decoration-slate-400">
                                {formatReadableDuration(s.duration_seconds)}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-right tabular-nums text-slate-700">
                              {s.eggs_per_minute === null ? '—' : `${s.eggs_per_minute.toFixed(1)} / min`}
                            </td>
                            <td className="py-2 px-3 text-right font-semibold text-slate-900">{s.total_scanned}</td>
                            <td className="py-2 px-3 text-right text-emerald-700 font-bold">{s.fertile_count}</td>
                            <td className="py-2 px-3 text-right text-amber-700 font-bold">{s.infertile_count}</td>
                            <td className="py-2 px-3 text-right font-bold text-brand">{s.fertility_rate}%</td>
                            <td className="py-2 px-3 text-right text-slate-500">{s.avg_inference_ms} ms</td>
                          </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          ) : null}
        </div>
      </div>
    </div>,
    document.body
  );
};
