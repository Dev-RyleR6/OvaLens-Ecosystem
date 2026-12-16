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

  useEffect(() => {
    if (!releases.length) {
      setSelectedHistoryId('');
      return;
    }
    if (!releases.some(item => item.release_id === selectedHistoryId)) {
      const preferred = releases.find(
        item => Array.isArray(item.metrics?.training_history) && item.metrics.training_history.length > 0,
      ) ?? releases[0];
      setSelectedHistoryId(preferred.release_id);
    }
  }, [releases, selectedHistoryId]);

  const activeHistoryRelease = releases.find(item => item.release_id === selectedHistoryId) ?? releases[0];
  const historyPoints = activeHistoryRelease?.metrics?.training_history ?? [];
  const hasLossData = historyPoints.some(
    point => (
      point.train_box_loss !== undefined
      || point.val_box_loss !== undefined
      || point.train_cls_loss !== undefined
      || point.val_cls_loss !== undefined
    ),
  );

  const curveSummary = useMemo(() => {
    if (!historyPoints.length) return null;
    let peak50: { value: number; epoch: number } | null = null;
    let peak5095: { value: number; epoch: number } | null = null;
    let minValBox: { value: number; epoch: number } | null = null;
    for (const pt of historyPoints) {
      if (typeof pt.map50 === 'number' && (!peak50 || pt.map50 > peak50.value)) {
        peak50 = { value: pt.map50, epoch: pt.epoch };
      }
      if (typeof pt.map50_95 === 'number' && (!peak5095 || pt.map50_95 > peak5095.value)) {
        peak5095 = { value: pt.map50_95, epoch: pt.epoch };
      }
      if (typeof pt.val_box_loss === 'number' && (!minValBox || pt.val_box_loss < minValBox.value)) {
        minValBox = { value: pt.val_box_loss, epoch: pt.epoch };
      }
    }
    const first = historyPoints[0];
    const last = historyPoints[historyPoints.length - 1];
    return {
      peak50,
      peak5095,
      minValBox,
      firstEpoch: first.epoch,
      lastEpoch: last.epoch,
      pointCount: historyPoints.length,
      firstMap50: first.map50,
      finalMap50: last.map50,
      trainBoxStart: first.train_box_loss,
      trainBoxEnd: last.train_box_loss,
      valBoxStart: first.val_box_loss,
      valBoxEnd: last.val_box_loss,
      finalPrecision: last.precision,
      finalRecall: last.recall,
    };
  }, [historyPoints]);

  const curveGuidance = useMemo(() => {
    if (!curveSummary) return null;
    if (curveMode === 'accuracy') {
      const base = 'Higher curves indicate stronger validation detection (mAP@50 checks overall embryo/Penoy detection, while mAP@50-95 measures tighter bounding-box fit).';
      if (curveSummary.peak50 && typeof curveSummary.firstMap50 === 'number') {
        const pr = (typeof curveSummary.finalPrecision === 'number' && typeof curveSummary.finalRecall === 'number')
          ? ` (final Precision ${curveSummary.finalPrecision.toFixed(1)}%, Recall ${curveSummary.finalRecall.toFixed(1)}%)`
          : '';
        return `${base} mAP@50 moved from ${curveSummary.firstMap50.toFixed(1)}% at epoch ${curveSummary.firstEpoch} to a peak of ${curveSummary.peak50.value.toFixed(1)}% at epoch ${curveSummary.peak50.epoch}${pr}.`;
      }
      return base;
    }

    const base = 'Downward loss curves show the model learning cleanly; validation loss staying close to training loss indicates balanced generalization without overfitting.';
    if (
      typeof curveSummary.trainBoxStart === 'number'
      && typeof curveSummary.trainBoxEnd === 'number'
      && typeof curveSummary.valBoxEnd === 'number'
      && curveSummary.minValBox
    ) {
      const valRebounded = curveSummary.minValBox.value > 0 && curveSummary.valBoxEnd > curveSummary.minValBox.value * 1.15;
      const fitNote = valRebounded
        ? `validation box loss rose above its epoch ${curveSummary.minValBox.epoch} low (${curveSummary.minValBox.value.toFixed(3)}), suggesting late overfitting`
        : 'validation loss tracked downward smoothly alongside training';
      return `${base} Train box loss changed ${curveSummary.trainBoxStart.toFixed(3)} → ${curveSummary.trainBoxEnd.toFixed(3)} and validation box loss settled at ${curveSummary.valBoxEnd.toFixed(3)} (${fitNote}).`;
    }
    return base;
  }, [curveSummary, curveMode]);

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
            {releases.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <label className="sr-only" htmlFor={`${id}-history-select`}>Select model release curves</label>
                <select
                  id={`${id}-history-select`}
                  value={activeHistoryRelease?.release_id ?? ''}
                  onChange={e => setSelectedHistoryId(e.target.value)}
                  className="select-compact border border-[var(--input)]"
                >
                  {releases.map(rel => {
                    const hasCsv = Array.isArray(rel.metrics?.training_history) && rel.metrics.training_history.length > 0;
                    return (
                      <option key={rel.release_id} value={rel.release_id}>
                        {rel.version_tag}{hasCsv ? '' : ' (no CSV)'}
                      </option>
                    );
                  })}
                </select>
                {historyPoints.length > 0 && (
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
                )}
              </div>
            )}
          </div>
        </div>

        {historyPoints.length > 0 ? (
          <>
            {curveSummary && (
              <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 py-2.5 mb-3 border-y border-border text-xs tabular-nums" aria-label="Training curve summary">
                <div>
                  <dt className="text-slate-500">Peak mAP@50</dt>
                  <dd className="font-semibold text-foreground mt-0.5">
                    {curveSummary.peak50 ? `${curveSummary.peak50.value.toFixed(1)}% · Ep ${curveSummary.peak50.epoch}` : '—'}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Best mAP@50-95</dt>
                  <dd className="font-semibold text-foreground mt-0.5">
                    {curveSummary.peak5095 ? `${curveSummary.peak5095.value.toFixed(1)}% · Ep ${curveSummary.peak5095.epoch}` : '—'}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">
                    {typeof curveSummary.trainBoxStart === 'number' && typeof curveSummary.trainBoxEnd === 'number'
                      ? 'Box loss (train / val)'
                      : 'Final Precision / Recall'}
                  </dt>
                  <dd className="font-semibold text-foreground mt-0.5">
                    {typeof curveSummary.trainBoxStart === 'number' && typeof curveSummary.trainBoxEnd === 'number'
                      ? `${curveSummary.trainBoxStart.toFixed(2)} → ${curveSummary.trainBoxEnd.toFixed(2)}${
                          typeof curveSummary.valBoxEnd === 'number' ? ` · val ${curveSummary.valBoxEnd.toFixed(2)}` : ''
                        }`
                      : `${typeof curveSummary.finalPrecision === 'number' ? `${curveSummary.finalPrecision.toFixed(1)}%` : '—'} / ${
                          typeof curveSummary.finalRecall === 'number' ? `${curveSummary.finalRecall.toFixed(1)}%` : '—'
                        }`}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Logged span</dt>
                  <dd className="font-semibold text-foreground mt-0.5">
                    Ep {curveSummary.firstEpoch}–{curveSummary.lastEpoch} ({curveSummary.pointCount} pts)
                  </dd>
                </div>
              </dl>
            )}
            {curveGuidance && (
              <p className="text-xs text-slate-600 leading-relaxed mb-3">
                {curveGuidance}
              </p>
            )}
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
            No <code>results.csv</code> epoch log is attached to <strong>{activeHistoryRelease?.version_tag}</strong> yet. Click Edit on that release row (or attach <code>results.csv</code> on upload) to view its training curves and summary.
          </p>
        )}
      </section>
    </div>
  );
}
