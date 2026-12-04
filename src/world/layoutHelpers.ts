/**
 * Responsive Map-First Drawer Layout Helpers (pure TypeScript, zero DOM dependency).
 * Keeps >= 70% of laptop viewports (< 1560px) clear for the map by showing one drawer at a time
 * unless the user explicitly enables Dock Both on wide screens.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */

export const COMPACT_VIEWPORT_MAX_PX = 1559;

export interface DrawerLayoutState {
  leftOpen: boolean;
  dossierOpen: boolean;
  dockBoth: boolean;
}

export type DrawerAction =
  | 'open-left'
  | 'close-left'
  | 'open-dossier'
  | 'close-dossier'
  | 'toggle-dock-both'
  | 'viewport-shrink';

export function getInitialDrawerState(isCompact: boolean, hasUrlSite: boolean): DrawerLayoutState {
  if (isCompact) {
    return hasUrlSite
      ? { leftOpen: false, dossierOpen: true, dockBoth: false }
      : { leftOpen: true, dossierOpen: false, dockBoth: false };
  }
  return { leftOpen: true, dossierOpen: true, dockBoth: true };
}

export function resolveDrawerState(
  action: DrawerAction,
  current: DrawerLayoutState,
  isCompact: boolean
): DrawerLayoutState {
  switch (action) {
    case 'open-left':
      if (isCompact && !current.dockBoth) {
        return { ...current, leftOpen: true, dossierOpen: false };
      }
      return { ...current, leftOpen: true };

    case 'close-left':
      return { ...current, leftOpen: false };

    case 'open-dossier':
      if (isCompact && !current.dockBoth) {
        return { ...current, dossierOpen: true, leftOpen: false };
      }
      return { ...current, dossierOpen: true };

    case 'close-dossier':
      return { ...current, dossierOpen: false };

    case 'toggle-dock-both': {
      const nextDock = !current.dockBoth;
      if (nextDock) {
        return { leftOpen: true, dossierOpen: true, dockBoth: true };
      }
      if (isCompact && current.leftOpen && current.dossierOpen) {
        return { leftOpen: false, dossierOpen: true, dockBoth: false };
      }
      return { ...current, dockBoth: false };
    }

    case 'viewport-shrink':
      if (isCompact && !current.dockBoth && current.leftOpen && current.dossierOpen) {
        return { ...current, leftOpen: false, dossierOpen: true };
      }
      return current;
  }
}
