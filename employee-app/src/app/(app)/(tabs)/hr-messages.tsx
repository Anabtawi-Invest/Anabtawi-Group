import React, { useMemo } from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { MessageSquarePlus, MessagesSquare, Paperclip } from 'lucide-react-native';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Row } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Skeleton } from '@/components/Skeleton';
import { Text } from '@/components/Text';
import { keys, useHrMessages } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { space } from '@/theme/tokens';

export default function HrMessages() {
  const { t, locale, row } = useLang();
  const { colors } = useTheme();
  const router = useRouter();
  const queryClient = useQueryClient();
  const messages = useHrMessages();

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: keys.hrMessages });
  };

  const records = messages.data?.records ?? [];
  const hrName = messages.data?.hr_responsible || records.find((item) => item.hr_responsible)?.hr_responsible || '';

  const thread = useMemo(() => records, [records]);

  return (
    <Screen title={t('hrMessageTitle')} refreshing={messages.isRefetching} onRefresh={refresh}>
      <Button
        label={t('newHrMessage')}
        icon={MessageSquarePlus}
        onPress={() => router.push('/hr-message-new')}
      />

      {hrName ? (
        <Text variant="label" color="secondary">
          {t('hrMessageTo', { name: hrName })}
        </Text>
      ) : null}

      {messages.isLoading ? (
        <View style={{ gap: space.md }}>
          <Skeleton height={104} round={20} />
          <Skeleton height={104} round={20} />
        </View>
      ) : messages.isError && !messages.data ? (
        <ErrorState error={messages.error} onRetry={() => messages.refetch()} />
      ) : thread.length > 0 ? (
        <View style={{ gap: space.md }}>
          {thread.map((item) => {
            const mine = Boolean(item.is_mine);
            return (
              <View
                key={item.id}
                style={[
                  row,
                  {
                    justifyContent: mine ? 'flex-end' : 'flex-start',
                  },
                ]}
              >
                <Card
                  style={{
                    gap: space.sm,
                    flexShrink: 1,
                    backgroundColor: mine ? colors.primarySoft : colors.surface,
                    borderColor: mine ? colors.primary : colors.border,
                  }}
                >
                  <Text variant="label" color="secondary">
                    {mine ? t('hrMessageYou') : item.author || hrName || t('hrMessageFromHr')}
                  </Text>
                  <Text>{item.body}</Text>
                  {item.has_attachment || (item.attachments && item.attachments.length > 0) ? (
                    <Row style={{ alignItems: 'center', gap: 6 }}>
                      <Paperclip size={14} color={colors.textSecondary} />
                      <Text variant="label" color="secondary">
                        {item.attachments?.[0]?.name || t('hrMessageHasAttachment')}
                      </Text>
                    </Row>
                  ) : null}
                  {item.create_date ? (
                    <Text variant="label" color="secondary">
                      {new Date(item.create_date).toLocaleString(locale)}
                    </Text>
                  ) : null}
                </Card>
              </View>
            );
          })}
        </View>
      ) : (
        <EmptyState icon={MessagesSquare} title={t('noHrMessages')} hint={t('noHrMessagesHint')} />
      )}
    </Screen>
  );
}
