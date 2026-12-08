import React from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius } from '@/theme/tokens';
import { Text } from './Text';

type Option<T extends string> = { value: T; label: string; badge?: number };

type Props<T extends string> = {
  options: Option<T>[];
  value: T;
  onChange: (value: T) => void;
};

export function Segmented<T extends string>({ options, value, onChange }: Props<T>) {
  const { colors } = useTheme();
  const { row } = useLang();
  return (
    <View style={[row, styles.track, { backgroundColor: colors.surfaceAlt }]} accessibilityRole="tablist">
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            accessibilityLabel={option.label}
            onPress={() => onChange(option.value)}
            style={[
              styles.item,
              row,
              selected && { backgroundColor: colors.surface, shadowColor: colors.shadow, shadowOpacity: 0.1, shadowRadius: 4, shadowOffset: { width: 0, height: 1 }, elevation: 1 },
            ]}
          >
            <Text variant="label" color={selected ? 'text' : 'secondary'}>
              {option.label}
            </Text>
            {option.badge ? (
              <View style={[styles.badge, { backgroundColor: colors.primary }]}>
                <Text variant="caption" color="onPrimary" tabular>
                  {option.badge}
                </Text>
              </View>
            ) : null}
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  track: { padding: 4, borderRadius: radius.md, gap: 4 },
  item: {
    flex: 1,
    minHeight: minTouch - 4,
    borderRadius: radius.md - 4,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  badge: { minWidth: 20, height: 20, borderRadius: 10, paddingHorizontal: 6, alignItems: 'center', justifyContent: 'center' },
});
