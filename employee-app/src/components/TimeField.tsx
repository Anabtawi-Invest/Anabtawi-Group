import React from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { Minus, Plus } from 'lucide-react-native';
import { useLang } from '@/i18n';
import { hoursToClock } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';
import { Text } from './Text';

type Props = {
  label: string;
  /** Hours as float, e.g. 13.5 = 13:30 */
  value: number;
  onChange: (hours: number) => void;
  min?: number;
  max?: number;
  step?: number;
};

/** Stepper: big +/- targets, 15-minute steps. Faster and more reliable than a typed time on a phone. */
export function TimeField({ label, value, onChange, min = 0, max = 24, step = 0.25 }: Props) {
  const { colors } = useTheme();
  const { row } = useLang();
  const clamp = (v: number) => Math.min(max, Math.max(min, Math.round(v * 4) / 4));
  return (
    <View style={{ flex: 1, gap: 6 }}>
      <Text variant="label" color="secondary">
        {label}
      </Text>
      <View style={[row, styles.box, { backgroundColor: colors.surface, borderColor: colors.border }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${label} −`}
          onPress={() => onChange(clamp(value - step))}
          style={[styles.btn, { backgroundColor: colors.surfaceAlt }]}
        >
          <Minus size={18} color={colors.text} />
        </Pressable>
        <Text variant="heading" tabular accessibilityLiveRegion="polite" style={{ flex: 1, textAlign: 'center' }}>
          {hoursToClock(value)}
        </Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${label} +`}
          onPress={() => onChange(clamp(value + step))}
          style={[styles.btn, { backgroundColor: colors.surfaceAlt }]}
        >
          <Plus size={18} color={colors.text} />
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { alignItems: 'center', borderWidth: 1, borderRadius: radius.md, padding: 4, gap: space.xs },
  btn: { width: minTouch, height: minTouch - 4, borderRadius: radius.md - 4, alignItems: 'center', justifyContent: 'center' },
});
