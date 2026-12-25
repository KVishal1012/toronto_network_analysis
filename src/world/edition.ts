/**
 * Commercial Edition Flag:
 *   - 'planning' (default): Real Estate, Urban Planning & Land Brokerage build (100% real municipal datasets).
 *   - 'enterprise': Includes the synthetic Yonge-Eglinton subsurface utility/cascade/BYON demo showcase.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
export type AppEdition = 'planning' | 'enterprise';

export const APP_EDITION: AppEdition =
  import.meta.env?.VITE_EDITION === 'enterprise' ? 'enterprise' : 'planning';

export const IS_ENTERPRISE_UTILITY = APP_EDITION === 'enterprise';

export const ENABLE_LIVE_TWIN =
  import.meta.env?.VITE_ENABLE_LIVE_TWIN === 'true';

export const SHOW_TWIN_SWITCH =
  import.meta.env?.VITE_SHOW_TWIN_SWITCH !== 'false';

export const TWIN_COMING_SOON =
  import.meta.env?.VITE_TWIN_COMING_SOON === 'false' ? false : !ENABLE_LIVE_TWIN;
