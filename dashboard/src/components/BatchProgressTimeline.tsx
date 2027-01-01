import React from 'react';
import { BatchStage } from '../types';
import { Check } from 'lucide-react';

interface BatchProgressTimelineProps {
  currentStage: BatchStage;
  setDate?: string;
}

export const BatchProgressTimeline: React.FC<BatchProgressTimelineProps> = ({ currentStage }) => {
  const stages = [
    { key: 'SETTING', day: 'Day 0', title: 'Incubator Set', desc: 'Initial tray load' },
    { key: 'DAY_10', day: 'Day 10', title: 'Candling', desc: 'Fertility classification' },
    { key: 'HATCHED', day: 'Day 28', title: 'Hatch Harvest', desc: 'Duckling takeoff' },
  ];

  const getStageIndex = (stage: BatchStage) => {
    switch (stage) {
      case 'SETTING': return 0;
      case 'DAY_10': return 1;
      case 'HATCHED':
      case 'COMPLETED': return 2;
      default: return 0;
    }
  };

  const currentIndex = getStageIndex(currentStage);

  return (
    <div className="w-full py-4">
      <div className="relative flex items-start justify-between">
        {/* Background Track Line (constrained to center of first and last circles) */}
        <div className="absolute top-4 left-12 right-12 h-1 -translate-y-1/2 bg-slate-200 rounded-full overflow-hidden z-0">
          {/* Active Track Line */}
          <div
            className="h-full bg-primary rounded-full transition-all duration-300"
            style={{ width: `${(currentIndex / (stages.length - 1)) * 100}%` }}
          />
        </div>

        {stages.map((st, idx) => {
          const isCompleted = idx < currentIndex || currentStage === 'HATCHED' || currentStage === 'COMPLETED';
          const isCurrent = idx === currentIndex && currentStage !== 'HATCHED' && currentStage !== 'COMPLETED';

          let circleStyle = "bg-card text-slate-400 border-slate-300";
          if (isCompleted) {
            circleStyle = "bg-primary text-white border-primary";
          } else if (isCurrent) {
            circleStyle = "bg-card text-brand border-brand ring-4 ring-maroon-100";
          }

          return (
            <div key={st.key} className="relative z-10 flex flex-col items-center text-center w-24">
              <div
                className={`w-8 h-8 rounded-full border-2 flex items-center justify-center text-xs font-bold transition-all  ${circleStyle}`}
              >
                {isCompleted ? <Check className="w-4 h-4" /> : idx + 1}
              </div>
              <span className="mt-2 text-xs font-bold text-foreground">
                {st.day}
              </span>
              <span className="text-[11px] font-semibold text-slate-700 leading-tight">
                {st.title}
              </span>
              <span className="text-[10px] text-slate-500 hidden sm:block mt-0.5">
                {st.desc}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
