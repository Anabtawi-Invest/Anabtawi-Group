import React from 'react';
import { ActivityIndicator, Platform, Pressable, StyleSheet, View, ViewStyle } from 'react-native';
import * as Haptics from 'expo-haptics';
import type { LucideIcon } from 'lucide-react-native';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';
import { Text } from './Text';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'dangerSoft' | 'success';

type Props = {
  label: string;
  onPress: () => void;
  variant?: Variant;
  icon?: LucideIcon;
  loading?: boolean;
  disabled?: boolean;
  full?: boolean;
  size?: 'md' | 'lg';
  accessibilityHint?: string;
  style?: ViewStyle;
};

export function Button({ label, onPress, variant = 'primary', icon: Icon, loading, disabled, full = true, size = 'md', accessibilityHint, style }: Props) {
  const { colors } = useTheme();
  const { row } = useLang();
  const inactive = disabled || loading;

  const palette = {
    primary: { bg: colors.primary, fg: colors.textOnPrimary, border: 'transparent', pressed: colors.primaryPressed },
    secondary: { bg: colors.surface, fg: colors.text, border: colors.border, pressed: colors.surfaceAlt },
    ghost: { bg: 'transparent', fg: colors.primary, border: 'transparent', pressed: colors.primarySoft },
    danger: { bg: colors.danger, fg: '#FFFFFF', border: 'transparent', pressed: colors.danger },
    dangerSoft: { bg: colors.dangerSoft, fg: colors.danger, border: 'transparent', pressed: colors.dangerSoft },
    success: { bg: colors.success, fg: '#FFFFFF', border: 'transparent', pressed: colors.success },
  }[variant];

  const handlePress = () => {
    if (inactive) return;
    if (Platform.OS !== 'web') Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    onPress();
  };

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled: !!inactive, busy: !!loading }}
      onPress={handlePress}
      style={({ pressed }) => [
        styles.base,
        {
          minHeight: size === 'lg' ? 56 : minTouch,
          backgroundColor: pressed && !inactive ? palette.pressed : palette.bg,
          borderColor: palette.border,
          borderWidth: variant === 'secondary' ? 1 : 0,
          opacity: disabled ? 0.45 : 1,
          alignSelf: full ? 'stretch' : 'flex-start',
          transform: [{ scale: pressed && !inactive ? 0.985 : 1 }],
        },
        style,
      ]}
    >
      <View style={[row, styles.content]}>
        {loading ? <ActivityIndicator size="small" color={palette.fg} /> : Icon ? <Icon size={20} color={palette.fg} strokeWidth={2} /> : null}
        <Text variant="bodyStrong" style={{ color: palette.fg }} numberOfLines={1}>
          {label}
        </Text>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: {
    borderRadius: radius.md,
    paddingHorizontal: space.xl,
    alignItems: 'center',
    justifyContent: 'center',
  },
  content: { alignItems: 'center', justifyContent: 'center', gap: space.sm },
});
