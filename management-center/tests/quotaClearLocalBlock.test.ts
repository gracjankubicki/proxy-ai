import { afterEach, describe, expect, test } from 'bun:test';
import {
  canClearLocalBlock,
  clearLocalBlockAndReadBack,
  resolveLocalBlockAuthIndex,
} from '@/features/quota/clearLocalBlock';
import { apiClient } from '@/services/api/client';
import { quotaApi } from '@/services/api/quota';

const originalPost = apiClient.post;

afterEach(() => {
  apiClient.post = originalPost;
});

describe('quotaApi.clearLocalBlock', () => {
  test('posts only the normalized auth_index to the codex-autoban contract', async () => {
    const calls: Array<{ url: string; data: unknown }> = [];
    apiClient.post = (async (url: string, data?: unknown) => {
      calls.push({ url, data });
      return { status: 'ok', auth_index: 'claude:oauth:1', models: [] };
    }) as typeof apiClient.post;

    await quotaApi.clearLocalBlock('  claude:oauth:1  ');

    expect(calls).toEqual([
      {
        url: '/codex-autoban/clear',
        data: { auth_index: 'claude:oauth:1' },
      },
    ]);
  });

  test('rejects a missing auth_index without sending a request', async () => {
    let called = false;
    apiClient.post = (async () => {
      called = true;
      return undefined;
    }) as typeof apiClient.post;

    expect(quotaApi.clearLocalBlock('   ')).rejects.toThrow('auth_index is required');
    expect(called).toBe(false);
  });
});

describe('clear-local-block eligibility', () => {
  test('requires a concrete auth index and normalizes numeric compatibility values', () => {
    expect(canClearLocalBlock({ name: 'missing.json' })).toBe(false);
    expect(canClearLocalBlock({ name: 'blank.json', authIndex: '  ' })).toBe(false);
    expect(resolveLocalBlockAuthIndex({ name: 'numeric.json', authIndex: 42 })).toBe('42');
    expect(canClearLocalBlock({ name: 'claude.json', authIndex: 'claude:oauth:1' })).toBe(true);
  });
});

describe('clear-local-block translations', () => {
  const locales = ['en', 'zh-CN', 'zh-TW', 'ru'] as const;

  for (const locale of locales) {
    test(`${locale} includes the complete confirmation and notification contract`, async () => {
      const payload = await Bun.file(
        new URL(`../src/i18n/locales/${locale}.json`, import.meta.url)
      ).json();
      const translations = payload.quota_management as Record<string, string>;

      for (const key of [
        'clear_local_block_button',
        'clear_local_block_hint',
        'clear_local_block_confirm_title',
        'clear_local_block_confirm_message',
        'clear_local_block_confirm_button',
        'clear_local_block_success',
        'clear_local_block_failed',
        'clear_local_block_readback_failed',
      ]) {
        expect(translations[key]?.trim().length).toBeGreaterThan(0);
      }

      expect(translations.clear_local_block_confirm_message).toContain('{{name}}');
    });
  }

  test('the English confirmation states the provider-limit boundary', async () => {
    const payload = await Bun.file(
      new URL('../src/i18n/locales/en.json', import.meta.url)
    ).json();
    const message = String(payload.quota_management.clear_local_block_confirm_message);

    expect(message).toContain('does not reset the provider limit');
    expect(message).toContain('Another upstream rejection');
  });
});

describe('clearLocalBlockAndReadBack', () => {
  test('resets first, then refreshes credential status and quota', async () => {
    const calls: string[] = [];

    const result = await clearLocalBlockAndReadBack({
      authIndex: 'codex:oauth:2',
      resetQuota: async (authIndex) => {
        calls.push(`reset:${authIndex}`);
      },
      refreshCredentialStatus: async () => {
        calls.push('status');
      },
      refreshQuota: async () => {
        calls.push('quota');
        return { usedPercent: 12 };
      },
    });

    expect(calls).toEqual(['reset:codex:oauth:2', 'status', 'quota']);
    expect(result.credentialStatus.status).toBe('fulfilled');
    expect(result.quota.status).toBe('fulfilled');
  });

  test('does not run readback when the reset request fails', async () => {
    let statusRefreshes = 0;
    let quotaRefreshes = 0;

    expect(
      clearLocalBlockAndReadBack({
        authIndex: 'codex:oauth:2',
        resetQuota: async () => {
          throw new Error('reset failed');
        },
        refreshCredentialStatus: async () => {
          statusRefreshes += 1;
        },
        refreshQuota: async () => {
          quotaRefreshes += 1;
        },
      })
    ).rejects.toThrow('reset failed');

    expect(statusRefreshes).toBe(0);
    expect(quotaRefreshes).toBe(0);
  });

  test('reports readback failures separately after a successful reset', async () => {
    const result = await clearLocalBlockAndReadBack({
      authIndex: 'kimi:oauth:1',
      resetQuota: async () => undefined,
      refreshCredentialStatus: async () => {
        throw new Error('status failed');
      },
      refreshQuota: async () => {
        throw new Error('quota failed');
      },
    });

    expect(result.credentialStatus.status).toBe('rejected');
    expect(result.quota.status).toBe('rejected');
  });
});
