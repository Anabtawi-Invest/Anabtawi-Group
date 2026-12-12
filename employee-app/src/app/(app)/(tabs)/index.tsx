import React, { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { CalendarPlus, ChevronLeft, ChevronRight, Clock, Inbox, LogIn, LogOut, MapPin, Sun, WifiOff, X } from 'lucide-react-native';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { DateField } from '@/components/DateField';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Avatar, Row, SectionHeader } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { UpdateBanner } from '@/components/UpdatePrompt';
import { Skeleton } from '@/components/Skeleton';
import { Text } from '@/components/Text';
import { useAttendanceAction } from '@/hooks/useAttendanceAction';
import { useAttendanceHistory, useAttendanceStatus, useBalances, useManagerSummary, useProfile } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { formatClock, formatDayOfStamp, formatHoursDuration, formatPlain } from '@/lib/format';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';

const PAGE_SIZE = 5;

export default function Home() {
  const { colors } = useTheme();
  const { t, locale, row, isRTL } = useLang();
  const router = useRouter();
  const queryClient = useQueryClient();
  const profile = useProfile();
  const status = useAttendanceStatus();
  const [dateFrom, setDateFrom] = useState<string | null>(null);
  const [dateTo, setDateTo] = useState<string | null>(null);
  const [pageOffset, setPageOffset] = useState(0);
  const latest = useAttendanceHistory({ limit: 1, offset: 0 });
  const history = useAttendanceHistory({
    limit: PAGE_SIZE,
    offset: pageOffset,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
  });
  const balances = useBalances();
  const summary = useManagerSummary();

  const checkedIn = status.data?.attendance_state === 'checked_in';
  const action = useAttendanceAction(!!status.data?.geo_required, checkedIn);

  const hour = new Date().getHours();
  const greeting = hour < 12 ? t('goodMorning') : hour < 18 ? t('goodAfternoon') : t('goodEvening');
  const firstName = (profile.data?.name ?? '').split(' ')[0];

  const open = latest.data?.records.find((r) => !r.check_out);
  const refreshing = status.isRefetching || history.isRefetching || balances.isRefetching;
  const refresh = () => queryClient.invalidateQueries();
  const rangeError = dateFrom && dateTo && dateTo < dateFrom ? t('invalidDates') : null;
  const total = history.data?.total ?? 0;
  const hasFilter = !!(dateFrom || dateTo);
  const pageFrom = total === 0 ? 0 : pageOffset + 1;
  const pageTo = Math.min(pageOffset + (history.data?.records.length ?? 0), total);
  const canPrev = pageOffset > 0;
  const canNext = !!history.data?.has_more;

  const setFrom = (iso: string) => {
    setDateFrom(iso);
    if (dateTo && dateTo < iso) setDateTo(iso);
    setPageOffset(0);
  };
  const setTo = (iso: string) => {
    setDateTo(iso);
    setPageOffset(0);
  };
  const clearDates = () => {
    setDateFrom(null);
    setDateTo(null);
    setPageOffset(0);
  };

  const pending =
    (summary.data?.pending_leaves ?? 0) +
    (summary.data?.pending_overtime ?? 0) +
    (summary.data?.pending_advances ?? 0);
  const Chevron = isRTL ? ChevronLeft : ChevronRight;
  const offline = (status.isError || balances.isError) && !!(status.data || balances.data);

  // Hero is always a dark "brand" surface so the gold accents keep their contrast.
  const heroBg = '#10142B';
  const heroText = '#F4F2EA';
  const heroMuted = '#AEB3CB';
  const gold = '#D9B56C';

  const phaseLabel = action.phase === 'locating' ? t('gettingLocation') : checkedIn ? t('checkOut') : t('checkIn');

  const balanceRows = useMemo(() => (balances.data?.leave_types ?? []).slice(0, 4), [balances.data]);

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <Row gap={space.md}>
        <Avatar name={profile.data?.name ?? ''} />
        <View style={{ flex: 1, gap: 2 }}>
          <Text color="secondary" variant="label">
            {greeting}
          </Text>
          {profile.isLoading ? <Skeleton width={160} height={24} /> : (
            <Text variant="title" numberOfLines={1} accessibilityRole="header">
              {firstName || profile.data?.name}
            </Text>
          )}
        </View>
      </Row>

      <UpdateBanner />

      {offline ? (
        <Row gap={space.sm} style={[styles.offline, { backgroundColor: colors.warningSoft }]}>
          <WifiOff size={16} color={colors.warning} />
          <Text variant="caption" color="warning" style={{ flex: 1 }}>
            {t('offlineShowing')}
          </Text>
        </Row>
      ) : null}

      {/* Attendance hero */}
      <View style={[styles.hero, { backgroundColor: heroBg }]}>
        {status.isLoading ? (
          <View style={{ gap: space.md }}>
            <Skeleton width={120} height={20} style={{ backgroundColor: '#242A4F' }} />
            <Skeleton width={180} height={44} style={{ backgroundColor: '#242A4F' }} />
            <Skeleton height={56} round={radius.md} style={{ backgroundColor: '#242A4F' }} />
          </View>
        ) : status.isError && !status.data ? (
          <ErrorState error={status.error} onRetry={() => status.refetch()} />
        ) : (
          <>
            <Row gap={space.sm}>
              <View style={[styles.dot, { backgroundColor: checkedIn ? '#4FD1A1' : '#7C829E' }]} />
              <Text variant="label" style={{ color: heroMuted }} accessibilityLiveRegion="polite">
                {checkedIn ? t('statusCheckedIn') : t('statusCheckedOut')}
              </Text>
            </Row>
            <View style={{ gap: 2 }}>
              <Text variant="caption" style={{ color: heroMuted }}>
                {t('workedToday')}
              </Text>
              <Text variant="display" tabular style={{ color: heroText, fontSize: 44, lineHeight: 52 }}>
                {formatHoursDuration(status.data?.today_worked_hours ?? 0, locale)}
                <Text variant="heading" style={{ color: heroMuted }}>
                  {' '}
                  {t('hoursUnit', { n: '' }).trim()}
                </Text>
              </Text>
              {checkedIn && open ? (
                <Row gap={6}>
                  <Clock size={14} color={heroMuted} />
                  <Text variant="caption" tabular style={{ color: heroMuted }}>
                    {t('inLabel')} {formatClock(open.check_in)}
                  </Text>
                </Row>
              ) : null}
            </View>
            <Button
              label={phaseLabel}
              icon={checkedIn ? LogOut : LogIn}
              onPress={action.run}
              loading={action.busy}
              size="lg"
              variant={checkedIn ? 'secondary' : 'primary'}
              style={!checkedIn ? { backgroundColor: gold } : undefined}
              accessibilityHint={status.data?.geo_required ? t('gettingLocation') : undefined}
            />
            {status.data?.geo_required ? (
              <Row gap={6}>
                <MapPin size={14} color={heroMuted} />
                <Text variant="caption" style={{ color: heroMuted, flex: 1 }}>
                  {profile.data?.work_location || t('gettingLocation')}
                </Text>
              </Row>
            ) : null}
          </>
        )}
      </View>

      {action.greeting ? (
        <View
          accessibilityRole="text"
          accessibilityLiveRegion="polite"
          style={[
            row,
            styles.greeting,
            { backgroundColor: colors.accentSoft, borderColor: colors.accent },
          ]}
        >
          <View style={[styles.iconBubble, { backgroundColor: colors.surface }]}>
            <Sun size={22} color={colors.accentText} />
          </View>
          <Text
            variant="bodyStrong"
            style={[{ flex: 1 }, isRTL ? { textAlign: 'right', writingDirection: 'rtl' } : { textAlign: 'left', writingDirection: 'ltr' }]}
          >
            {action.greeting.message}
          </Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t('close')}
            onPress={action.clearGreeting}
            hitSlop={8}
            style={{ minWidth: minTouch, minHeight: minTouch, alignItems: 'center', justifyContent: 'center' }}
          >
            <X size={18} color={colors.textSecondary} />
          </Pressable>
        </View>
      ) : null}

      {/* Manager banner */}
      {summary.data?.is_manager && pending > 0 ? (
        <Card onPress={() => router.push('/approvals')} tone="accent" accessibilityLabel={t('waitingForYou')}>
          <Row gap={space.md}>
            <View style={[styles.iconBubble, { backgroundColor: colors.surface }]}>
              <Inbox size={22} color={colors.accentText} />
            </View>
            <View style={{ flex: 1 }}>
              <Text variant="bodyStrong">{t('waitingForYou')}</Text>
              <Text variant="label" color="secondary">
                {t('waitingCount', { n: pending })}
              </Text>
            </View>
            <Chevron size={20} color={colors.textSecondary} />
          </Row>
        </Card>
      ) : null}

      {/* Quick actions */}
      <Tile icon={CalendarPlus} label={t('requestLeave')} onPress={() => router.push('/leave-new')} />

      {/* Balances */}
      <SectionHeader title={t('leaveBalance')} />
      <Card>
        {balances.isLoading ? (
          <View style={{ gap: space.lg }}>
            <Skeleton height={44} />
            <Skeleton height={44} />
          </View>
        ) : balances.isError && !balances.data ? (
          <ErrorState error={balances.error} onRetry={() => balances.refetch()} />
        ) : balanceRows.length === 0 ? (
          <Text color="secondary">{t('noBalances')}</Text>
        ) : (
          <View style={{ gap: space.lg }}>
            {balanceRows.map((item) => {
              const unit = item.request_unit === 'hour' ? 'hoursUnit' : 'daysUnit';
              return (
                <View key={item.id} accessible accessibilityLabel={`${item.name}, ${formatPlain(item.remaining, locale)} ${t('remainingLabel')}`}>
                  <Row style={{ justifyContent: 'space-between' }}>
                    <Text variant="bodyStrong" style={{ flex: 1 }} numberOfLines={1}>
                      {item.name}
                    </Text>
                    <Text variant="bodyStrong" tabular>
                      {t(unit, { n: formatPlain(item.remaining, locale) })}{' '}
                      <Text variant="caption" color="secondary">
                        {t('remainingLabel')}
                      </Text>
                    </Text>
                  </Row>
                </View>
              );
            })}
          </View>
        )}
      </Card>

      {/* Recent activity */}
      <SectionHeader title={t('recentActivity')} />
      <View style={{ gap: space.md }}>
        <Row gap={space.md}>
          <DateField label={t('activityFrom')} value={dateFrom} onChange={setFrom} />
          <DateField label={t('activityTo')} value={dateTo} onChange={setTo} minDate={dateFrom} error={rangeError} />
        </Row>
        {hasFilter ? <Button label={t('clearDates')} variant="ghost" onPress={clearDates} /> : null}

        <Card padded={false}>
          {history.isLoading ? (
            <View style={{ padding: space.lg, gap: space.md }}>
              <Skeleton height={36} />
              <Skeleton height={36} />
              <Skeleton height={36} />
            </View>
          ) : history.isError && !history.data ? (
            <View style={{ padding: space.lg }}>
              <ErrorState error={history.error} onRetry={() => history.refetch()} />
            </View>
          ) : history.data && history.data.records.length > 0 ? (
            history.data.records.map((record, index, list) => (
              <View
                key={record.id}
                style={[
                  row,
                  styles.activity,
                  { borderBottomColor: colors.border, borderBottomWidth: index < list.length - 1 ? StyleSheet.hairlineWidth * 2 : 0 },
                ]}
                accessible
              >
                <View style={{ flex: 1 }}>
                  <Text variant="bodyStrong">{formatDayOfStamp(record.check_in, locale)}</Text>
                  <Text variant="caption" color="secondary" tabular>
                    {t('inLabel')} {formatClock(record.check_in)} · {t('outLabel')}{' '}
                    {record.check_out ? formatClock(record.check_out) : t('stillWorking')}
                  </Text>
                </View>
                <Text variant="bodyStrong" tabular>
                  {t('hoursUnit', { n: formatHoursDuration(record.worked_hours, locale) })}
                </Text>
              </View>
            ))
          ) : (
            <EmptyState icon={Clock} title={hasFilter ? t('noAttendanceInRange') : t('noAttendance')} />
          )}
        </Card>

        {total > 0 ? (
          <View style={{ gap: space.sm }}>
            <Text variant="caption" color="secondary" style={{ textAlign: 'center' }}>
              {t('activityPage', { from: pageFrom, to: pageTo, total })}
            </Text>
            <Row gap={space.md}>
              <View style={{ flex: 1 }}>
                <Button
                  label={t('previousPage')}
                  icon={isRTL ? ChevronRight : ChevronLeft}
                  variant="secondary"
                  disabled={!canPrev || history.isFetching}
                  onPress={() => setPageOffset((value) => Math.max(0, value - PAGE_SIZE))}
                />
              </View>
              <View style={{ flex: 1 }}>
                <Button
                  label={t('nextPage')}
                  icon={isRTL ? ChevronLeft : ChevronRight}
                  variant="secondary"
                  disabled={!canNext || history.isFetching}
                  onPress={() => setPageOffset((value) => value + PAGE_SIZE)}
                />
              </View>
            </Row>
          </View>
        ) : null}
      </View>
    </Screen>
  );
}

function Tile({ icon: Icon, label, onPress }: { icon: typeof CalendarPlus; label: string; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Card onPress={onPress} accessibilityLabel={label} style={{ gap: space.md, minHeight: 104 }}>
      <View style={[styles.iconBubble, { backgroundColor: colors.primarySoft }]}>
        <Icon size={22} color={colors.primary} />
      </View>
      <Text variant="bodyStrong">{label}</Text>
    </Card>
  );
}

const styles = StyleSheet.create({
  hero: { borderRadius: radius.xl, padding: space.xl, gap: space.lg },
  dot: { width: 10, height: 10, borderRadius: 5 },
  iconBubble: { width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center' },
  activity: { alignItems: 'center', gap: space.md, paddingHorizontal: space.lg, paddingVertical: space.md, minHeight: 60 },
  offline: { padding: space.md, borderRadius: radius.md },
  greeting: { alignItems: 'center', gap: space.md, padding: space.md, borderRadius: radius.lg, borderWidth: 1 },
});
