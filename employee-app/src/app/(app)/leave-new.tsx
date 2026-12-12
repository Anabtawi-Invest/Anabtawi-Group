import React, { useMemo, useState } from 'react';
import { Pressable, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { Paperclip, X } from 'lucide-react-native';
import { Api } from '@/api/endpoints';
import { Button } from '@/components/Button';
import { DateField } from '@/components/DateField';
import { ErrorState } from '@/components/EmptyState';
import { Input } from '@/components/Input';
import { SelectField } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import { Skeleton } from '@/components/Skeleton';
import { Text } from '@/components/Text';
import { TimeField } from '@/components/TimeField';
import { useToast } from '@/components/Toast';
import { keys, useBalances } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { formatPlain, toIsoDate } from '@/lib/format';
import { pickSupportingDocument, type PickedFile } from '@/lib/pickFile';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, radius, space } from '@/theme/tokens';

type Mode = 'days' | 'half' | 'hours';

export default function NewLeave() {
  const { t, row, locale } = useLang();
  const { colors } = useTheme();
  const router = useRouter();
  const toast = useToast();
  const queryClient = useQueryClient();
  const balances = useBalances();

  const today = toIsoDate(new Date());
  const [typeId, setTypeId] = useState<number | null>(null);
  const [mode, setMode] = useState<Mode>('days');
  const [from, setFrom] = useState<string>(today);
  const [to, setTo] = useState<string>(today);
  const [period, setPeriod] = useState<'am' | 'pm'>('am');
  const [startHour, setStartHour] = useState(9);
  const [endHour, setEndHour] = useState(10);
  const [reason, setReason] = useState('');
  const [attachment, setAttachment] = useState<PickedFile | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const types = useMemo(() => balances.data?.leave_types ?? [], [balances.data]);
  const selected = useMemo(() => types.find((item) => item.id === typeId) ?? null, [types, typeId]);
  const needsDocument = Boolean(selected?.support_document);
  const hoursOnly = selected?.request_unit === 'hour';
  const canHalf = selected?.request_unit === 'half_day';
  const maxRequest = selected?.limit_enabled && (selected.max_request ?? 0) > 0 ? selected.max_request ?? 0 : null;
  const maxUnit = hoursOnly || selected?.max_request_uom === 'hour' ? t('hoursUnitWord') : t('daysUnitWord');

  const modeOptions = hoursOnly
    ? [{ value: 'hours' as const, label: t('byHours') }]
    : [
        { value: 'days' as const, label: t('fullDays') },
        ...(canHalf ? [{ value: 'half' as const, label: t('halfDay') }] : []),
      ];

  const pickType = (id: number) => {
    setTypeId(id);
    setErrors((e) => ({ ...e, type: '', attachment: '', time: '' }));
    const next = types.find((item) => item.id === id);
    if (!next?.support_document) setAttachment(null);
    if (next?.request_unit === 'hour') {
      setMode('hours');
      setTo(from);
    } else if (mode === 'hours' || (mode === 'half' && next?.request_unit !== 'half_day')) {
      setMode('days');
    }
  };

  const changeFrom = (iso: string) => {
    setFrom(iso);
    if (mode !== 'days' || iso > to) setTo(iso);
  };

  const pickAttachment = async () => {
    try {
      const file = await pickSupportingDocument();
      if (!file) return;
      setAttachment(file);
      setErrors((e) => ({ ...e, attachment: '' }));
    } catch (error) {
      const code = error instanceof Error ? error.message : '';
      toast.show(code === 'attachment_too_large' ? t('documentTooLarge') : t('documentPickFailed'), 'error');
    }
  };

  const leaveScreen = () => {
    if (router.canGoBack()) {
      router.back();
      return;
    }
    router.replace('/requests');
  };

  const submit = async () => {
    const next: Record<string, string> = {};
    if (!selected) next.type = t('chooseType');
    if (!from || !to) next.dates = t('chooseDates');
    if (to < from) next.dates = t('chooseDates');
    if (!reason.trim()) next.reason = t('reasonRequired');
    if (selected?.request_unit === 'hour' && mode !== 'hours') next.time = t('hoursOnly');
    if (mode === 'hours' && endHour <= startHour) next.time = t('endAfterStart');
    if (mode === 'hours' && maxRequest != null && endHour - startHour > maxRequest) {
      next.time = t('requestLimit', { n: formatPlain(maxRequest, locale), unit: maxUnit });
    }
    if (mode === 'days' && maxRequest != null && selected?.request_unit !== 'hour') {
      const days = Math.round((Date.parse(to) - Date.parse(from)) / 86400000) + 1;
      if (days > maxRequest) next.dates = t('requestLimit', { n: formatPlain(maxRequest, locale), unit: maxUnit });
    }
    if (needsDocument && !attachment) next.attachment = t('documentRequired');
    setErrors(next);
    if (Object.keys(next).length) return;

    const single = mode !== 'days';
    setBusy(true);
    try {
      await Api.leaveCreate({
        holiday_status_id: selected!.id,
        request_date_from: from,
        request_date_to: single ? from : to,
        name: reason.trim(),
        ...(mode === 'hours' ? { request_unit_hours: true, request_hour_from: startHour, request_hour_to: endHour } : {}),
        ...(mode === 'half' ? { request_unit_half: true, request_date_from_period: period } : {}),
        ...(attachment
          ? {
              attachment: {
                name: attachment.name,
                mimetype: attachment.mimetype,
                datas: attachment.datas,
              },
            }
          : {}),
      });
      toast.show(t('requestSent'));
      queryClient.invalidateQueries({ queryKey: keys.leaves });
      queryClient.invalidateQueries({ queryKey: keys.balances });
      queryClient.invalidateQueries({ queryKey: keys.managerSummary });
      leaveScreen();
    } catch (error) {
      toast.show(errorMessage(error, t), 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen title={t('newLeaveTitle')} back onBack={leaveScreen} bottomInset={40}>
      {balances.isLoading ? (
        <View style={{ gap: space.md }}>
          <Skeleton height={64} round={14} />
          <Skeleton height={64} round={14} />
        </View>
      ) : balances.isError ? (
        <ErrorState error={balances.error} onRetry={() => balances.refetch()} />
      ) : (
        <>
          <SelectField
            label={t('leaveType')}
            placeholder={t('selectType')}
            value={typeId}
            onChange={pickType}
            error={errors.type}
            options={types.map((item) => ({
              value: item.id,
              label: item.name,
              hint: item.requires_allocation
                ? t('balanceLeft', {
                    n: t(item.request_unit === 'hour' ? 'hoursUnit' : 'daysUnit', {
                      n: formatPlain(item.remaining, locale),
                    }),
                  })
                : undefined,
            }))}
          />

          {maxRequest != null ? (
            <Text variant="caption" color="secondary">
              {t('maxRequest', { n: formatPlain(maxRequest, locale), unit: maxUnit })}
            </Text>
          ) : null}

          {modeOptions.length > 1 ? (
            <View style={{ gap: space.sm }}>
              <Text variant="label" color="secondary">
                {t('duration')}
              </Text>
              <Segmented
                value={mode}
                onChange={(nextMode) => {
                  setMode(nextMode);
                  if (nextMode !== 'days') setTo(from);
                }}
                options={modeOptions}
              />
            </View>
          ) : null}

          <View style={[row, { gap: space.md }]}>
            <DateField label={mode === 'days' ? t('dateFrom') : t('date')} value={from} onChange={changeFrom} error={errors.dates} />
            {mode === 'days' ? <DateField label={t('dateTo')} value={to} onChange={setTo} minDate={from} /> : null}
          </View>

          {mode === 'half' ? (
            <Segmented
              value={period}
              onChange={setPeriod}
              options={[
                { value: 'am', label: t('morning') },
                { value: 'pm', label: t('afternoon') },
              ]}
            />
          ) : null}

          {mode === 'hours' ? (
            <View style={{ gap: 6 }}>
              <View style={[row, { gap: space.md }]}>
                <TimeField
                  label={t('startTime')}
                  value={startHour}
                  max={23.75}
                  onChange={(v) => {
                    setStartHour(v);
                    if (endHour <= v) setEndHour(Math.min(24, v + 1));
                  }}
                />
                <TimeField label={t('endTime')} value={endHour} min={0.25} onChange={setEndHour} />
              </View>
              {errors.time ? (
                <Text variant="caption" color="danger" role="alert">
                  {errors.time}
                </Text>
              ) : null}
            </View>
          ) : null}

          <Input
            label={t('reason')}
            helper={t('reasonHint')}
            value={reason}
            onChangeText={(v) => {
              setReason(v);
              if (errors.reason) setErrors((e) => ({ ...e, reason: '' }));
            }}
            error={errors.reason}
            multiline
            maxLength={300}
          />

          {needsDocument ? (
            <View style={{ gap: space.sm }}>
              <Text variant="label" color="secondary">
                {t('supportingDocument')}
              </Text>
              <Text variant="caption" color="secondary">
                {t('supportingDocumentHint')}
              </Text>
              {attachment ? (
                <View
                  style={[
                    row,
                    {
                      alignItems: 'center',
                      gap: space.sm,
                      backgroundColor: colors.surface,
                      borderColor: colors.border,
                      borderWidth: 1,
                      borderRadius: radius.md,
                      minHeight: minTouch,
                      paddingHorizontal: space.lg,
                    },
                  ]}
                >
                  <Paperclip size={18} color={colors.primary} />
                  <Text style={{ flex: 1 }} numberOfLines={1}>
                    {attachment.name}
                  </Text>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={t('changeDocument')}
                    onPress={() => {
                      setAttachment(null);
                      setErrors((e) => ({ ...e, attachment: '' }));
                    }}
                    hitSlop={8}
                    style={{ padding: 4 }}
                  >
                    <X size={18} color={colors.textSecondary} />
                  </Pressable>
                </View>
              ) : null}
              <Button
                label={attachment ? t('changeDocument') : t('attachDocument')}
                variant="secondary"
                icon={Paperclip}
                onPress={pickAttachment}
                disabled={busy}
              />
              {errors.attachment ? (
                <Text variant="caption" color="danger" role="alert">
                  {errors.attachment}
                </Text>
              ) : null}
            </View>
          ) : null}

          <Button label={busy ? t('submitting') : t('submitRequest')} onPress={submit} loading={busy} size="lg" />
        </>
      )}
    </Screen>
  );
}
