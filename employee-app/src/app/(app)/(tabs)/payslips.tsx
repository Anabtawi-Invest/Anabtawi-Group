import React, { useState } from 'react';
import { View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { Download, FileText } from 'lucide-react-native';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Row } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Skeleton } from '@/components/Skeleton';
import { Text } from '@/components/Text';
import { useToast } from '@/components/Toast';
import { keys, usePayslips } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { formatDateRange, formatNumber, periodLabel } from '@/lib/format';
import { ApiError } from '@/api/client';
import { downloadPayslip } from '@/lib/payslip';
import { useTheme } from '@/theme/ThemeProvider';
import { space } from '@/theme/tokens';

export default function Payslips() {
  const { t, locale } = useLang();
  const { colors } = useTheme();
  const toast = useToast();
  const queryClient = useQueryClient();
  const payslips = usePayslips();
  const [busyId, setBusyId] = useState<number | null>(null);

  const download = async (id: number, name: string) => {
    if (busyId) return;
    setBusyId(id);
    try {
      await downloadPayslip(id, name);
      toast.show(t('payslipSaved'));
    } catch (error) {
      const message = error instanceof ApiError && error.message && error.message !== 'Download failed'
        ? error.message
        : t('payslipFailed');
      toast.show(message, 'error');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Screen
      title={t('payslipsTitle')}
      refreshing={payslips.isRefetching}
      onRefresh={() => queryClient.invalidateQueries({ queryKey: keys.payslips })}
    >
      {payslips.isLoading ? (
        <View style={{ gap: space.md }}>
          <Skeleton height={168} round={20} />
          <Skeleton height={168} round={20} />
        </View>
      ) : payslips.isError && !payslips.data ? (
        <ErrorState error={payslips.error} onRetry={() => payslips.refetch()} />
      ) : payslips.data && payslips.data.records.length > 0 ? (
        <View style={{ gap: space.md }}>
          {payslips.data.records.map((slip) => (
            <Card key={slip.id} style={{ gap: space.lg }}>
              <Row style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text variant="heading">{periodLabel(slip.date_from, slip.date_to, locale)}</Text>
                  <Text variant="caption" color="secondary" tabular>
                    {formatDateRange(slip.date_from, slip.date_to, locale)}
                  </Text>
                </View>
                <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' }}>
                  <FileText size={20} color={colors.accentText} />
                </View>
              </Row>
              <Row style={{ justifyContent: 'space-between', alignItems: 'flex-end' }}>
                <View style={{ gap: 2 }}>
                  <Text variant="caption" color="secondary">
                    {t('netPay')}
                  </Text>
                  <Text variant="title" tabular>
                    {formatNumber(slip.net_wage, locale)}
                  </Text>
                </View>
                <View style={{ gap: 2, alignItems: 'flex-end' }}>
                  <Text variant="caption" color="secondary">
                    {t('basicPay')}
                  </Text>
                  <Text variant="bodyStrong" tabular color="secondary">
                    {formatNumber(slip.basic_wage, locale)}
                  </Text>
                </View>
              </Row>
              <Button
                label={busyId === slip.id ? t('downloading') : t('download')}
                icon={Download}
                variant="secondary"
                loading={busyId === slip.id}
                disabled={busyId !== null && busyId !== slip.id}
                onPress={() => download(slip.id, slip.number)}
              />
            </Card>
          ))}
        </View>
      ) : (
        <EmptyState icon={FileText} title={t('noPayslips')} hint={t('noPayslipsHint')} />
      )}
    </Screen>
  );
}
