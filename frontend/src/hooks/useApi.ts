import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '@/lib/api';
import { useSession } from '@/lib/store';

/**
 * Fetch data from the API and refetch silently whenever the backend reports a
 * change (live WebSocket event or periodic poll). `loading` is only true for the
 * first load, so live refreshes never flash spinners.
 */
export function useApi<T>(fetcher: () => Promise<T>, deps: unknown[] = []) {
  const version = useSession((s) => s.version);
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const load = useCallback(async () => {
    try {
      const result = await fetcherRef.current();
      setData(result);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  // Reset when the identity of the request changes.
  useEffect(() => {
    setLoading(true);
    setData(null);
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  // Silent refresh on live updates.
  useEffect(() => {
    if (version > 0) void load();
  }, [version, load]);

  return { data, error, loading, reload: load, setData };
}
