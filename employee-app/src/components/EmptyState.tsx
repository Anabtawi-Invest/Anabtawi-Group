import React from 'react';
import { StyleSheet, View } from 'react-native';
import { LucideIcon, TriangleAlert, WifiOff } from 'lucide-react-native';
import { ApiError } from '@/api/client';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { useTheme } from '@/theme/ThemeProvider';
import { radius, space } from '@/theme/tokens';
import { Button } from './Button';
import { Text } from './Text';

type Props = {
  icon: LucideIcon;
  title: string;
  hint?: string;
  actionLabel?: string;
  onAction?: () => void;
  tone?: 'neutral' | 'danger';
};

export function EmptyState({ icon: Icon, title, hint, actionLabel, onAction, tone = 'neutral' }: Props) {
  const { colors } = useTheme();
  const bg = tone === 'danger' ? colors.dangerSoft : colors.primarySoft;
  const fg = tone === 'danger' ? colors.danger : colors.primary;
  return (
    <View style={styles.wrap} accessibilityRole="summary">
      <View style={[styles.badge, { backgroundColor: bg }]}>
        <Icon size={28} color={fg} strokeWidth={1.8} />
      </View>
      <Text variant="heading" center>
        {title}
      </Text>
      {hint ? (
        <Text color="secondary" center style={styles.hint}>
          {hint}
        </Text>
      ) : null}
      {actionLabel && onAction ? <Button label={actionLabel} onPress={onAction} variant="secondary" full={false} style={{ marginTop: space.sm }} /> : null}
    </View>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useLang();
  const offline = error instanceof ApiError && error.code === 'network';
  return (
    <EmptyState
      icon={offline ? WifiOff : TriangleAlert}
      tone={offline ? 'neutral' : 'danger'}
      title={errorMessage(error, t)}
      actionLabel={t('retry')}
      onAction={onRetry}
    />
  );
}

const styles = StyleSheet.create({
  wrap: { alignItems: 'center', gap: space.md, paddingVertical: space.xxxl, paddingHorizontal: space.xl },
  badge: { width: 64, height: 64, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center' },
  hint: { maxWidth: 320 },
});
