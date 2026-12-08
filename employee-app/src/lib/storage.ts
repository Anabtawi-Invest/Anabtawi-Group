import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

// SecureStore on native, localStorage on web. Every call is guarded: storage can
// be unavailable (private windows, blocked site data).
export async function getItem(key: string): Promise<string | null> {
  try {
    if (Platform.OS === 'web') return globalThis.localStorage?.getItem(key) ?? null;
    return await SecureStore.getItemAsync(key);
  } catch {
    return null;
  }
}

export async function setItem(key: string, value: string): Promise<void> {
  try {
    if (Platform.OS === 'web') globalThis.localStorage?.setItem(key, value);
    else await SecureStore.setItemAsync(key, value);
  } catch {
    /* storage unavailable: the app still works for this session */
  }
}

export async function removeItem(key: string): Promise<void> {
  try {
    if (Platform.OS === 'web') globalThis.localStorage?.removeItem(key);
    else await SecureStore.deleteItemAsync(key);
  } catch {
    /* ignore */
  }
}

/** Web only: ask the browser not to evict our storage, so the sign-in survives long idle periods. */
export async function requestPersistentStorage(): Promise<void> {
  try {
    if (Platform.OS === 'web') await globalThis.navigator?.storage?.persist?.();
  } catch {
    /* not supported: the sign-in still works, it just may be cleared by the browser */
  }
}
