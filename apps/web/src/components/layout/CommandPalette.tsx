import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, CornerDownLeft, Search } from 'lucide-react';
import { cn } from '@/lib/utils';

export interface Command {
  id: string;
  label: string;
  group: string;
  to: string;
  icon?: React.ComponentType<{ className?: string }>;
  keywords?: string;
}

/** Cmd/Ctrl+K launcher: fuzzy-ish filter over pages and quick actions, fully keyboard driven. */
export function CommandPalette({ open, onClose, commands }: { open: boolean; onClose: () => void; commands: Command[] }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands;
    const terms = q.split(/\s+/);
    return commands.filter((c) => {
      const hay = `${c.label} ${c.group} ${c.keywords ?? ''}`.toLowerCase();
      return terms.every((t) => hay.includes(t));
    });
  }, [commands, query]);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActive(0);
    const id = window.setTimeout(() => input.current?.focus(), 0);
    return () => window.clearTimeout(id);
  }, [open]);

  useEffect(() => setActive(0), [query]);

  useEffect(() => {
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  if (!open) return null;

  const run = (c: Command | undefined) => {
    if (!c) return;
    onClose();
    navigate(c.to);
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(results.length - 1, i + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      run(results[active]);
    } else if (e.key === 'Escape') {
      onClose();
    }
  };

  let index = -1;
  const groups = [...new Set(results.map((r) => r.group))];

  return (
    <div className="animate-fade fixed inset-0 z-[55] flex items-start justify-center bg-black/70 px-4 pt-[14vh] backdrop-blur-[2px]" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command menu"
        className="animate-dialog w-full max-w-lg overflow-hidden rounded-xl border border-line bg-panel shadow-pop"
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={onKey}
      >
        <div className="flex items-center gap-2.5 border-b border-line px-4">
          <Search className="h-4 w-4 shrink-0 text-subtle" />
          <input
            ref={input}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search pages and actions…"
            className="h-12 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-subtle"
            aria-label="Search commands"
          />
          <span className="kbd">esc</span>
        </div>
        <div ref={list} className="max-h-[50vh] overflow-y-auto p-1.5">
          {results.length === 0 ? (
            <p className="px-3 py-8 text-center text-sm text-muted">No results for “{query}”.</p>
          ) : (
            groups.map((g) => (
              <div key={g} className="pb-1">
                <p className="eyebrow px-2.5 pb-1 pt-2">{g}</p>
                {results
                  .filter((r) => r.group === g)
                  .map((c) => {
                    index += 1;
                    const i = index;
                    const Icon = c.icon ?? ArrowRight;
                    return (
                      <button
                        key={c.id}
                        data-index={i}
                        onMouseMove={() => setActive(i)}
                        onClick={() => run(c)}
                        className={cn(
                          'flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left text-sm transition-colors duration-fast',
                          i === active ? 'bg-card-hover text-fg' : 'text-muted',
                        )}
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        <span className="flex-1 truncate">{c.label}</span>
                        {i === active && <CornerDownLeft className="h-3.5 w-3.5 text-subtle" />}
                      </button>
                    );
                  })}
              </div>
            ))
          )}
        </div>
        <div className="flex items-center gap-4 border-t border-line bg-bg/40 px-4 py-2 text-2xs text-subtle">
          <span className="flex items-center gap-1.5"><span className="kbd">↑</span><span className="kbd">↓</span> navigate</span>
          <span className="flex items-center gap-1.5"><span className="kbd">↵</span> open</span>
        </div>
      </div>
    </div>
  );
}
