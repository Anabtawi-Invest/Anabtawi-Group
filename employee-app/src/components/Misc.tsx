import React, { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { Check, ChevronDown } from 'lucide-react-native';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';
import { Text } from './Text';

export function SectionHeader({ title, actionLabel, onAction }: { title: string; actionLabel?: string; onAction?: () => void }) {
  const { row } = useLang();
  const { colors } = useTheme();
  return (
    <View style={[row, styles.section]}>
      <Text variant="heading" accessibilityRole="header" style={{ flex: 1 }}>
        {title}
      </Text>
      {actionLabel && onAction ? (
        <Pressable onPress={onAction} accessibilityRole="button" accessibilityLabel={actionLabel} hitSlop={10} style={{ minHeight: 32, justifyContent: 'center' }}>
          <Text variant="label" style={{ color: colors.primary }}>
            {actionLabel}
          </Text>
        </Pressable>
      ) : null}
    </View>
  );
}

export function Avatar({ name, size = 48 }: { name: string; size?: number }) {
  const { colors } = useTheme();
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase();
  return (
    <View
      accessibilityElementsHidden
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        backgroundColor: colors.accentSoft,
        borderColor: colors.accent,
        borderWidth: 1.5,
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      <Text variant="bodyStrong" color="accent" style={{ fontSize: size * 0.36, lineHeight: size * 0.5 }}>
        {initials || '·'}
      </Text>
    </View>
  );
}

type ChoiceProps<T extends string | number> = {
  options: { value: T; label: string; hint?: string; disabled?: boolean }[];
  value: T | null;
  onChange: (value: T) => void;
};

/** Vertical single-choice list (radio semantics) for types and categories. */
export function ChoiceList<T extends string | number>({ options, value, onChange }: ChoiceProps<T>) {
  const { colors } = useTheme();
  const { row } = useLang();
  return (
    <View style={{ gap: space.sm }} accessibilityRole="radiogroup">
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <Pressable
            key={String(option.value)}
            disabled={option.disabled}
            accessibilityRole="radio"
            accessibilityState={{ selected, disabled: option.disabled }}
            accessibilityLabel={option.hint ? `${option.label}, ${option.hint}` : option.label}
            onPress={() => onChange(option.value)}
            style={[
              row,
              styles.choice,
              {
                backgroundColor: selected ? colors.primarySoft : colors.surface,
                borderColor: selected ? colors.primary : colors.border,
                borderWidth: selected ? 2 : 1,
                opacity: option.disabled ? 0.5 : 1,
              },
            ]}
          >
            <View style={{ flex: 1, gap: 2 }}>
              <Text variant="bodyStrong">{option.label}</Text>
              {option.hint ? (
                <Text variant="caption" color="secondary">
                  {option.hint}
                </Text>
              ) : null}
            </View>
            <View style={[styles.radio, { borderColor: selected ? colors.primary : colors.border, backgroundColor: selected ? colors.primary : 'transparent' }]}>
              {selected ? <Check size={14} color={colors.textOnPrimary} strokeWidth={3} /> : null}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

type SelectProps<T extends string | number> = ChoiceProps<T> & {
  label: string;
  placeholder: string;
  error?: string | null;
};

/** Closed field that opens a dropdown list directly under it. */
export function SelectField<T extends string | number>({ label, placeholder, options, value, onChange, error }: SelectProps<T>) {
  const { colors } = useTheme();
  const { row } = useLang();
  const [open, setOpen] = useState(false);
  const selected = options.find((option) => option.value === value) ?? null;

  return (
    <View style={{ gap: 6 }}>
      <Text variant="label" color="secondary">
        {label}
      </Text>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${label}: ${selected ? selected.label : placeholder}`}
        onPress={() => setOpen((current) => !current)}
        style={[
          row,
          styles.field,
          {
            backgroundColor: colors.surface,
            borderColor: error ? colors.danger : open ? colors.primary : colors.border,
            borderWidth: error || open ? 2 : 1,
          },
        ]}
      >
        <View style={{ flex: 1, gap: 2 }}>
          <Text color={selected ? 'text' : 'secondary'} numberOfLines={1}>
            {selected ? selected.label : placeholder}
          </Text>
          {selected?.hint ? (
            <Text variant="caption" color="secondary" numberOfLines={1}>
              {selected.hint}
            </Text>
          ) : null}
        </View>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}>
          <ChevronDown size={20} color={colors.textSecondary} />
        </View>
      </Pressable>
      {open ? (
        <View
          accessibilityRole="list"
          style={[styles.menu, { backgroundColor: colors.surface, borderColor: colors.border }]}
        >
          {options.map((option, index) => {
            const isSelected = option.value === value;
            return (
              <Pressable
                key={String(option.value)}
                disabled={option.disabled}
                accessibilityRole="button"
                accessibilityState={{ selected: isSelected, disabled: option.disabled }}
                accessibilityLabel={option.hint ? `${option.label}, ${option.hint}` : option.label}
                onPress={() => {
                  onChange(option.value);
                  setOpen(false);
                }}
                style={[
                  row,
                  styles.option,
                  {
                    backgroundColor: isSelected ? colors.primarySoft : colors.surface,
                    borderTopColor: colors.border,
                    borderTopWidth: index === 0 ? 0 : StyleSheet.hairlineWidth,
                    opacity: option.disabled ? 0.5 : 1,
                  },
                ]}
              >
                <View style={{ flex: 1, gap: 2 }}>
                  <Text variant="bodyStrong">{option.label}</Text>
                  {option.hint ? (
                    <Text variant="caption" color="secondary">
                      {option.hint}
                    </Text>
                  ) : null}
                </View>
                {isSelected ? <Check size={18} color={colors.primary} strokeWidth={3} /> : null}
              </Pressable>
            );
          })}
        </View>
      ) : null}
      {error ? (
        <Text variant="caption" color="danger" role="alert">
          {error}
        </Text>
      ) : null}
    </View>
  );
}

export function Row({ children, gap = space.md, style }: { children: React.ReactNode; gap?: number; style?: object }) {
  const { row } = useLang();
  return <View style={[row, { alignItems: 'center', gap }, style]}>{children}</View>;
}

const styles = StyleSheet.create({
  section: { alignItems: 'center', gap: space.md, marginTop: space.sm },
  field: { minHeight: minTouch, borderRadius: radius.md, paddingHorizontal: space.lg, paddingVertical: space.sm, alignItems: 'center', gap: space.md },
  menu: { borderWidth: 1, borderRadius: radius.md, overflow: 'hidden' },
  option: { minHeight: minTouch, paddingHorizontal: space.lg, paddingVertical: space.sm, alignItems: 'center', gap: space.md },
  choice: { minHeight: minTouch + 8, borderRadius: radius.md, padding: space.md, alignItems: 'center', gap: space.md },
  radio: { width: 24, height: 24, borderRadius: 12, borderWidth: 2, alignItems: 'center', justifyContent: 'center' },
});
