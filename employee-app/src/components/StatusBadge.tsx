import React from 'react';
import { StyleSheet, View } from 'react-native';
import { CircleCheck, CircleX, Clock, FileClock, Hourglass, LucideIcon } from 'lucide-react-native';
import { useLang } from '@/i18n';
import type { TranslationKey } from '@/i18n/en';
import { useTheme } from '@/theme/ThemeProvider';
import { radius, space } from '@/theme/tokens';
import { Text } from './Text';

type Tone = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

const STATES: Record<string, { tone: Tone; key: TranslationKey; icon: LucideIcon }> = {
  // hr.leave
  draft: { tone: 'neutral', key: 'stateDraft', icon: FileClock },
  confirm: { tone: 'warning', key: 'stateToApprove', icon: Hourglass },
  validate1: { tone: 'info', key: 'stateFirstApproved', icon: Clock },
  validate: { tone: 'success', key: 'stateApproved', icon: CircleCheck },
  refuse: { tone: 'danger', key: 'stateRefused', icon: CircleX },
  cancel: { tone: 'neutral', key: 'stateCancelled', icon: CircleX },
  // approval.request
  new: { tone: 'neutral', key: 'stateDraft', icon: FileClock },
  pending: { tone: 'warning', key: 'statePending', icon: Hourglass },
  approved: { tone: 'success', key: 'stateApproved', icon: CircleCheck },
  refused: { tone: 'danger', key: 'stateRefused', icon: CircleX },
};

export function StatusBadge({ state }: { state: string }) {
  const { colors } = useTheme();
  const { t, row } = useLang();
  const meta = STATES[state] ?? STATES.draft;
  const tones = {
    success: [colors.successSoft, colors.success],
    warning: [colors.warningSoft, colors.warning],
    danger: [colors.dangerSoft, colors.danger],
    info: [colors.infoSoft, colors.info],
    neutral: [colors.surfaceAlt, colors.textSecondary],
  }[meta.tone];
  const Icon = meta.icon;
  // Icon + text, never colour alone.
  return (
    <View style={[row, styles.badge, { backgroundColor: tones[0] }]} accessible accessibilityLabel={t(meta.key)}>
      <Icon size={14} color={tones[1]} strokeWidth={2.2} />
      <Text variant="caption" style={{ color: tones[1] }}>
        {t(meta.key)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 6,
    paddingHorizontal: space.md,
    paddingVertical: 5,
    borderRadius: radius.pill,
  },
});
