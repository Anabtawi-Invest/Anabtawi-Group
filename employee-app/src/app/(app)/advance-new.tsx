import React, { useState } from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { Api } from '@/api/endpoints';
import { Button } from '@/components/Button';
import { DateField } from '@/components/DateField';
import { Input } from '@/components/Input';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import { Text } from '@/components/Text';
import { useToast } from '@/components/Toast';
import { keys } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { toIsoDate } from '@/lib/format';
import { space } from '@/theme/tokens';

type DurationType = 'one' | 'limited' | 'unlimited';

export default function NewAdvance() {
  const { t } = useLang();
  const router = useRouter();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [durationType, setDurationType] = useState<DurationType>('one');
  const [monthlyAmount, setMonthlyAmount] = useState('');
  const [dateStart, setDateStart] = useState(toIsoDate(new Date()));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const parseAmount = (value: string) => Number(String(value).replace(/,/g, '').trim());
  const locked = busy || submitted;

  const submit = async () => {
    if (locked) return;
    const next: Record<string, string> = {};
    const value = parseAmount(amount);
    if (!Number.isFinite(value) || value <= 0) next.amount = t('advanceAmountInvalid');
    if (!reason.trim()) next.reason = t('reasonRequired');

    const monthly = parseAmount(monthlyAmount || amount);
    if (!Number.isFinite(monthly) || monthly <= 0) next.monthly_amount = t('advanceAmountInvalid');
    if (durationType === 'limited' && Number.isFinite(value) && monthly > value) {
      next.monthly_amount = t('totalAmountHint');
    }
    if (!dateStart) next.date_start = t('advanceFieldsRequired');

    setErrors(next);
    if (Object.keys(next).length) return;

    setBusy(true);
    try {
      await Api.advanceCreate({
        amount: value,
        reason: reason.trim(),
        duration_type: durationType,
        monthly_amount: monthly,
        // Limited loans: total always equals requested amount.
        total_amount: durationType === 'limited' ? value : undefined,
        date_start: dateStart,
      });
      setSubmitted(true);
      toast.show(t('requestSent'));
      queryClient.invalidateQueries({ queryKey: keys.advances });
      queryClient.invalidateQueries({ queryKey: keys.managerSummary });
      queryClient.invalidateQueries({ queryKey: keys.managerAdvances });
      router.replace('/advance');
    } catch (error) {
      toast.show(errorMessage(error, t), 'error');
      setBusy(false);
    }
  };

  return (
    <Screen title={t('newAdvanceTitle')} back={!submitted}>
      <View style={{ gap: space.lg }}>
        <Text color="secondary">{t('advanceAmountHint')}</Text>
        <Input
          label={t('advanceAmount')}
          value={amount}
          onChangeText={(value) => {
            setAmount(value);
            setErrors((e) => ({ ...e, amount: '' }));
            if (!monthlyAmount) setMonthlyAmount(value);
          }}
          keyboardType="decimal-pad"
          error={errors.amount}
          editable={!locked}
        />
        <Segmented
          value={durationType}
          onChange={(value) => {
            if (locked) return;
            setDurationType(value as DurationType);
          }}
          options={[
            { value: 'one', label: t('durationOne') },
            { value: 'limited', label: t('durationLimited') },
            { value: 'unlimited', label: t('durationUnlimited') },
          ]}
        />
        <Input
          label={t('monthlyAmount')}
          value={monthlyAmount}
          onChangeText={(value) => {
            setMonthlyAmount(value);
            setErrors((e) => ({ ...e, monthly_amount: '' }));
          }}
          keyboardType="decimal-pad"
          error={errors.monthly_amount}
          editable={!locked}
        />
        <DateField
          label={t('adjustmentStart')}
          value={dateStart}
          onChange={(value) => {
            if (locked) return;
            setDateStart(value);
            setErrors((e) => ({ ...e, date_start: '' }));
          }}
        />
        <Input
          label={t('reason')}
          value={reason}
          onChangeText={(value) => {
            setReason(value);
            setErrors((e) => ({ ...e, reason: '' }));
          }}
          multiline
          placeholder={t('advanceReasonHint')}
          error={errors.reason}
          editable={!locked}
        />
        {!submitted ? (
          <>
            <Button
              label={busy ? t('submitting') : t('submitRequest')}
              onPress={submit}
              loading={busy}
              disabled={busy}
            />
            <Button label={t('cancel')} variant="secondary" onPress={() => router.back()} disabled={busy} />
          </>
        ) : null}
      </View>
    </Screen>
  );
}
