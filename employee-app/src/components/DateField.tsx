import React, { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react-native';
import { useLang } from '@/i18n';
import { formatDate, parseDate, toIsoDate } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';
import { Sheet } from './Sheet';
import { Text } from './Text';

type Props = {
  label: string;
  /** ISO date (YYYY-MM-DD) */
  value: string | null;
  onChange: (iso: string) => void;
  minDate?: string | null;
  error?: string | null;
};

/** Field that opens a month-grid sheet. Single date selection, locale aware, 48pt day cells. */
export function DateField({ label, value, onChange, minDate, error }: Props) {
  const { colors } = useTheme();
  const { row, locale } = useLang();
  const [open, setOpen] = useState(false);

  return (
    <View style={{ gap: 6, flex: 1 }}>
      <Text variant="label" color="secondary">
        {label}
      </Text>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${value ? formatDate(value, locale) : ''}`}
        onPress={() => setOpen(true)}
        style={[
          row,
          styles.field,
          { backgroundColor: colors.surface, borderColor: error ? colors.danger : colors.border, borderWidth: error ? 2 : 1 },
        ]}
      >
        <CalendarDays size={20} color={colors.textSecondary} />
        <Text style={{ flex: 1 }} color={value ? 'text' : 'secondary'} numberOfLines={1}>
          {value ? formatDate(value, locale) : '—'}
        </Text>
      </Pressable>
      {error ? (
        <Text variant="caption" color="danger" role="alert">
          {error}
        </Text>
      ) : null}
      <Sheet visible={open} onClose={() => setOpen(false)} title={label}>
        <MonthGrid
          value={value}
          minDate={minDate ?? null}
          onPick={(iso) => {
            onChange(iso);
            setOpen(false);
          }}
        />
      </Sheet>
    </View>
  );
}

function MonthGrid({ value, minDate, onPick }: { value: string | null; minDate: string | null; onPick: (iso: string) => void }) {
  const { colors } = useTheme();
  const { row, locale, isRTL, t } = useLang();
  const initial = parseDate(value) ?? new Date();
  const [cursor, setCursor] = useState(new Date(initial.getFullYear(), initial.getMonth(), 1));
  const today = toIsoDate(new Date());
  const min = minDate ?? null;

  const weekdayLabels = useMemo(() => {
    const fmt = new Intl.DateTimeFormat(locale, { weekday: 'narrow' });
    // Week starts on Sunday (Jordan work week). 2023-01-01 is a Sunday.
    return Array.from({ length: 7 }, (_, i) => fmt.format(new Date(2023, 0, 1 + i)));
  }, [locale]);

  const cells = useMemo(() => {
    const first = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
    const offset = first.getDay();
    const days = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 0).getDate();
    const result: (string | null)[] = Array(offset).fill(null);
    for (let d = 1; d <= days; d++) result.push(toIsoDate(new Date(cursor.getFullYear(), cursor.getMonth(), d)));
    while (result.length % 7) result.push(null);
    return result;
  }, [cursor]);

  const title = new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(cursor);
  const Prev = isRTL ? ChevronRight : ChevronLeft;
  const Next = isRTL ? ChevronLeft : ChevronRight;
  const shift = (delta: number) => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + delta, 1));

  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));

  return (
    <View style={{ gap: space.sm }}>
      <View style={[row, { alignItems: 'center', justifyContent: 'space-between' }]}>
        <Pressable accessibilityRole="button" accessibilityLabel={t('back')} onPress={() => shift(-1)} style={styles.nav} hitSlop={6}>
          <Prev size={22} color={colors.text} />
        </Pressable>
        <Text variant="bodyStrong" accessibilityRole="header">
          {title}
        </Text>
        <Pressable accessibilityRole="button" accessibilityLabel={t('done')} onPress={() => shift(1)} style={styles.nav} hitSlop={6}>
          <Next size={22} color={colors.text} />
        </Pressable>
      </View>
      <View style={row}>
        {weekdayLabels.map((label, i) => (
          <View key={i} style={styles.cell}>
            <Text variant="caption" color="secondary">
              {label}
            </Text>
          </View>
        ))}
      </View>
      {weeks.map((week, wi) => (
        <View key={wi} style={row}>
          {week.map((iso, di) => {
            if (!iso) return <View key={di} style={styles.cell} />;
            const disabled = !!min && iso < min;
            const selected = iso === value;
            const isToday = iso === today;
            return (
              <Pressable
                key={di}
                disabled={disabled}
                accessibilityRole="button"
                accessibilityState={{ selected, disabled }}
                accessibilityLabel={formatDate(iso, locale, { weekday: 'long', day: 'numeric', month: 'long' })}
                onPress={() => onPick(iso)}
                style={styles.cell}
              >
                <View
                  style={[
                    styles.day,
                    selected && { backgroundColor: colors.primary },
                    !selected && isToday && { borderColor: colors.accent, borderWidth: 2 },
                  ]}
                >
                  <Text
                    variant="label"
                    tabular
                    style={{ color: selected ? colors.textOnPrimary : disabled ? colors.border : colors.text, textAlign: 'center' }}
                  >
                    {new Intl.NumberFormat(locale, { useGrouping: false }).format(Number(iso.slice(8)))}
                  </Text>
                </View>
              </Pressable>
            );
          })}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  field: {
    minHeight: minTouch + 4,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    alignItems: 'center',
    gap: space.sm,
  },
  nav: { width: minTouch, height: minTouch, alignItems: 'center', justifyContent: 'center' },
  cell: { flex: 1, aspectRatio: 1, maxHeight: 52, alignItems: 'center', justifyContent: 'center' },
  day: { width: 42, height: 42, borderRadius: 21, alignItems: 'center', justifyContent: 'center' },
});
