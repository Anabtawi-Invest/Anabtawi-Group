import React from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { Banknote, Plus } from 'lucide-react-native';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Row } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Skeleton } from '@/components/Skeleton';
import { StatusBadge } from '@/components/StatusBadge';
import { Text } from '@/components/Text';
import { keys, useAdvances } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { formatPlain } from '@/lib/format';
import { space } from '@/theme/tokens';

export default function Advance() {
  const { t, locale } = useLang();
  const router = useRouter();
  const queryClient = useQueryClient();
  const advances = useAdvances();

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: keys.advances });
  };

  return (
    <Screen title={t('advanceTitle')} refreshing={advances.isRefetching} onRefresh={refresh}>
      <Button label={t('newAdvance')} icon={Plus} onPress={() => router.push('/advance-new')} />

      {advances.isLoading ? (
        <View style={{ gap: space.md }}>
          <Skeleton height={104} round={20} />
          <Skeleton height={104} round={20} />
        </View>
      ) : advances.isError && !advances.data ? (
        <ErrorState error={advances.error} onRetry={() => advances.refetch()} />
      ) : advances.data && advances.data.records.length > 0 ? (
        <View style={{ gap: space.md }}>
          {advances.data.records.map((item) => (
            <Card key={item.id} style={{ gap: space.sm }}>
              <Row style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text variant="bodyStrong">{t('newAdvance')}</Text>
                  <Text variant="label" color="secondary" numberOfLines={2}>
                    {item.reason || item.name}
                  </Text>
                </View>
                <Text variant="bodyStrong" tabular>
                  {item.currency ? `${item.currency} ` : ''}
                  {formatPlain(item.amount, locale)}
                </Text>
              </Row>
              <StatusBadge state={item.state} />
            </Card>
          ))}
        </View>
      ) : (
        <EmptyState icon={Banknote} title={t('noAdvances')} hint={t('noAdvancesHint')} />
      )}
    </Screen>
  );
}
