import type { AuthFileItem } from '@/types';
import { normalizeRecentRequestAuthIndex } from '@/utils/recentRequests';

export type ClearLocalBlockReadback = {
  credentialStatus: PromiseSettledResult<void>;
  quota: PromiseSettledResult<unknown>;
};

export type ClearLocalBlockDependencies = {
  authIndex: unknown;
  resetQuota: (authIndex: string) => Promise<unknown>;
  refreshCredentialStatus: () => Promise<void>;
  refreshQuota: () => Promise<unknown>;
};

export const resolveLocalBlockAuthIndex = (file: AuthFileItem): string | null =>
  normalizeRecentRequestAuthIndex(file.authIndex);

export const canClearLocalBlock = (file: AuthFileItem): boolean =>
  resolveLocalBlockAuthIndex(file) !== null;

export async function clearLocalBlockAndReadBack(
  dependencies: ClearLocalBlockDependencies
): Promise<ClearLocalBlockReadback> {
  const authIndex = normalizeRecentRequestAuthIndex(dependencies.authIndex);
  if (!authIndex) {
    throw new Error('auth_index is required');
  }

  await dependencies.resetQuota(authIndex);

  const [credentialStatus, quota] = await Promise.allSettled([
    dependencies.refreshCredentialStatus(),
    dependencies.refreshQuota(),
  ]);

  return { credentialStatus, quota };
}
