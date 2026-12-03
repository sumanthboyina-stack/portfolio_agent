import { useInfiniteQuery } from '@tanstack/react-query';
import { api } from './client';

export interface PageOf<T> {
  items: T[];
  next_cursor: string | null;
  total: number;
}

/** Cursor pagination (Page[T]: items / next_cursor / total). `params` is the filter set; changing it starts a new list. */
export function usePaged<T>(
  key: readonly unknown[],
  path: string,
  params: Record<string, string | number | boolean | null | undefined> = {},
  limit = 50,
) {
  const q = useInfiniteQuery({
    queryKey: [...key, params, limit],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => api.get<PageOf<T>>(path, { query: { ...params, limit, cursor: pageParam } }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  return { ...q, items: q.data?.pages.flatMap((p) => p.items) ?? [], total: q.data?.pages[0]?.total ?? 0 };
}
