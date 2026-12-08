import React, { useMemo, useState } from 'react';
import { View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { Check, Inbox, X } from 'lucide-react-native';
import { Api } from '@/api/endpoints';
import type { AdvanceRecord } from '@/api/types';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Input } from '@/components/Input';
import { Avatar, Row } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import { Sheet } from '@/components/Sheet';
import { Skeleton } from '@/components/Skeleton';
import { Text } from '@/components/Text';
import { useToast } from '@/components/Toast';
import {
  keys,
  useManagerAdvances,
  useManagerLeaves,
  useManagerOvertime,
  useManagerSummary,
} from '@/hooks/queries';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { formatDateRange, formatPlain, hoursToClock } from '@/lib/format';
import { space } from '@/theme/tokens';

type Seg = 'leave' | 'overtime' | 'advance';
type Target = { kind: Seg; id: number; name: string };

function durationLabel(
  t: (key: string, vars?: Record<string, string | number>) => string,
  duration: string,
) {
  if (duration === 'limited') return t('durationLimited');
  if (duration === 'unlimited') return t('durationUnlimited');
  return t('durationOne');
}

export default function Approvals() {
  const { t, locale } = useLang();
  const toast = useToast();
  const queryClient = useQueryClient();
  const summary = useManagerSummary();
  const [seg, setSeg] = useState<Seg>('leave');
  const [employeeQuery, setEmployeeQuery] = useState('');
  const leaves = useManagerLeaves(true);
  const overtime = useManagerOvertime(true);
  const advances = useManagerAdvances(true);
  const active = seg === 'leave' ? leaves : seg === 'overtime' ? overtime : advances;

  const [busy, setBusy] = useState<string | null>(null);
  const [refusing, setRefusing] = useState<Target | null>(null);
  const [reason, setReason] = useState('');
  const [reasonError, setReasonError] = useState<string | null>(null);

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: keys.managerLeaves });
    queryClient.invalidateQueries({ queryKey: keys.managerOvertime });
    queryClient.invalidateQueries({ queryKey: keys.managerAdvances });
    queryClient.invalidateQueries({ queryKey: keys.managerSummary });
    queryClient.invalidateQueries({ queryKey: keys.advances });
  };

  const filteredLeaves = useMemo(() => {
    const q = employeeQuery.trim().toLowerCase();
    const rows = leaves.data?.records ?? [];
    if (!q) return rows;
    return rows.filter((item) => item.employee.toLowerCase().includes(q));
  }, [leaves.data, employeeQuery]);

  const filteredExtraHours = useMemo(() => {
    const q = employeeQuery.trim().toLowerCase();
    const rows = overtime.data?.records ?? [];
    if (!q) return rows;
    return rows.filter((item) => item.employee.toLowerCase().includes(q));
  }, [overtime.data, employeeQuery]);

  const filteredAdvances = useMemo(() => {
    const q = employeeQuery.trim().toLowerCase();
    const rows = advances.data?.records ?? [];
    if (!q) return rows;
    return rows.filter((item) => item.employee.toLowerCase().includes(q));
  }, [advances.data, employeeQuery]);

  const decide = async (target: Target, action: 'approve' | 'refuse', why?: string) => {
    const key = `${target.kind}-${target.id}`;
    if (busy) return;
    setBusy(key);
    try {
      if (target.kind === 'leave') {
        await Api.decideLeave({ id: target.id, action, reason: why });
      } else if (target.kind === 'overtime') {
        await Api.decideOvertime({ id: target.id, action, reason: why });
      } else {
        await Api.decideAdvance({ id: target.id, action });
        queryClient.setQueryData(keys.managerAdvances, (prev: { records?: AdvanceRecord[] } | undefined) => {
          if (!prev?.records) return prev;
          return { ...prev, records: prev.records.filter((row) => row.id !== target.id) };
        });
      }
      toast.show(action === 'approve' ? t('approvedToast') : t('refusedToast'));
      setRefusing(null);
      setReason('');
    } catch (error) {
      toast.show(errorMessage(error, t), 'error');
    } finally {
      setBusy(null);
      refresh();
    }
  };

  const confirmRefuse = () => {
    if (!refusing) return;
    if (refusing.kind === 'leave' && !reason.trim()) {
      setReasonError(t('reasonRequired'));
      return;
    }
    decide(refusing, 'refuse', reason.trim() || undefined);
  };

  const actions = (target: Target) => {
    const key = `${target.kind}-${target.id}`;
    const working = busy === key;
    return (
      <Row gap={space.md}>
        <View style={{ flex: 1 }}>
          <Button
            label={t('refuse')}
            icon={X}
            variant="dangerSoft"
            disabled={!!busy}
            onPress={() => {
              setReason('');
              setReasonError(null);
              setRefusing(target);
            }}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Button
            label={t('approve')}
            icon={Check}
            variant="success"
            loading={working}
            disabled={!!busy && !working}
            onPress={() => decide(target, 'approve')}
          />
        </View>
      </Row>
    );
  };

  const visibleCount =
    seg === 'leave' ? filteredLeaves.length : seg === 'overtime' ? filteredExtraHours.length : filteredAdvances.length;

  return (
    <Screen title={t('approvalsTitle')} refreshing={active.isRefetching} onRefresh={refresh}>
      <Segmented
        value={seg}
        onChange={setSeg}
        options={[
          { value: 'leave', label: t('segLeaves'), badge: summary.data?.pending_leaves },
          { value: 'overtime', label: t('segExtraHours'), badge: summary.data?.pending_overtime },
          { value: 'advance', label: t('segAdvance'), badge: summary.data?.pending_advances },
        ]}
      />

      <Input
        label={t('searchEmployee')}
        value={employeeQuery}
        onChangeText={setEmployeeQuery}
        autoCapitalize="none"
        autoCorrect={false}
      />

      {active.isLoading ? (
        <View style={{ gap: space.md }}>
          <Skeleton height={180} round={20} />
          <Skeleton height={180} round={20} />
        </View>
      ) : active.isError && !active.data ? (
        <ErrorState error={active.error} onRetry={() => active.refetch()} />
      ) : visibleCount === 0 ? (
        <EmptyState icon={Inbox} title={t('approvalsEmpty')} hint={t('approvalsEmptyHint')} />
      ) : seg === 'leave' ? (
        <View style={{ gap: space.md }}>
          {filteredLeaves.map((item) => {
            const hourly = item.hour_from !== null && item.hour_to !== null;
            return (
              <Card key={item.id} style={{ gap: space.md }}>
                <Row gap={space.md}>
                  <Avatar name={item.employee} size={44} />
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text variant="bodyStrong" numberOfLines={1}>
                      {item.employee}
                    </Text>
                    <Text variant="label" color="secondary" numberOfLines={1}>
                      {item.type}
                    </Text>
                  </View>
                </Row>
                <Row style={{ justifyContent: 'space-between' }}>
                  <Text variant="label" tabular>
                    {formatDateRange(item.date_from, item.date_to, locale)}
                    {hourly ? ` · ${hoursToClock(item.hour_from)}–${hoursToClock(item.hour_to)}` : ''}
                  </Text>
                  <Text variant="bodyStrong" tabular>
                    {hourly
                      ? t('hoursUnit', { n: formatPlain((item.hour_to ?? 0) - (item.hour_from ?? 0), locale) })
                      : t('daysUnit', { n: formatPlain(item.days, locale) })}
                  </Text>
                </Row>
                {item.reason ? (
                  <Text variant="label" color="secondary">
                    “{item.reason}”
                  </Text>
                ) : null}
                {actions({ kind: 'leave', id: item.id, name: item.employee })}
              </Card>
            );
          })}
        </View>
      ) : seg === 'overtime' ? (
        <View style={{ gap: space.md }}>
          {filteredExtraHours.map((item) => (
            <Card key={item.id} style={{ gap: space.md }}>
              <Row gap={space.md}>
                <Avatar name={item.employee} size={44} />
                <View style={{ flex: 1, gap: 2 }}>
                  <Text variant="bodyStrong" numberOfLines={1}>
                    {item.employee}
                  </Text>
                  <Text variant="label" color="secondary" numberOfLines={1}>
                    {item.category || t('segExtraHours')}
                  </Text>
                </View>
              </Row>
              <Row style={{ justifyContent: 'space-between' }}>
                <Text variant="label" tabular>
                  {formatDateRange(item.date_from, item.date_to, locale)}
                </Text>
                <Text variant="bodyStrong" tabular>
                  {t('hoursUnit', { n: formatPlain(item.hours, locale) })}
                </Text>
              </Row>
              {actions({ kind: 'overtime', id: item.id, name: item.employee })}
            </Card>
          ))}
        </View>
      ) : (
        <View style={{ gap: space.md }}>
          {filteredAdvances.map((item) => (
            <Card key={item.id} style={{ gap: space.md }}>
              <Row gap={space.md}>
                <Avatar name={item.employee} size={44} />
                <View style={{ flex: 1, gap: 2 }}>
                  <Text variant="bodyStrong" numberOfLines={1}>
                    {item.employee}
                  </Text>
                  <Text variant="label" color="secondary" numberOfLines={2}>
                    {item.reason || t('segAdvance')}
                  </Text>
                </View>
                <Text variant="bodyStrong" tabular>
                  {item.currency ? `${item.currency} ` : ''}
                  {formatPlain(item.amount, locale)}
                </Text>
              </Row>
              <Row style={{ justifyContent: 'space-between' }}>
                <Text variant="label" color="secondary">
                  {durationLabel(t, item.duration_type)}
                </Text>
                <Text variant="label" tabular>
                  {t('monthlyAmount')}: {formatPlain(item.monthly_amount || item.amount, locale)}
                </Text>
              </Row>
              {item.duration_type === 'limited' ? (
                <Text variant="label" color="secondary" tabular>
                  {t('totalAmount')}: {formatPlain(item.total_amount, locale)}
                </Text>
              ) : null}
              {item.date_start ? (
                <Text variant="label" color="secondary">
                  {t('adjustmentStart')}: {item.date_start}
                </Text>
              ) : null}
              {actions({ kind: 'advance', id: item.id, name: item.employee })}
            </Card>
          ))}
        </View>
      )}

      <Sheet visible={!!refusing} onClose={() => setRefusing(null)} title={t('refuseTitle')}>
        <Text color="secondary">{t('refuseHint', { name: refusing?.name ?? '' })}</Text>
        {refusing?.kind === 'leave' ? (
          <Input
            label={t('refuseReason')}
            value={reason}
            onChangeText={(v) => {
              setReason(v);
              if (reasonError) setReasonError(null);
            }}
            error={reasonError}
            multiline
            maxLength={300}
            autoFocus
          />
        ) : null}
        <Button label={t('refuseConfirm')} variant="danger" loading={!!busy} onPress={confirmRefuse} />
        <Button label={t('cancel')} variant="ghost" onPress={() => setRefusing(null)} />
      </Sheet>
    </Screen>
  );
}
