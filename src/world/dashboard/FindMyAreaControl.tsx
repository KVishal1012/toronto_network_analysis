/**
 * Address / Postal Code / Intersection Lookup ("Find My Ward & Neighbourhood").
 * Resolves via /v1/dashboard/locate and jumps straight to the matched Toronto geography.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { Loader2, LocateFixed } from 'lucide-react';
import { useState } from 'react';
import { dashboardApi } from './dashboardApi';

interface FindMyAreaControlProps {
  onSelectWard: (ward: number | null) => void;
  onSelectNeighbourhood: (name: string | null) => void;
  onResolvedMessage?: (msg: string) => void;
}

export function FindMyAreaControl({
  onSelectWard,
  onSelectNeighbourhood,
  onResolvedMessage,
}: FindMyAreaControlProps) {
  const [text, setText] = useState('');
  const [loading, setLoading] = useState(false);

  const runLookup = async () => {
    const q = text.trim();
    if (!q || loading) return;
    setLoading(true);
    try {
      const res = await dashboardApi.locateArea(q);
      if (res.matched) {
        if (res.neighbourhood_name) {
          onSelectNeighbourhood(res.neighbourhood_name);
        } else if (res.ward_number != null) {
          onSelectWard(res.ward_number);
        }
        onResolvedMessage?.(res.message);
        setText('');
      } else {
        onResolvedMessage?.(res.message);
      }
    } catch (err) {
      const e = err as { message?: string };
      onResolvedMessage?.(e?.message || 'Unable to locate address right now.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <form
      className="cd-locate-form"
      onSubmit={(e) => {
        e.preventDefault();
        runLookup();
      }}
    >
      <input
        type="text"
        className="cd-locate-input"
        data-testid="find-my-area-input"
        aria-label="Find my ward or neighbourhood by address or postal code"
        placeholder="Address, postal (M5V) or area…"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="submit"
        className="cd-btn cd-locate-btn"
        data-testid="find-my-area-btn"
        disabled={loading || !text.trim()}
        title="Find which Toronto Ward and Neighbourhood contains this address or postal code"
      >
        {loading ? <Loader2 size={13} className="cd-spin-icon" /> : <LocateFixed size={13} />}
        Locate
      </button>
    </form>
  );
}
