import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Platform } from 'react-native';
import * as Device from 'expo-device';
import { Api } from '@/api/endpoints';
import { onUnauthorized, setAuthToken } from '@/api/client';
import { APP_VERSION } from '@/lib/appInfo';
import { getItem, removeItem, requestPersistentStorage, setItem } from '@/lib/storage';

const TOKEN_KEY = 'anabtawi.token';
const DEVICE_KEY = 'anabtawi.device_uid';

type SessionCtx = {
  token: string | null;
  isLoading: boolean;
  signIn: (login: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  appVersion: string;
};

const Ctx = createContext<SessionCtx | null>(null);

function uuid() {
  const c = (globalThis as any).crypto;
  if (c?.randomUUID) return c.randomUUID() as string;
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    return (ch === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

async function deviceUid() {
  const existing = await getItem(DEVICE_KEY);
  if (existing) return existing;
  const created = uuid();
  await setItem(DEVICE_KEY, created);
  return created;
}

export { APP_VERSION };

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    getItem(TOKEN_KEY).then((stored) => {
      if (!alive) return;
      if (stored) {
        setAuthToken(stored);
        setToken(stored);
      }
      setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, []);

  const clear = useCallback(async () => {
    setAuthToken(null);
    setToken(null);
    await removeItem(TOKEN_KEY);
  }, []);

  useEffect(() => {
    onUnauthorized(() => {
      clear();
    });
    return () => onUnauthorized(null);
  }, [clear]);

  const signIn = useCallback(async (login: string, password: string) => {
    const uid = await deviceUid();
    const result = await Api.login({
      login: login.trim(),
      password,
      device_uid: uid,
      device_name: Device.deviceName ?? Device.modelName ?? (Platform.OS === 'web' ? 'Web app' : 'Phone'),
      platform: Platform.OS,
      manufacturer: Device.manufacturer ?? '',
      model_name: Device.modelName ?? '',
      app_version: APP_VERSION,
    });
    setAuthToken(result.access_token);
    await setItem(TOKEN_KEY, result.access_token);
    requestPersistentStorage();
    setToken(result.access_token);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await Api.logout();
    } catch {
      /* token may already be invalid; still sign out locally */
    }
    await clear();
  }, [clear]);

  const value = useMemo(
    () => ({ token, isLoading, signIn, signOut, appVersion: APP_VERSION }),
    [token, isLoading, signIn, signOut],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession() {
  const value = useContext(Ctx);
  if (!value) throw new Error('useSession must be used inside SessionProvider');
  return value;
}
