import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useColorScheme } from 'react-native';
import { getItem, setItem } from '@/lib/storage';
import { ColorTokens, darkColors, lightColors } from './tokens';

export type ThemePreference = 'system' | 'light' | 'dark';

type ThemeCtx = {
  colors: ColorTokens;
  isDark: boolean;
  preference: ThemePreference;
  setPreference: (value: ThemePreference) => void;
};

const Ctx = createContext<ThemeCtx | null>(null);
const KEY = 'anabtawi.theme';

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const system = useColorScheme();
  const [preference, setPref] = useState<ThemePreference>('system');

  useEffect(() => {
    getItem(KEY).then((stored) => {
      if (stored === 'light' || stored === 'dark' || stored === 'system') setPref(stored);
    });
  }, []);

  const setPreference = useCallback((value: ThemePreference) => {
    setPref(value);
    setItem(KEY, value);
  }, []);

  const isDark = preference === 'system' ? system === 'dark' : preference === 'dark';
  const value = useMemo(
    () => ({ colors: isDark ? darkColors : lightColors, isDark, preference, setPreference }),
    [isDark, preference, setPreference],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useTheme() {
  const value = useContext(Ctx);
  if (!value) throw new Error('useTheme must be used inside ThemeProvider');
  return value;
}
