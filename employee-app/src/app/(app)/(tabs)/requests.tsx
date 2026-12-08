import React from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { CalendarDays, Plus } from 'lucide-react-native';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Row } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Skeleton } from '@/components/Skeleton';
import { StatusBadge } from '@/components/StatusBadge';
import { Text } from '@/components/Text';
import { keys, useLeaves } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { formatDateRange, formatPlain, hoursToClock } from '@/lib/format';
import { space } from '@/theme/tokens';

export default function Requests() {
  const { t, locale } = useLang();
  const router = useRouter();
  const queryClient = useQueryClient();
  const leaves = useLeaves();

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: keys.leaves });
    queryClient.invalidateQueries({ queryKey: keys.balances });
  };

  return (
    <Screen title={t('requestsTitle')} refreshing={leaves.isRefetching} onRefresh={refresh}>
      <Button label={t('newRequest')} icon={Plus} onPress={() => router.push('/leave-new')} />

      {leaves.isLoading ? (
        <View style={{ gap: space.md }}>
          <Skeleton height={104} round={20} />
          <Skeleton height={104} round={20} />
          <Skeleton height={104} round={20} />
        </View>
      ) : leaves.isError && !leaves.data ? (
        <ErrorState error={leaves.error} onRetry={() => leaves.refetch()} />
      ) : leaves.data && leaves.data.records.length > 0 ? (
        <View style={{ gap: space.md }}>
          {leaves.data.records.map((item) => {
            const hourly = item.hour_from !== null && item.hour_to !== null;
            return (
              <Card key={item.id} style={{ gap: space.sm }}>
                <Row style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text variant="bodyStrong">{item.type}</Text>
                    <Text variant="label" color="secondary" tabular>
                      {formatDateRange(item.date_from, item.date_to, locale)}
                      {hourly ? ` · ${hoursToClock(item.hour_from)}–${hoursToClock(item.hour_to)}` : ''}
                    </Text>
                  </View>
                  <Text variant="bodyStrong" tabular>
                    {hourly
                      ? t('hoursUnit', { n: formatPlain((item.hour_to ?? 0) - (item.hour_from ?? 0), locale) })
                      : t('daysUnit', { n: formatPlain(item.days, locale) })}
                  </Text>
                </Row>
                {item.name ? (
                  <Text variant="label" color="secondary" numberOfLines={2}>
                    {item.name}
                  </Text>
                ) : null}
                <StatusBadge state={item.state} />
              </Card>
            );
          })}
        </View>
      ) : (
        <EmptyState icon={CalendarDays} title={t('noLeaves')} hint={t('noLeavesHint')} />
      )}
    </Screen>
  );
}
