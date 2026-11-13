/**
 * 单卡额度操作：刷新 + Codex 重置积分。
 * 流程 1:1 移植旧 QuotaSection（confirm modal、resetting 再入守卫、
 * generation-guarded commit、成功/失败通知），仅把 config 换成 adapter。
 */

import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  captureQuotaCacheGeneration,
  commitIfQuotaCacheCurrent,
  useNotificationStore,
} from '@/stores';
import { quotaApi } from '@/services/api';
import type { AuthFileItem } from '@/types';
import { getStatusFromError } from '@/utils/quota';
import {
  clearLocalBlockAndReadBack,
  resolveLocalBlockAuthIndex,
} from '../clearLocalBlock';
import { getQuotaMap, getQuotaSetter, type QuotaAdapter, type QuotaCardState } from '../providers';

const getQuotaState = (adapter: QuotaAdapter, name: string): QuotaCardState | undefined =>
  getQuotaMap(adapter)[name];

const errorMessage = (error: unknown, fallback: string): string =>
  error instanceof Error ? error.message : fallback;

export function useQuotaActions(
  disableControls: boolean,
  refreshCredentialStatus: () => Promise<void>
) {
  const { t } = useTranslation();
  const showNotification = useNotificationStore((state) => state.showNotification);
  const showConfirmation = useNotificationStore((state) => state.showConfirmation);
  const [resettingQuotaName, setResettingQuotaName] = useState<string | null>(null);
  const [clearingLocalBlockName, setClearingLocalBlockName] = useState<string | null>(null);

  const refreshQuota = useCallback(
    async (file: AuthFileItem, adapter: QuotaAdapter) => {
      if (disableControls || file.disabled) return;
      if (resettingQuotaName === file.name) return;
      if (clearingLocalBlockName === file.name) return;
      if (getQuotaState(adapter, file.name)?.status === 'loading') return;
      const cacheGeneration = captureQuotaCacheGeneration();
      const setQuota = getQuotaSetter(adapter);

      setQuota((prev) => ({
        ...prev,
        [file.name]: adapter.buildLoadingState(),
      }));

      try {
        const data = await adapter.fetchQuota(file, t);
        commitIfQuotaCacheCurrent(cacheGeneration, () => {
          setQuota((prev) => ({
            ...prev,
            [file.name]: adapter.buildSuccessState(data),
          }));
          showNotification(t('auth_files.quota_refresh_success', { name: file.name }), 'success');
        });
      } catch (err: unknown) {
        const message = errorMessage(err, t('common.unknown_error'));
        const status = getStatusFromError(err);
        commitIfQuotaCacheCurrent(cacheGeneration, () => {
          setQuota((prev) => ({
            ...prev,
            [file.name]: adapter.buildErrorState(message, status),
          }));
          showNotification(
            t('auth_files.quota_refresh_failed', { name: file.name, message }),
            'error'
          );
        });
      }
    },
    [clearingLocalBlockName, disableControls, resettingQuotaName, showNotification, t]
  );

  const resetQuota = useCallback(
    (file: AuthFileItem, adapter: QuotaAdapter) => {
      const resetQuotaFn = adapter.resetQuota;
      if (!resetQuotaFn) return;
      if (disableControls || file.disabled) return;
      if (getQuotaState(adapter, file.name)?.status === 'loading') return;
      if (resettingQuotaName === file.name) return;
      if (clearingLocalBlockName === file.name) return;

      showConfirmation({
        title: t('codex_quota.reset_confirm_title'),
        message: t('codex_quota.reset_confirm_message', { name: file.name }),
        confirmText: t('codex_quota.reset_confirm_button'),
        variant: 'primary',
        onConfirm: async () => {
          const cacheGeneration = captureQuotaCacheGeneration();
          const setQuota = getQuotaSetter(adapter);
          setResettingQuotaName(file.name);
          try {
            const data = await resetQuotaFn(file, t);
            commitIfQuotaCacheCurrent(cacheGeneration, () => {
              setQuota((prev) => ({
                ...prev,
                [file.name]: adapter.buildSuccessState(data),
              }));
              showNotification(t('codex_quota.reset_success', { name: file.name }), 'success');
            });
          } catch (err: unknown) {
            const message = errorMessage(err, t('common.unknown_error'));
            commitIfQuotaCacheCurrent(cacheGeneration, () => {
              showNotification(
                t('codex_quota.reset_failed', { name: file.name, message }),
                'error'
              );
            });
          } finally {
            setResettingQuotaName((current) => (current === file.name ? null : current));
          }
        },
      });
    },
    [
      clearingLocalBlockName,
      disableControls,
      resettingQuotaName,
      showConfirmation,
      showNotification,
      t,
    ]
  );

  const clearLocalBlock = useCallback(
    (file: AuthFileItem, adapter: QuotaAdapter) => {
      const authIndex = resolveLocalBlockAuthIndex(file);
      if (!authIndex) return;
      if (disableControls || file.disabled) return;
      if (getQuotaState(adapter, file.name)?.status === 'loading') return;
      if (resettingQuotaName === file.name || clearingLocalBlockName !== null) return;

      showConfirmation({
        title: t('quota_management.clear_local_block_confirm_title'),
        message: t('quota_management.clear_local_block_confirm_message', { name: file.name }),
        confirmText: t('quota_management.clear_local_block_confirm_button'),
        variant: 'secondary',
        onConfirm: async () => {
          const cacheGeneration = captureQuotaCacheGeneration();
          const setQuota = getQuotaSetter(adapter);
          setClearingLocalBlockName(file.name);

          try {
            const readback = await clearLocalBlockAndReadBack({
              authIndex,
              resetQuota: quotaApi.clearLocalBlock,
              refreshCredentialStatus,
              refreshQuota: async () => {
                setQuota((prev) => ({
                  ...prev,
                  [file.name]: adapter.buildLoadingState(),
                }));
                return adapter.fetchQuota(file, t);
              },
            });

            const readbackErrors: string[] = [];
            if (readback.credentialStatus.status === 'rejected') {
              readbackErrors.push(
                errorMessage(readback.credentialStatus.reason, t('common.unknown_error'))
              );
            }
            const quotaReadback = readback.quota;

            commitIfQuotaCacheCurrent(cacheGeneration, () => {
              if (quotaReadback.status === 'fulfilled') {
                setQuota((prev) => ({
                  ...prev,
                  [file.name]: adapter.buildSuccessState(quotaReadback.value),
                }));
              } else {
                const message = errorMessage(quotaReadback.reason, t('common.unknown_error'));
                readbackErrors.push(message);
                setQuota((prev) => ({
                  ...prev,
                  [file.name]: adapter.buildErrorState(
                    message,
                    getStatusFromError(quotaReadback.reason)
                  ),
                }));
              }

              if (readbackErrors.length === 0) {
                showNotification(
                  t('quota_management.clear_local_block_success', { name: file.name }),
                  'success'
                );
              } else {
                showNotification(
                  t('quota_management.clear_local_block_readback_failed', {
                    name: file.name,
                    message: readbackErrors.join('; '),
                  }),
                  'warning'
                );
              }
            });
          } catch (err: unknown) {
            const message = errorMessage(err, t('common.unknown_error'));
            showNotification(
              t('quota_management.clear_local_block_failed', { name: file.name, message }),
              'error'
            );
          } finally {
            setClearingLocalBlockName((current) => (current === file.name ? null : current));
          }
        },
      });
    },
    [
      clearingLocalBlockName,
      disableControls,
      refreshCredentialStatus,
      resettingQuotaName,
      showConfirmation,
      showNotification,
      t,
    ]
  );

  return {
    resettingQuotaName,
    clearingLocalBlockName,
    refreshQuota,
    resetQuota,
    clearLocalBlock,
  };
}
