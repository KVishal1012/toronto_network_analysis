/**
 * ASTER Twin — Coming Soon Preview Modal.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect } from 'react';
import { Box, Layers, MapPinned, Sparkles, Sun, X } from 'lucide-react';

interface TwinComingSoonModalProps {
  onClose: () => void;
}

const CAPABILITIES = [
  {
    icon: Box,
    title: 'Citywide 3D Building Massing & Elevation',
    detail: 'Explore over 1 million Toronto footprints with LiDAR terrain elevation and parcel boundaries.',
  },
  {
    icon: Sun,
    title: 'Shadow, Sun & Zoning Envelopes',
    detail: 'Interactive solar-path shadows, zoning height caps, and development feasibility checks.',
  },
  {
    icon: MapPinned,
    title: 'Instant Site Dossiers & Planning Overlays',
    detail: 'Inspect heritage districts, transit station areas, active building permits, and CoA decisions.',
  },
];

export function TwinComingSoonModal({ onClose }: TwinComingSoonModalProps) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="cd-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="twin-coming-soon-title"
      onClick={onClose}
    >
      <div
        className="cd-twin-soon-modal"
        data-testid="twin-coming-soon-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cd-twin-soon-hero">
          <svg
            className="cd-twin-soon-grid-svg"
            viewBox="0 0 640 180"
            aria-hidden="true"
            preserveAspectRatio="xMidYMid slice"
          >
            <defs>
              <pattern id="twin-iso-grid" width="32" height="32" patternUnits="userSpaceOnUse">
                <path
                  d="M 32 0 L 0 0 0 32"
                  fill="none"
                  stroke="rgba(147, 197, 253, 0.35)"
                  strokeWidth="1"
                />
              </pattern>
            </defs>
            <rect width="640" height="180" fill="url(#twin-iso-grid)" />
          </svg>
          <div className="cd-twin-soon-badge">
            <Sparkles size={13} /> Coming Soon
          </div>
          <button
            type="button"
            className="cd-twin-soon-close"
            aria-label="Close ASTER Twin preview"
            onClick={onClose}
          >
            <X size={16} />
          </button>

          <div className="cd-twin-soon-title-wrap">
            <div className="cd-twin-soon-icon">
              <Layers size={24} />
            </div>
            <div>
              <h2 id="twin-coming-soon-title">ASTER Twin · 3D Urban Explorer</h2>
              <p>
                Interactive 3D city model for Toronto — preview currently in development.
              </p>
            </div>
          </div>
        </div>

        <div className="cd-twin-soon-body">
          <div className="cd-twin-soon-grid">
            {CAPABILITIES.map(({ icon: Icon, title, detail }) => (
              <div key={title} className="cd-twin-soon-item">
                <div className="cd-twin-soon-item-icon">
                  <Icon size={16} />
                </div>
                <div>
                  <h3>{title}</h3>
                  <p>{detail}</p>
                </div>
              </div>
            ))}
          </div>

          <div className="cd-twin-soon-footer">
            <span>
              In the meantime, explore verified Toronto &amp; Ontario public datasets across 25 Wards and 158 Neighbourhoods in{' '}
              <strong>ASTER Civic</strong>.
            </span>
            <button type="button" className="cd-twin-soon-cta" onClick={onClose}>
              Continue Exploring ASTER Civic
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
