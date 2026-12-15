import type { BatchSummary } from '../types';
import { Badge } from './Badge';

const stageLabels = { SETTING: 'Day 0 setting', DAY_10: 'Day 10 candling', HATCHED: 'Day 28 hatched', COMPLETED: 'Completed' };

export function BatchIncubationStatus({ batch }: { batch: BatchSummary }) {
  const finished = ['COMPLETED', 'ARCHIVED'].includes(batch.status) || batch.current_stage === 'COMPLETED';
  const status = finished ? (batch.status === 'ARCHIVED' ? 'ARCHIVED' : 'COMPLETED') : batch.milestone_alert?.split(':')[0] || batch.status;
  const isPartial = batch.current_stage === 'SETTING' && (batch.candling_status === 'PARTIAL' || (batch.total_scanned ?? 0) > 0);
  const stageText = isPartial
    ? `Partial (${(batch.total_scanned ?? 0).toLocaleString()}/${(batch.initial_egg_count ?? 0).toLocaleString()})`
    : stageLabels[batch.current_stage];
  return <div className="batch-stage" title={batch.milestone_alert || undefined}>
    <Badge type="status" value={status} />
    {!finished && <span className="batch-stage-description">{stageText}</span>}
  </div>;
}
