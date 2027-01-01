/**
 * Address / Postal Code / Intersection Lookup ("Find My Ward & Neighbourhood").
 * Resolves via /v1/dashboard/locate and jumps straight to the matched Toronto geography.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { Loader2, LocateFixed } from 'lucide-react';
import { useRef, useState } from 'react';
import { dashboardApi } from './dashboardApi';
import type { LocateAreaResponse } from './dashboardTypes';

interface FindMyAreaControlProps {
  jurisdiction?: string;
  cityName?: string;
  onSelectWard: (ward: number | null) => void;
  onSelectNeighbourhood: (name: string | null) => void;
  onResolvedMessage?: (msg: string) => void;
  onLocatedQuery?: (query: string) => void;
  onLocatedResult?: (res: LocateAreaResponse, query: string) => void;
}

export function FindMyAreaControl({
  jurisdiction = 'ca-on-toronto',
  cityName = 'Toronto',
  onSelectWard,
  onSelectNeighbourhood,
  onResolvedMessage,
  onLocatedQuery,
  onLocatedResult,
}: FindMyAreaControlProps) {
  const [text, setText] = useState('');
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const applyLocateResponse = (res: LocateAreaResponse, rawQuery: string) => {
    if (res.matched) {
      if (res.neighbourhood_name) {
        onSelectNeighbourhood(res.neighbourhood_name);
      } else if (res.ward_number != null) {
        onSelectWard(res.ward_number);
      }
      onLocatedQuery?.(rawQuery);
      onLocatedResult?.(res, rawQuery);
      onResolvedMessage?.(res.message);
      setText('');
    } else {
      onResolvedMessage?.(res.message);
      inputRef.current?.focus();
    }
  };

  const runBrowserGeolocation = () => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      onResolvedMessage?.(
        'Browser location is unavailable here. Type a Toronto address, postal code (e.g. M5V 2T6), or neighbourhood name.'
      );
      inputRef.current?.focus();
      return;
    }
    setLoading(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const { longitude, latitude } = pos.coords;
          const res = await dashboardApi.locateCoords(longitude, latitude, undefined, jurisdiction);
          applyLocateResponse(res, res.resolved_label || `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`);
        } catch (err) {
          const e = err as { message?: string };
          onResolvedMessage?.(e?.message || 'Unable to locate coordinates right now.');
        } finally {
          setLoading(false);
        }
      },
      () => {
        setLoading(false);
        onResolvedMessage?.(
          'Location permission was declined or unavailable. Type a Toronto address, postal code (e.g. M5V 2T6), or neighbourhood name.'
        );
        inputRef.current?.focus();
      },
      { enableHighAccuracy: false, timeout: 7000, maximumAge: 60000 }
    );
  };

  const runLookup = async () => {
    if (loading) return;
    const q = text.trim();
    if (!q) {
      runBrowserGeolocation();
      return;
    }
    setLoading(true);
    try {
      const res = await dashboardApi.locateArea(q, undefined, jurisdiction);
      applyLocateResponse(res, q);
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
        ref={inputRef}
        type="text"
        className="cd-locate-input"
        data-testid="find-my-area-input"
        aria-label="Find my ward or neighbourhood by address or postal code"
        placeholder={jurisdiction === 'ca-on-toronto' ? 'Address, postal (M5V) or area…' : `Ward, address or postal (${cityName})…`}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="submit"
        className="cd-btn cd-locate-btn"
        data-testid="find-my-area-btn"
        disabled={loading}
        title={
          text.trim()
            ? `Find which ${cityName} Ward contains this address, ward, or postal code`
            : 'Use current browser location, or type an address / ward / postal code'
        }
      >
        {loading ? <Loader2 size={13} className="cd-spin-icon" /> : <LocateFixed size={13} />}
        Locate
      </button>
    </form>
  );
}
