import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Trash2 } from 'lucide-react';
import type { BreedItem } from '../types';

interface BreedSelectProps {
  id?: string;
  breeds: BreedItem[];
  value: string;
  defaultCodes: Set<string>;
  canDelete?: boolean;
  disabled?: boolean;
  onChange: (breedCode: string) => void;
  onRequestDelete?: (breed: BreedItem) => void;
}

export const BreedSelect: React.FC<BreedSelectProps> = ({
  id,
  breeds,
  value,
  defaultCodes,
  canDelete = false,
  disabled = false,
  onChange,
  onRequestDelete,
}) => {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const selected = breeds.find((item) => item.breed_code === value);

  useEffect(() => {
    if (!open) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative flex-1 min-w-0">
      <button
        id={id}
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="w-full h-11 pl-3 pr-3 text-xs bg-card border border-border rounded-lg text-foreground font-medium flex items-center justify-between gap-2 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 hover:border-slate-400 transition-colors cursor-pointer disabled:opacity-50"
      >
        <span className="truncate">{selected?.display_name || value}</span>
        <ChevronDown
          aria-hidden="true"
          className={`w-4 h-4 shrink-0 text-slate-500 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open && (
        <ul
          role="listbox"
          aria-label="Select duck breed"
          className="absolute z-50 left-0 right-0 mt-1 max-h-56 overflow-y-auto rounded-lg border border-border bg-card shadow-lg py-1"
        >
          {breeds.map((item) => {
            const isSelected = item.breed_code === value;
            const isCustom = !defaultCodes.has(item.breed_code);
            return (
              <li
                key={item.breed_code}
                role="option"
                aria-selected={isSelected}
                className={`flex items-center justify-between gap-1.5 px-2.5 py-1.5 text-xs transition-colors ${
                  isSelected ? 'bg-brand/5 text-brand font-semibold' : 'text-foreground hover:bg-slate-100'
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    onChange(item.breed_code);
                    setOpen(false);
                  }}
                  className="flex-1 min-w-0 flex items-center gap-1.5 text-left py-0.5 cursor-pointer"
                >
                  <span className="truncate">{item.display_name}</span>
                  {isSelected && <Check aria-hidden="true" className="w-3.5 h-3.5 shrink-0 text-brand" />}
                </button>
                {canDelete && isCustom && onRequestDelete && (
                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation();
                      setOpen(false);
                      onRequestDelete(item);
                    }}
                    aria-label={`Delete ${item.display_name}`}
                    title={`Delete ${item.display_name}`}
                    className="!min-w-0 !min-h-0 !p-0 w-5 h-5 inline-flex items-center justify-center shrink-0 bg-transparent hover:bg-transparent text-slate-400 hover:text-red-600 transition-colors cursor-pointer"
                  >
                    <Trash2 aria-hidden="true" className="w-3.5 h-3.5" />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
};
