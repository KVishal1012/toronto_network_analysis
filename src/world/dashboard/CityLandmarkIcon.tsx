/**
 * Handcrafted Geometric Architectural & Civic Landmark Icons for All 18 Canadian Cities.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */

export interface CityLandmarkMeta {
  landmark: string;
  city: string;
}

export const CITY_LANDMARKS: Record<string, CityLandmarkMeta> = {
  'ca-on-toronto': { city: 'Toronto', landmark: 'CN Tower' },
  'ca-on-mississauga': { city: 'Mississauga', landmark: 'Absolute World Towers' },
  'ca-on-brampton': { city: 'Brampton', landmark: 'Flower City Rose' },
  'ca-on-vaughan': { city: 'Vaughan', landmark: 'Civic Clock Tower' },
  'ca-on-markham': { city: 'Markham', landmark: 'Unionville Bandstand' },
  'ca-on-richmond-hill': { city: 'Richmond Hill', landmark: 'David Dunlap Observatory' },
  'ca-on-oakville': { city: 'Oakville', landmark: 'Oakville Harbour Lighthouse' },
  'ca-on-burlington': { city: 'Burlington', landmark: 'Brant Street Pier & Beacon' },
  'ca-on-oshawa': { city: 'Oshawa', landmark: 'Motor City Crest' },
  'ca-on-ottawa': { city: 'Ottawa', landmark: 'Peace Tower (Parliament Hill)' },
  'ca-on-hamilton': { city: 'Hamilton', landmark: 'Escarpment Waterfall' },
  'ca-on-kitchener-waterloo': { city: 'Kitchener-Waterloo', landmark: 'Victoria Park Clock Tower' },
  'ca-on-london': { city: 'London', landmark: 'Middlesex Courthouse Turrets' },
  'ca-bc-vancouver': { city: 'Vancouver', landmark: 'Canada Place Sails' },
  'ca-ab-calgary': { city: 'Calgary', landmark: 'Calgary Tower' },
  'ca-ab-edmonton': { city: 'Edmonton', landmark: 'Muttart Conservatory Pyramids' },
  'ca-qc-montreal': { city: 'Montréal', landmark: 'Olympic Stadium Tower' },
  'ca-ns-halifax': { city: 'Halifax', landmark: 'Halifax Town Clock' },
};

export function getCityLandmarkLabel(jurisdictionId?: string | null): string {
  const key = (jurisdictionId || 'ca-on-toronto').toLowerCase();
  const entry = CITY_LANDMARKS[key];
  return entry ? `${entry.city} · ${entry.landmark}` : 'Canadian Civic Landmark';
}

interface CityLandmarkIconProps {
  jurisdictionId?: string | null;
  size?: number;
}

export function CityLandmarkIcon({ jurisdictionId, size = 22 }: CityLandmarkIconProps) {
  const key = (jurisdictionId || 'ca-on-toronto').toLowerCase();

  const renderPaths = () => {
    switch (key) {
      case 'ca-on-toronto':
        // CN Tower: needle spire, SkyPod, main observation deck, tapered shaft & tripod legs
        return (
          <>
            <line x1="12" y1="2" x2="12" y2="7.2" />
            <circle cx="12" cy="7.4" r="1.15" fill="currentColor" stroke="none" />
            <ellipse cx="12" cy="10.2" rx="3.4" ry="1.35" fill="currentColor" fillOpacity="0.28" />
            <ellipse cx="12" cy="10.2" rx="3.4" ry="1.35" />
            <path d="M10.7 11.5 L9.8 21.5 M13.3 11.5 L14.2 21.5" />
            <line x1="12" y1="11.5" x2="12" y2="21.5" />
            <path d="M7.5 21.5 H16.5" />
          </>
        );

      case 'ca-on-mississauga':
        // Absolute World ("Marilyn Monroe") twisting twin towers
        return (
          <>
            <path d="M5.5 21 C5.2 16 7.8 14 7.5 10 C7.3 7.2 6.2 5.2 7.2 3.5 H10.2 C11.2 5.5 9.8 7.8 10 10.5 C10.3 14.2 8.8 16.5 9.5 21 Z" fill="currentColor" fillOpacity="0.2" />
            <path d="M14.5 21 C14.2 17 16.4 15 16.2 11.5 C16 9 15 7.2 15.8 5.5 H18.5 C19.3 7.5 18.2 9.5 18.3 12 C18.5 15.2 17.3 17.4 17.8 21 Z" fill="currentColor" fillOpacity="0.2" />
            <line x1="4" y1="21" x2="20" y2="21" />
          </>
        );

      case 'ca-on-brampton':
        // Flower City Rose emblem
        return (
          <>
            <path d="M12 13 C8.2 13 6.5 10.2 7.2 6.8 C8.6 7.6 10 7.2 12 4.5 C14 7.2 15.4 7.6 16.8 6.8 C17.5 10.2 15.8 13 12 13 Z" fill="currentColor" fillOpacity="0.25" />
            <path d="M9.8 8.5 C10.8 10 13.2 10 14.2 8.5" />
            <line x1="12" y1="13" x2="12" y2="21.5" />
            <path d="M12 17.5 C9.5 17.5 8 16.2 7.5 14.5 C9.5 14.5 11 15.6 12 17.5 Z" fill="currentColor" fillOpacity="0.22" />
            <path d="M12 18.5 C14.5 18.5 16 17.2 16.5 15.5 C14.5 15.5 13 16.6 12 18.5 Z" fill="currentColor" fillOpacity="0.22" />
          </>
        );

      case 'ca-on-vaughan':
        // Vaughan City Hall Clock Tower & modern angled pavilion
        return (
          <>
            <path d="M9 21 V5.5 L14.5 3 V21" fill="currentColor" fillOpacity="0.2" />
            <circle cx="11.75" cy="8.8" r="1.4" />
            <path d="M4.5 21 V15.5 L9 14 M14.5 15.5 L19.5 16.5 V21" />
            <line x1="3.5" y1="21" x2="20.5" y2="21" />
          </>
        );

      case 'ca-on-markham':
        // Unionville Heritage Bandstand / Gazebo
        return (
          <>
            <line x1="12" y1="2.5" x2="12" y2="4.5" />
            <path d="M4.5 10 L12 4.5 L19.5 10 Z" fill="currentColor" fillOpacity="0.26" />
            <line x1="7" y1="10" x2="7" y2="18.5" />
            <line x1="12" y1="10" x2="12" y2="18.5" />
            <line x1="17" y1="10" x2="17" y2="18.5" />
            <path d="M6.5 15 H17.5 M5 18.5 H19 M4 21 H20" />
          </>
        );

      case 'ca-on-richmond-hill':
        // David Dunlap Observatory dome + telescope aperture
        return (
          <>
            <path d="M5.5 14 A6.5 6.5 0 0 1 18.5 14 Z" fill="currentColor" fillOpacity="0.22" />
            <line x1="13" y1="9" x2="17.5" y2="4.5" />
            <path d="M11.5 14 L13.5 8.5" />
            <rect x="6" y="14" width="12" height="7" rx="1" />
            <line x1="4" y1="21" x2="20" y2="21" />
          </>
        );

      case 'ca-on-oakville':
        // Oakville Harbour Lighthouse + beacon rays
        return (
          <>
            <path d="M9 20 L10 9.5 H14 L15 20 Z" fill="currentColor" fillOpacity="0.2" />
            <path d="M9.5 9.5 H14.5 V6.5 L12 4.5 L9.5 6.5 Z" />
            <line x1="5" y1="6.5" x2="7.5" y2="7.5" />
            <line x1="19" y1="6.5" x2="16.5" y2="7.5" />
            <path d="M4 21 Q8 19.5 12 21 T20 21" />
          </>
        );

      case 'ca-on-burlington':
        // Brant Street Pier & curved waterfront beacon
        return (
          <>
            <line x1="16" y1="4.5" x2="16" y2="15" />
            <circle cx="16" cy="4.2" r="1.2" fill="currentColor" stroke="none" />
            <path d="M3.5 16.5 Q11 12.5 20.5 15.5" />
            <line x1="7" y1="15.2" x2="7" y2="19" />
            <line x1="11.5" y1="14.3" x2="11.5" y2="19" />
            <line x1="16" y1="14.6" x2="16" y2="19" />
            <path d="M3.5 20.5 Q8 19 12.5 20.5 T20.5 20.5" />
          </>
        );

      case 'ca-on-oshawa':
        // Motor City classic winged wheel emblem
        return (
          <>
            <circle cx="12" cy="12" r="4.5" fill="currentColor" fillOpacity="0.22" />
            <circle cx="12" cy="12" r="1.3" fill="currentColor" stroke="none" />
            <path d="M12 7.5 V10.7 M12 13.3 V16.5 M7.5 12 H10.7 M13.3 12 H16.5" />
            <path d="M2.5 9.5 H7.8 M3.8 12 H7.5 M5.2 14.5 H8.2" />
            <path d="M16.2 9.5 H21.5 M16.5 12 H20.2 M15.8 14.5 H18.8" />
          </>
        );

      case 'ca-on-ottawa':
        // Peace Tower & Parliament Hill gables
        return (
          <>
            <line x1="12" y1="2" x2="12" y2="4" />
            <path d="M9.6 9 L12 3.8 L14.4 9 V21 H9.6 Z" fill="currentColor" fillOpacity="0.24" />
            <circle cx="12" cy="11.5" r="1.3" />
            <path d="M12 15.2 V17.5" />
            <path d="M4 21 V15 L7 12.8 L9.6 15 M14.4 15 L17 12.8 L20 15 V21" />
            <line x1="3" y1="21" x2="21" y2="21" />
          </>
        );

      case 'ca-on-hamilton':
        // Escarpment Waterfall ("City of Waterfalls")
        return (
          <>
            <path d="M3.5 7 H9.5 V18.5 M14.5 7 H20.5 M14.5 7 V18.5" />
            <path d="M10.5 7 C10.5 11.5 9.8 14 9.5 18.5" />
            <path d="M12 7 C12 12 12 14.5 12 18.5" />
            <path d="M13.5 7 C13.5 11.5 14.2 14 14.5 18.5" />
            <path d="M5 20.5 Q8.5 19 12 20.5 T19 20.5" />
          </>
        );

      case 'ca-on-kitchener-waterloo':
        // Victoria Park Clock Tower
        return (
          <>
            <line x1="12" y1="2.2" x2="12" y2="4" />
            <path d="M8.5 8 L12 4 L15.5 8 Z" fill="currentColor" fillOpacity="0.26" />
            <rect x="8.8" y="8" width="6.4" height="5.5" />
            <circle cx="12" cy="10.7" r="1.35" />
            <path d="M7.5 13.5 H16.5 L17.2 21 H6.8 Z" fill="currentColor" fillOpacity="0.18" />
            <line x1="5" y1="21" x2="19" y2="21" />
          </>
        );

      case 'ca-on-london':
        // Middlesex Courthouse Turrets & gothic arch
        return (
          <>
            <path d="M6.5 7 V21 M9.5 7 V21" />
            <path d="M6 7 L8 3.8 L10 7 Z" fill="currentColor" fillOpacity="0.28" />
            <path d="M9.5 9 H16.5 V21 H9.5" fill="currentColor" fillOpacity="0.18" />
            <path d="M9.5 9 V7.2 M11.8 9 V7.2 M14.2 9 V7.2 M16.5 9 V7.2" />
            <path d="M11.6 21 V17.2 A1.4 1.4 0 0 1 14.4 17.2 V21" />
            <line x1="4.5" y1="21" x2="19.5" y2="21" />
          </>
        );

      case 'ca-bc-vancouver':
        // Canada Place five angular harbour sails
        return (
          <>
            <path d="M4.5 17 L7.5 6.5 L10 17 Z" fill="currentColor" fillOpacity="0.22" />
            <path d="M9 17 L12 4.5 L15 17 Z" fill="currentColor" fillOpacity="0.28" />
            <path d="M14 17 L16.5 7.5 L19.5 17 Z" fill="currentColor" fillOpacity="0.22" />
            <line x1="3.5" y1="17.2" x2="20.5" y2="17.2" />
            <path d="M4 20.5 Q8 19.2 12 20.5 T20 20.5" />
          </>
        );

      case 'ca-ab-calgary':
        // Calgary Tower: flame spire, saucer deck, slender column
        return (
          <>
            <path d="M12 2.5 C12.9 4 12.9 5.5 12 6.5 C11.1 5.5 11.1 4 12 2.5 Z" fill="currentColor" stroke="none" />
            <path d="M7.5 9.2 H16.5 L14.5 11.5 H9.5 Z" fill="currentColor" fillOpacity="0.28" />
            <path d="M9 9.2 L10.5 7.5 H13.5 L15 9.2" />
            <path d="M10.8 11.5 L10.2 21 M13.2 11.5 L13.8 21" />
            <line x1="7.5" y1="21" x2="16.5" y2="21" />
          </>
        );

      case 'ca-ab-edmonton':
        // Muttart Conservatory glass pyramids
        return (
          <>
            <path d="M7.5 19 L12 5.5 L16.5 19 Z" fill="currentColor" fillOpacity="0.26" />
            <line x1="12" y1="5.5" x2="12" y2="19" />
            <path d="M3 19 L6.2 11 L9.2 19 Z" fill="currentColor" fillOpacity="0.18" />
            <path d="M14.8 19 L17.8 11 L21 19 Z" fill="currentColor" fillOpacity="0.18" />
            <line x1="2.5" y1="19" x2="21.5" y2="19" />
          </>
        );

      case 'ca-qc-montreal':
        // Olympic Stadium iconic leaning tower & bowl
        return (
          <>
            <path d="M14 15.5 C12.8 11 10.5 6.8 6.8 3.5 L9.4 3.2 C13.2 6.6 15.4 10.8 16.5 15.5" fill="currentColor" fillOpacity="0.24" />
            <ellipse cx="12.5" cy="18" rx="7.5" ry="2.6" fill="currentColor" fillOpacity="0.2" />
            <line x1="9" y1="16.5" x2="9" y2="20" />
            <line x1="12.5" y1="16" x2="12.5" y2="20.4" />
            <line x1="16" y1="16.5" x2="16" y2="20" />
          </>
        );

      case 'ca-ns-halifax':
        // Halifax Town Clock (Citadel Hill tiered tower & cupola)
        return (
          <>
            <circle cx="12" cy="4.8" r="1.6" />
            <path d="M9 12.5 V8 H15 V12.5" fill="currentColor" fillOpacity="0.22" />
            <circle cx="12" cy="10.2" r="1.35" />
            <path d="M6.5 21 V14 L12 12.5 L17.5 14 V21 Z" fill="currentColor" fillOpacity="0.18" />
            <line x1="4.5" y1="21" x2="19.5" y2="21" />
          </>
        );

      default:
        // Civic skyline fallback
        return (
          <>
            <rect x="4" y="10" width="5" height="11" rx="0.8" />
            <rect x="9.5" y="4" width="5" height="17" rx="0.8" />
            <rect x="15" y="8" width="5" height="13" rx="0.8" />
          </>
        );
    }
  };

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.65}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {renderPaths()}
    </svg>
  );
}
