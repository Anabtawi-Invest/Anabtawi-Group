import React from 'react';
import { Text as RNText, TextProps, TextStyle } from 'react-native';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { ColorTokens, TextVariant, typeScale } from '@/theme/tokens';

export type TextColor = 'text' | 'secondary' | 'primary' | 'onPrimary' | 'accent' | 'success' | 'warning' | 'danger' | 'info';

const WEIGHT_SUFFIX = { '400': 'Regular', '500': 'Medium', '600': 'SemiBold', '700': 'Bold' } as const;

export function fontFamily(lang: 'en' | 'ar', weight: keyof typeof WEIGHT_SUFFIX) {
  return `${lang === 'ar' ? 'IBMPlexSansArabic' : 'Inter'}_${weight}${WEIGHT_SUFFIX[weight]}`;
}

function resolveColor(colors: ColorTokens, color: TextColor) {
  switch (color) {
    case 'secondary':
      return colors.textSecondary;
    case 'primary':
      return colors.primary;
    case 'onPrimary':
      return colors.textOnPrimary;
    case 'accent':
      return colors.accentText;
    case 'success':
      return colors.success;
    case 'warning':
      return colors.warning;
    case 'danger':
      return colors.danger;
    case 'info':
      return colors.info;
    default:
      return colors.text;
  }
}

type Props = TextProps & {
  variant?: TextVariant;
  color?: TextColor;
  /** Tabular figures: use for times, money and counters so digits do not jump. */
  tabular?: boolean;
  center?: boolean;
};

export function Text({ variant = 'body', color = 'text', tabular, center, style, ...rest }: Props) {
  const { colors } = useTheme();
  const { lang, align } = useLang();
  const scale = typeScale[variant];
  const base: TextStyle = {
    fontFamily: fontFamily(lang, scale.weight),
    fontSize: scale.size,
    lineHeight: lang === 'ar' ? Math.round(scale.line * 1.1) : scale.line,
    color: resolveColor(colors, color),
    ...align,
    ...(tabular ? { fontVariant: ['tabular-nums'] as TextStyle['fontVariant'] } : null),
    ...(center ? { textAlign: 'center' as const } : null),
  };
  return <RNText allowFontScaling maxFontSizeMultiplier={1.4} {...rest} style={[base, style]} />;
}
