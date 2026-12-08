import { Platform } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { API_BASE } from '@/api/client';
import { Api } from '@/api/endpoints';
import { compareVersions } from '@/lib/version';
import { APP_VERSION } from '@/session/SessionProvider';

export type UpdateState = 'none' | 'optional' | 'required';

/**
 * Android APK only (and demo mode, so the screens can be previewed). The iPhone and web apps update
 * themselves, so they never show an update prompt.
 * A failed check (offline, old server) never blocks the app.
 */
export function useUpdateCheck() {
  const enabled = Platform.OS === 'android' || process.env.EXPO_PUBLIC_MOCK === '1';
  const query = useQuery({
    queryKey: ['app', 'update'],
    queryFn: Api.checkUpdate,
    enabled,
    staleTime: 10 * 60_000,
    retry: false,
  });

  const info = query.data;
  let state: UpdateState = 'none';
  if (enabled && info?.latest_version) {
    const behind = compareVersions(APP_VERSION, info.latest_version) < 0;
    const belowMinimum = !!info.min_version && compareVersions(APP_VERSION, info.min_version) < 0;
    if (belowMinimum || (behind && info.force_update)) state = 'required';
    else if (behind) state = 'optional';
  }

  const url = info?.download_url ?? '';
  const downloadUrl = url.startsWith('/') ? `${API_BASE}${url}` : url;
  return { state, info, downloadUrl };
}
