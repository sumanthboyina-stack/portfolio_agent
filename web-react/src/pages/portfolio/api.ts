import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import type { components } from '@/api/schema';
import { api } from '@/api/client';
import type { PageOf } from '@/api/usePaged';

type S = components['schemas'];
export type Account = S['AccountOut'];
export type Holding = S['HoldingOut'];
export type HoldingsResponse = S['HoldingsResponse'];
export type Wealth = S['WealthResponse'];
export type WatchItem = S['WatchlistItem'];
export type Health = S['HealthCardResponse'];
export type WealthAccount = S['WealthAccount'];
export type Trend = S['TrendResponse'];
export type Txn = S['TxnOut'];
export type Lot = S['LotOut'];
export type ImportPreview = S['ImportPreview'];
export type ImportCommitted = S['ImportCommitted'];
export type CsvSuggestion = S['CsvSuggestion'];
export type LedgerPreview = S['LedgerPreview'];
export type LedgerImported = S['LedgerImported'];

/** Every portfolio read lives under this key, so one invalidate refreshes the whole page after a write. */
export const PF = ['portfolio'] as const;

export function useWealth() {
  return useQuery({ queryKey: [...PF, 'wealth'], queryFn: () => api.get<Wealth>('/wealth') });
}

/** Accounts including archived ones (the Accounts section lists both; selectors filter on status). */
export function useAccounts() {
  const q = useQuery({
    queryKey: [...PF, 'accounts'],
    queryFn: () => api.get<PageOf<Account>>('/accounts', { query: { include_archived: true, limit: 200 } }),
  });
  return { ...q, accounts: q.data?.items ?? [] };
}

/** The first page carries the summary and allocation; the remaining pages of items are fetched automatically so the table is complete. */
export function useHoldings(scope: string) {
  const q = useInfiniteQuery({
    queryKey: [...PF, 'holdings', scope],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.get<HoldingsResponse>('/holdings', { query: { scope, limit: 200, cursor: pageParam } }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = q;
  useEffect(() => {
    if (hasNextPage && !isFetchingNextPage) void fetchNextPage();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);
  const first = q.data?.pages[0];
  return {
    ...q,
    summary: first?.summary,
    allocation: first?.allocation,
    items: q.data?.pages.flatMap((p) => p.items) ?? [],
  };
}

export function useTrend(scope: string, period: string, securityType: string) {
  return useQuery({
    queryKey: [...PF, 'trend', scope, period, securityType],
    queryFn: () => api.get<Trend>('/portfolio/trend', { query: { scope, period, security_type: securityType } }),
  });
}

export function useWatchlist() {
  return useQuery({
    queryKey: [...PF, 'watchlist'],
    queryFn: () => api.get<PageOf<WatchItem> & { cap: number }>('/watchlist', { query: { limit: 200 } }),
  });
}

export function useHealth() {
  return useQuery({ queryKey: [...PF, 'health'], queryFn: () => api.get<Health>('/health-card') });
}

/**
 * A write. On success OR failure the portfolio queries are refetched: a 412/409 means what is on screen is stale, and the fresh row
 * (with its new version) is what the next attempt needs.
 */
export function usePfMutation<V, R = unknown>(fn: (v: V) => Promise<R>, onDone?: (r: R) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      onDone?.(r);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: PF }),
  });
}
