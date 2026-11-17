import { apiClient } from './client';

export interface AccountModel {
  id: string;
  display_name: string;
  hidden?: boolean;
  excluded?: boolean;
  parameters: {
    context_window?: number;
    max_context_window?: number;
    max_output_tokens?: number;
    reasoning_levels?: string[];
    default_reasoning?: string;
  };
  verification: { status: string; checked_at?: string; scope?: string; error?: string };
  pending_verification?: { status: string; error?: string };
}

export interface AccountModelsStatus {
  enabled: boolean;
  running: boolean;
  started_at?: string;
  finished_at?: string;
  accounts: Array<{
    auth_index: string;
    provider: string;
    source: string;
    fetched_at: string;
    error?: string;
    models: AccountModel[];
  }>;
}

export const accountModelsApi = {
  status: () => apiClient.get<AccountModelsStatus>('/models/accounts'),
  refresh: () => apiClient.post<AccountModelsStatus>('/models/accounts/refresh'),
};
