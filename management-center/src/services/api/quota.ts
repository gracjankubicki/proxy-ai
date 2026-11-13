import { normalizeRecentRequestAuthIndex } from '@/utils/recentRequests';
import { apiClient } from './client';

export type ClearLocalBlockResponse = {
  status: string;
  auth_index: string;
  cleared_blocks?: number;
  models?: string[];
};

export const quotaApi = {
  clearLocalBlock(authIndex: unknown): Promise<ClearLocalBlockResponse> {
    const normalizedAuthIndex = normalizeRecentRequestAuthIndex(authIndex);
    if (!normalizedAuthIndex) {
      return Promise.reject(new Error('auth_index is required'));
    }

    // Blokada zyje w prywatnej bazie pluginu codex-token-usage, a nie w
    // cooldownie rdzenia. /reset-quota czyscil wylacznie ten drugi, przez co
    // przycisk konczyl sie pozornym sukcesem. Endpoint ponizej zdejmuje wpis w
    // pluginie i przy okazji wykonuje dotychczasowy reset rdzenia.
    return apiClient.post<ClearLocalBlockResponse>('/codex-autoban/clear', {
      auth_index: normalizedAuthIndex,
    });
  },
};
