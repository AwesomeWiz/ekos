import { useEffect, useRef, useState } from 'react';
import { ListFilter, Network, RotateCcw, Search } from 'lucide-react';

export const graphTypes = ['Person', 'Commit', 'GitHub Repository', 'GitHub Issue', 'GitHub Pull Request'];
interface GraphToolbarProps {
  query: string;
  onQuery: (value: string) => void;
  types: string[];
  onTypes: (value: string[]) => void;
  hops: number;
  onHops: (value: number) => void;
  onReset: () => void;
}
export function GraphToolbar({ query, onQuery, types, onTypes, hops, onHops, onReset }: GraphToolbarProps) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filters = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!filtersOpen) return;
    function close(e: PointerEvent) {
      if (!filters.current?.contains(e.target as Node)) setFiltersOpen(false);
    }
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setFiltersOpen(false);
        filters.current?.querySelector('button')?.focus();
      }
    }
    document.addEventListener('pointerdown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [filtersOpen]);
  return (
    <div className="graph-toolbar">
      <label className="graph-search">
        <Search size={17} aria-hidden="true" />
        <input
          placeholder="Search the knowledge graph..."
          aria-label="Search the knowledge graph"
          value={query}
          onChange={(event) => onQuery(event.target.value)}
        />
      </label>
      <div className="filter-control" ref={filters}>
        <button
          className={`toolbar-button ${types.length < graphTypes.length ? 'filter-active' : ''}`}
          aria-expanded={filtersOpen}
          aria-controls="graph-filters"
          onClick={() => setFiltersOpen((open) => !open)}
        >
          <ListFilter size={15} />
          Filter{types.length < graphTypes.length && <span>({types.length})</span>}
        </button>
        {filtersOpen && (
          <fieldset id="graph-filters" className="filter-popover">
            <legend>Entity types</legend>
            {graphTypes.map((type) => (
              <label key={type}>
                <input
                  type="checkbox"
                  checked={types.includes(type)}
                  onChange={() =>
                    onTypes(types.includes(type) ? types.filter((item) => item !== type) : [...types, type])
                  }
                />
                {type}
              </label>
            ))}
          </fieldset>
        )}
      </div>
      <span className="hop-control">
        <Network aria-hidden="true" />
        <select
          className="toolbar-button hop-select"
          aria-label="Relationship hops"
          value={hops}
          onChange={(event) => onHops(Number(event.target.value))}
        >
          <option value="1">1 hop</option>
          <option value="2">2 hops</option>
          <option value="3">3 hops</option>
        </select>
      </span>
      <button
        className="toolbar-button reset-button"
        onClick={() => {
          onReset();
          setFiltersOpen(false);
        }}
      >
        <RotateCcw size={15} />
        <span>Reset view</span>
      </button>
    </div>
  );
}
