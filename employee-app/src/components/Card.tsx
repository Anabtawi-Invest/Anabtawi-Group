import React from 'react';
import { Pressable, StyleSheet, View, ViewProps, ViewStyle } from 'react-native';
import { useTheme } from '@/theme/ThemeProvider';
import { radius, space } from '@/theme/tokens';

type Props = ViewProps & {
  padded?: boolean;
  tone?: 'surface' | 'alt' | 'primary' | 'accent';
  onPress?: () => void;
  accessibilityLabel?: string;
  style?: ViewStyle | ViewStyle[];
};

export function Card({ padded = true, tone = 'surface', onPress, style, children, accessibilityLabel, ...rest }: Props) {
  const { colors, isDark } = useTheme();
  const background = { surface: colors.surface, alt: colors.surfaceAlt, primary: colors.primary, accent: colors.accentSoft }[tone];
  const base: ViewStyle = {
    backgroundColor: background,
    borderRadius: radius.lg,
    padding: padded ? space.lg : 0,
    borderWidth: tone === 'surface' ? StyleSheet.hairlineWidth * 2 : 0,
    borderColor: colors.border,
    shadowColor: colors.shadow,
    shadowOpacity: tone === 'surface' && !isDark ? 0.06 : 0,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 4 },
    elevation: tone === 'surface' && !isDark ? 1 : 0,
  };
  if (onPress) {
    return (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel}
        onPress={onPress}
        style={({ pressed }) => [base, { opacity: pressed ? 0.92 : 1, transform: [{ scale: pressed ? 0.99 : 1 }] }, style as ViewStyle]}
      >
        {children}
      </Pressable>
    );
  }
  return (
    <View {...rest} style={[base, style as ViewStyle]}>
      {children}
    </View>
  );
}
