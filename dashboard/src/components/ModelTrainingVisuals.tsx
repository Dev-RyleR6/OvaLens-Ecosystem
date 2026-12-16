import { useEffect, useId, useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { ModelRelease } from '../types';

interface ModelTrainingVisualsProps {
  releases: ModelRelease[];
}

export function ModelTrainingVisuals({ releases }: ModelTrainingVisualsProps) {
  const id = useId();
  const [selectedHistoryId, setSelectedHistoryId] = useState('');
  const [curveMode, setCurveMode] = useState<'accuracy' | 'loss'>('accuracy');

  const releasesWithHistory = useMemo(
    () => releases.filter(item => Array.isArray(item.metrics?.training_history) && item.metrics.training_history.length > 0),
    [releases],
  );

  useEffect(() => {
    if (!releasesWithHistory.length) {
      setSelectedHistoryId('');
      return;
    }
    if (!releasesWithHistory.some(item => item.release_id === selectedHistoryId)) {
      setSelectedHistoryId(releasesWithHistory[0].release_id);
    }
  }, [releasesWithHistory, selectedHistoryId]);

  const activeHistoryRelease = releasesWithHistory.find(item => item.release_id === selectedHistoryId) ?? releasesWithHistory[0];
  const historyPoints = activeHistoryRelease?.metrics?.training_history ?? [];
  const hasLossData = historyPoints.some(
    point => (
      point.train_box_loss !== undefined
      || point.val_box_loss !== undefined
      || point.train_cls_loss !== undefined
      || point.val_cls_loss !== undefined
    ),
  );

  useEffect(() => {
    if (curveMode === 'loss' && !hasLossData) {
      setCurveMode('accuracy');
    }
  }, [curveMode, hasLossData]);

  const comparisonData = useMemo(
    () => releases.slice(0, 10).map(rel => ({
      tag: rel.version_tag,
      map50: typeof rel.metrics?.map50 === 'number' ? rel.metrics.map50 : 0,
      map50_95: typeof rel.metrics?.map50_95 === 'number' ? rel.metrics.map50_95 : 0,
      f1: typeof rel.metrics?.f1 === 'number' ? rel.metrics.f1 : 0,
      benchmark_ms: rel.metrics?.benchmark_ms,
      precision: rel.metrics?.precision,
      recall: rel.metrics?.recall,
    })),
    [releases],
  );

  const tooltipStyle = {
    backgroundColor: 'var(--card)',
    borderColor: 'var(--border)',
    color: 'var(--foreground)',
    borderRadius: 8,
    fontSize: 12,
  };

  if (!releases.length) return null;

  return (
    <div className="operational-charts">
      <section className="chart-panel" aria-labelledby={`${id}-compare`}>
        <div className="chart-heading">
          <h3 id={`${id}-compare`} className="text-base font-semibold text-foreground">
            Release benchmark comparison
          </h3>
          <p>
            Validation accuracy metrics (mAP@50, mAP@50-95, and F1) across uploaded model releases.
          </p>
        </div>

        <div className="h-[260px] w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={comparisonData} margin={{ top: 8, right: 16, bottom: 8, left: 0 }} barCategoryGap="24%">
              <CartesianGrid vertical={false} stroke="var(--border)" />
              <XAxis
                dataKey="tag"
                tick={{ fill: 'var(--foreground)', fontSize: 12 }}
                tickLine={false}
                interval={0}
                angle={comparisonData.length > 4 ? -15 : 0}
                textAnchor={comparisonData.length > 4 ? 'end' : 'middle'}
                height={comparisonData.length > 4 ? 46 : 30}
              />
              <YAxis
                domain={[0, 100]}
                tick={{ fill: 'var(--foreground)', fontSize: 12 }}
                tickLine={false}
                axisLine={false}
                unit="%"
              />
              <Tooltip
                contentStyle={tooltipStyle}
                formatter={(value: number, name: string) => [`${Number(value).toFixed(1)}%`, name]}
                cursor={{ fill: 'var(--border)', opacity: 0.3 }}
              />
              <Bar dataKey="map50" name="mAP@50" fill="var(--success-ink)" maxBarSize={22} isAnimationActive={false} />
              <Bar dataKey="f1" name="F1 Score" fill="var(--brand-ink)" maxBarSize={22} isAnimationActive={false} />
              <Bar dataKey="map50_95" name="mAP@50-95" fill="#64748B" maxBarSize={22} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="chart-legend" aria-label="Comparison legend">
          <span><i style={{ background: 'var(--success-ink)' }} aria-hidden="true" />mAP@50</span>
          <span><i style={{ background: 'var(--brand-ink)' }} aria-hidden="true" />F1 Score</span>
          <span><i style={{ background: '#64748B' }} aria-hidden="true" />mAP@50-95</span>
        </div>

        <details className="chart-values">
          <summary>View exact benchmark values</summary>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Model release benchmark table">
            <table>
              <caption className="sr-only">Model release benchmark values</caption>
              <thead>
                <tr>
                  <th scope="col">Release</th>
                  <th scope="col">mAP@50</th>
                  <th scope="col">mAP@50-95</th>
                  <th scope="col">Precision</th>
                  <th scope="col">Recall</th>
                  <th scope="col">F1</th>
                  <th scope="col">Latency</th>
                </tr>
              </thead>
              <tbody>
                {comparisonData.map(row => (
                  <tr key={row.tag}>
                    <th scope="row">{row.tag}</th>
                    <td className="tabular-nums">{row.map50 ? `${row.map50.toFixed(1)}%` : '—'}</td>
                    <td className="tabular-nums">{row.map50_95 ? `${row.map50_95.toFixed(1)}%` : '—'}</td>
                    <td className="tabular-nums">{typeof row.precision === 'number' ? `${row.precision.toFixed(1)}%` : '—'}</td>
                    <td className="tabular-nums">{typeof row.recall === 'number' ? `${row.recall.toFixed(1)}%` : '—'}</td>
                    <td className="tabular-nums">{row.f1 ? `${row.f1.toFixed(1)}%` : '—'}</td>
                    <td className="tabular-nums">{typeof row.benchmark_ms === 'number' ? `${row.benchmark_ms} ms` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

      <section className="chart-panel" aria-labelledby={`${id}-curves`}>
        <div className="chart-heading">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 id={`${id}-curves`} className="text-base font-semibold text-foreground">
                Training curves (results.csv)
              </h3>
              <p>Epoch-by-epoch validation accuracy and training loss parsed from Ultralytics CSV logs.</p>
            </div>
            {releasesWithHistory.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                {releasesWithHistory.length > 1 && (
                  <label className="sr-only" htmlFor={`${id}-history-select`}>Select release curves</label>
                )}
                {releasesWithHistory.length > 1 && (
                  <select
                    id={`${id}-history-select`}
                    value={activeHistoryRelease?.release_id ?? ''}
                    onChange={e => setSelectedHistoryId(e.target.value)}
                    className="select-compact border border-[var(--input)]"
                  >
                    {releasesWithHistory.map(rel => (
                      <option key={rel.release_id} value={rel.release_id}>{rel.version_tag}</option>
                    ))}
                  </select>
                )}
                <div className="view-switch" role="group" aria-label="Training curve series">
                  <button
                    type="button"
                    aria-pressed={curveMode === 'accuracy'}
                    onClick={() => setCurveMode('accuracy')}
                    className="secondary-action text-xs px-3"
                  >
                    Accuracy
                  </button>
                  <button
                    type="button"
                    aria-pressed={curveMode === 'loss'}
                    disabled={!hasLossData}
                    onClick={() => setCurveMode('loss')}
                    className="secondary-action text-xs px-3"
                  >
                    Loss
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>

        {historyPoints.length > 0 ? (
          <>
            <div className="h-[260px] w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                {curveMode === 'accuracy' ? (
                  <LineChart data={historyPoints} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                    <CartesianGrid vertical={false} stroke="var(--border)" />
                    <XAxis dataKey="epoch" tick={{ fill: 'var(--foreground)', fontSize: 12 }} tickLine={false} />
                    <YAxis domain={[0, 100]} unit="%" tick={{ fill: 'var(--foreground)', fontSize: 12 }} tickLine={false} axisLine={false} />
                    <Tooltip
                      contentStyle={tooltipStyle}
                      labelFormatter={label => `Epoch ${label}`}
                      formatter={(value: number, name: string) => [`${Number(value).toFixed(1)}%`, name]}
                    />
                    <Line type="monotone" dataKey="map50" name="mAP@50" stroke="var(--success-ink)" strokeWidth={2} dot={false} isAnimationActive={false} />
                    <Line type="monotone" dataKey="map50_95" name="mAP@50-95" stroke="#64748B" strokeWidth={2} dot={false} isAnimationActive={false} />
                    <Line type="monotone" dataKey="precision" name="Precision" stroke="var(--brand-ink)" strokeWidth={1.75} dot={false} isAnimationActive={false} />
                    <Line type="monotone" dataKey="recall" name="Recall" stroke="#D97706" strokeWidth={1.75} dot={false} isAnimationActive={false} />
                  </LineChart>
                ) : (
                  <LineChart data={historyPoints} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                    <CartesianGrid vertical={false} stroke="var(--border)" />
                    <XAxis dataKey="epoch" tick={{ fill: 'var(--foreground)', fontSize: 12 }} tickLine={false} />
                    <YAxis domain={[0, 'auto']} tick={{ fill: 'var(--foreground)', fontSize: 12 }} tickLine={false} axisLine={false} />
                    <Tooltip
                      contentStyle={tooltipStyle}
                      labelFormatter={label => `Epoch ${label}`}
                      formatter={(value: number, name: string) => [Number(value).toFixed(4), name]}
                    />
                    <Line type="monotone" dataKey="train_box_loss" name="Train box loss" stroke="var(--brand-ink)" strokeWidth={2} dot={false} isAnimationActive={false} />
                    <Line type="monotone" dataKey="val_box_loss" name="Val box loss" stroke="#D97706" strokeWidth={2} dot={false} isAnimationActive={false} />
                    <Line type="monotone" dataKey="train_cls_loss" name="Train cls loss" stroke="var(--success-ink)" strokeWidth={1.75} dot={false} isAnimationActive={false} />
                    <Line type="monotone" dataKey="val_cls_loss" name="Val cls loss" stroke="#64748B" strokeWidth={1.75} dot={false} isAnimationActive={false} />
                  </LineChart>
                )}
              </ResponsiveContainer>
            </div>

            {curveMode === 'accuracy' ? (
              <div className="chart-legend" aria-label="Accuracy curve legend">
                <span><i style={{ background: 'var(--success-ink)' }} aria-hidden="true" />mAP@50</span>
                <span><i style={{ background: '#64748B' }} aria-hidden="true" />mAP@50-95</span>
                <span><i style={{ background: 'var(--brand-ink)' }} aria-hidden="true" />Precision</span>
                <span><i style={{ background: '#D97706' }} aria-hidden="true" />Recall</span>
              </div>
            ) : (
              <div className="chart-legend" aria-label="Loss curve legend">
                <span><i style={{ background: 'var(--brand-ink)' }} aria-hidden="true" />Train box loss</span>
                <span><i style={{ background: '#D97706' }} aria-hidden="true" />Val box loss</span>
                <span><i style={{ background: 'var(--success-ink)' }} aria-hidden="true" />Train cls loss</span>
                <span><i style={{ background: '#64748B' }} aria-hidden="true" />Val cls loss</span>
              </div>
            )}

            <details className="chart-values">
              <summary>View epoch data ({historyPoints.length} points · {activeHistoryRelease?.version_tag})</summary>
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Epoch training history">
                <table>
                  <caption className="sr-only">Epoch training history for {activeHistoryRelease?.version_tag}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Epoch</th>
                      <th scope="col">mAP@50</th>
                      <th scope="col">mAP@50-95</th>
                      <th scope="col">Precision</th>
                      <th scope="col">Recall</th>
                      {hasLossData && <th scope="col">Train box</th>}
                      {hasLossData && <th scope="col">Val box</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {historyPoints.map(pt => (
                      <tr key={pt.epoch}>
                        <th scope="row" className="tabular-nums">{pt.epoch}</th>
                        <td className="tabular-nums">{typeof pt.map50 === 'number' ? `${pt.map50.toFixed(1)}%` : '—'}</td>
                        <td className="tabular-nums">{typeof pt.map50_95 === 'number' ? `${pt.map50_95.toFixed(1)}%` : '—'}</td>
                        <td className="tabular-nums">{typeof pt.precision === 'number' ? `${pt.precision.toFixed(1)}%` : '—'}</td>
                        <td className="tabular-nums">{typeof pt.recall === 'number' ? `${pt.recall.toFixed(1)}%` : '—'}</td>
                        {hasLossData && <td className="tabular-nums">{typeof pt.train_box_loss === 'number' ? pt.train_box_loss.toFixed(4) : '—'}</td>}
                        {hasLossData && <td className="tabular-nums">{typeof pt.val_box_loss === 'number' ? pt.val_box_loss.toFixed(4) : '—'}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        ) : (
          <p className="chart-empty" role="status">
            No release includes an epoch-by-epoch <code>results.csv</code> curve yet. Click Edit on any release (or attach <code>results.csv</code> during upload) to chart training accuracy and loss curves.
          </p>
        )}
      </section>
    </div>
  );
}
