import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { I18nManager, Platform, TextStyle, ViewStyle } from 'react-native';
import { getLocales } from 'expo-localization';
import { getItem, setItem } from '@/lib/storage';
import { en, TranslationKey } from './en';
import { ar } from './ar';

export type Lang = 'en' | 'ar';

type Params = Record<string, string | number>;

type LangCtx = {
  lang: Lang;
  isRTL: boolean;
  setLang: (lang: Lang) => void;
  t: (key: TranslationKey, params?: Params) => string;
  /** flexDirection that follows the reading direction */
  row: ViewStyle;
  /** textAlign that follows the reading direction */
  align: TextStyle;
  /** Number/date formatting locale */
  locale: string;
};

const Ctx = createContext<LangCtx | null>(null);
const KEY = 'anabtawi.lang';
const dictionaries: Record<Lang, Record<TranslationKey, string>> = { en, ar };

function initialLang(): Lang {
  try {
    return getLocales()[0]?.languageCode === 'ar' ? 'ar' : 'en';
  } catch {
    return 'en';
  }
}

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);

  useEffect(() => {
    getItem(KEY).then((stored) => {
      if (stored === 'en' || stored === 'ar') setLangState(stored);
    });
  }, []);

  // Direction is handled in JS (row-reverse / textAlign) so switching language
  // never needs an app reload. Native layout stays LTR; only the web document
  // direction and lang attribute are synced for accessibility and form controls.
  useEffect(() => {
    I18nManager.allowRTL(false);
    if (Platform.OS === 'web' && typeof document !== 'undefined') {
      document.documentElement.lang = lang;
      document.documentElement.dir = 'ltr';
      document.body?.setAttribute('data-app-language', lang);
    }
  }, [lang]);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    setItem(KEY, next);
  }, []);

  const value = useMemo<LangCtx>(() => {
    const isRTL = lang === 'ar';
    const dict = dictionaries[lang];
    return {
      lang,
      isRTL,
      setLang,
      locale: isRTL ? 'ar-JO-u-nu-latn' : 'en-GB',
      row: { flexDirection: isRTL ? 'row-reverse' : 'row' },
      align: { textAlign: isRTL ? 'right' : 'left', writingDirection: isRTL ? 'rtl' : 'ltr' },
      t: (key, params) => {
        let text: string = dict[key] ?? en[key] ?? key;
        if (params) {
          for (const [name, replacement] of Object.entries(params)) {
            text = text.replace(`{{${name}}}`, String(replacement));
          }
        }
        return text;
      },
    };
  }, [lang, setLang]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLang() {
  const value = useContext(Ctx);
  if (!value) throw new Error('useLang must be used inside LanguageProvider');
  return value;
}
