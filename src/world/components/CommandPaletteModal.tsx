/**
 * Frosted-Glass Command Palette (Cmd/Ctrl+K) — Global Toronto & GTA Address,
 * Overlay, View & Workflow Switcher.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { Compass, Layers, MapPin, Search, Sparkles } from 'lucide-react';
import { worldApi } from '../api';
import type { UnifiedSearchItem } from '../types';

export interface PaletteCommand {
  id: string;
  group: 'Views' | 'Layers' | 'Workflows' | 'GTA Hubs';
  label: string;
  subtitle: string;
  keywords: string;
  run: () => void;
}

interface CommandPaletteModalProps {
  commands: PaletteCommand[];
  onSelectSearchItem: (item: UnifiedSearchItem) => void;
  onClose: () => void;
}

export function CommandPaletteModal({
  commands,
  onSelectSearchItem,
  onClose,
}: CommandPaletteModalProps) {
  const [query, setQuery] = useState('');
  const [searchHits, setSearchHits] = useState<UnifiedSearchItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setSearchHits([]);
      setSearching(false);
      return;
    }
    let cancelled = false;
    setSearching(true);
    const timer = window.setTimeout(() => {
      worldApi
        .search(q, 'public_demo', 8)
        .then((rows) => {
          if (!cancelled) setSearchHits(rows);
        })
        .catch(() => {
          if (!cancelled) setSearchHits([]);
        })
        .finally(() => {
          if (!cancelled) setSearching(false);
        });
    }, 160);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

  const filteredCommands = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter(
      (c) =>
        c.label.toLowerCase().includes(q) ||
        c.subtitle.toLowerCase().includes(q) ||
        c.keywords.toLowerCase().includes(q) ||
        c.group.toLowerCase().includes(q)
    );
  }, [commands, query]);

  const combinedItems = useMemo(() => {
    const items: Array<
      | { type: 'search'; key: string; hit: UnifiedSearchItem }
      | { type: 'cmd'; key: string; cmd: PaletteCommand }
    > = [];
    for (const hit of searchHits) {
      items.push({ type: 'search', key: `search:${hit.kind}:${hit.id}`, hit });
    }
    for (const cmd of filteredCommands) {
      items.push({ type: 'cmd', key: `cmd:${cmd.id}`, cmd });
    }
    return items;
  }, [searchHits, filteredCommands]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query, searchHits.length, filteredCommands.length]);

  function executeItem(entry: (typeof combinedItems)[number] | undefined) {
    if (!entry) return;
    if (entry.type === 'search') {
      onSelectSearchItem(entry.hit);
    } else {
      entry.cmd.run();
    }
    onClose();
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="brief-modal command-palette-modal hud-glass"
        data-testid="command-palette-modal"
        role="dialog"
        aria-label="Quick Command Palette"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="command-palette-input-row">
          <Search size={16} className="search-leading-icon" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            className="command-palette-input"
            placeholder="Jump to Toronto or GTA address, municipality, layer, or action…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault();
                onClose();
              } else if (e.key === 'ArrowDown') {
                e.preventDefault();
                setActiveIndex((i) => Math.min(Math.max(0, combinedItems.length - 1), i + 1));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setActiveIndex((i) => Math.max(0, i - 1));
              } else if (e.key === 'Enter' && combinedItems.length > 0) {
                e.preventDefault();
                executeItem(combinedItems[activeIndex] ?? combinedItems[0]);
              }
            }}
          />
          <kbd className="cmd-kbd">ESC</kbd>
        </div>

        <div className="command-palette-list">
          {searching && <div className="command-palette-empty">Searching 1.36M Toronto &amp; GTA records…</div>}
          {!searching && combinedItems.length === 0 && (
            <div className="command-palette-empty">No matching addresses, applications, or commands.</div>
          )}
          {combinedItems.map((entry, idx) => {
            const active = idx === activeIndex;
            if (entry.type === 'search') {
              const hit = entry.hit;
              return (
                <button
                  key={entry.key}
                  type="button"
                  className={active ? 'command-palette-item is-active' : 'command-palette-item'}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => executeItem(entry)}
                >
                  <MapPin size={14} className="cmd-icon-accent" aria-hidden="true" />
                  <div className="cmd-copy">
                    <strong>{hit.label}</strong>
                    <span>{hit.subtitle}</span>
                  </div>
                  <span className="pill pill-slate">{hit.kind.replace('gta_', 'GTA ')}</span>
                </button>
              );
            }
            const cmd = entry.cmd;
            const Icon =
              cmd.group === 'Layers' ? Layers : cmd.group === 'Workflows' ? Sparkles : Compass;
            return (
              <button
                key={entry.key}
                type="button"
                className={active ? 'command-palette-item is-active' : 'command-palette-item'}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => executeItem(entry)}
              >
                <Icon size={14} className="cmd-icon-muted" aria-hidden="true" />
                <div className="cmd-copy">
                  <strong>{cmd.label}</strong>
                  <span>{cmd.subtitle}</span>
                </div>
                <span className="pill pill-slate">{cmd.group}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}