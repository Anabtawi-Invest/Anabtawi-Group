import React, { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { KeyRound, LogOut, Smartphone } from 'lucide-react-native';
import { Api } from '@/api/endpoints';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { ErrorState } from '@/components/EmptyState';
import { Input } from '@/components/Input';
import { Avatar, Row, SectionHeader } from '@/components/Misc';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import { Sheet } from '@/components/Sheet';
import { Skeleton } from '@/components/Skeleton';
import { Text } from '@/components/Text';
import { useToast } from '@/components/Toast';
import { keys, useProfile } from '@/hooks/queries';
import { Lang, useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { useSession } from '@/session/SessionProvider';
import { ThemePreference, useTheme } from '@/theme/ThemeProvider';
import { radius, space } from '@/theme/tokens';

export default function Profile() {
  const { t, lang, setLang, locale, row } = useLang();
  const { colors, preference, setPreference } = useTheme();
  const { signOut, appVersion } = useSession();
  const toast = useToast();
  const queryClient = useQueryClient();
  const profile = useProfile();
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [signOutOpen, setSignOutOpen] = useState(false);

  const data = profile.data;

  const details: [string, string][] = data
    ? ([
        [t('employeeNumber'), data.employee_number],
        [t('department'), data.department_name],
        [t('workLocation'), data.work_location],
        // LRI/PDI isolate keeps "+962 79 …" in reading order inside Arabic text.
        [t('phone'), data.mobile_phone ? `⁦${data.mobile_phone}⁩` : ''],
        [t('company'), data.company_name],
      ] as [string, string][]).filter(([, value]) => !!value)
    : [];

  return (
    <Screen
      title={t('profileTitle')}
      refreshing={profile.isRefetching}
      onRefresh={() => queryClient.invalidateQueries({ queryKey: keys.profile })}
    >
      {profile.isLoading ? (
        <Skeleton height={220} round={20} />
      ) : profile.isError && !data ? (
        <ErrorState error={profile.error} onRetry={() => profile.refetch()} />
      ) : data ? (
        <>
          <Card style={{ gap: space.lg }}>
            <Row gap={space.lg}>
              <Avatar name={data.name} size={64} />
              <View style={{ flex: 1, gap: 2 }}>
                <Text variant="heading">{data.name}</Text>
                {data.job_title ? (
                  <Text variant="label" color="secondary">
                    {data.job_title}
                  </Text>
                ) : null}
              </View>
            </Row>
            <View style={{ gap: space.md }}>
              {details.map(([label, value]) => (
                <View
                  key={label}
                  style={[row, styles.detail, { borderTopColor: colors.border }]}
                  accessible
                  accessibilityLabel={`${label}: ${value}`}
                >
                  <Text variant="label" color="secondary">
                    {label}
                  </Text>
                  <Text variant="label" style={{ flex: 1, textAlign: lang === 'ar' ? 'left' : 'right' }} tabular numberOfLines={2}>
                    {value}
                  </Text>
                </View>
              ))}
            </View>
          </Card>

          <OtpCard initialCode={data.otp_number} initialSeconds={data.otp_expires_in_seconds} />

          {data.device.device_name || data.device.platform ? (
            <Card style={{ gap: space.sm }}>
              <Row gap={space.md}>
                <View style={[styles.bubble, { backgroundColor: colors.primarySoft }]}>
                  <Smartphone size={20} color={colors.primary} />
                </View>
                <View style={{ flex: 1 }}>
                  <Text variant="bodyStrong">{t('deviceTitle')}</Text>
                  <Text variant="label" color="secondary" numberOfLines={1}>
                    {[data.device.manufacturer, data.device.model_name || data.device.device_name].filter(Boolean).join(' ')}
                  </Text>
                </View>
              </Row>
              {data.device.last_login ? (
                <Text variant="caption" color="secondary" tabular>
                  {t('deviceLastLogin')}: {formatStamp(data.device.last_login, locale)}
                </Text>
              ) : null}
            </Card>
          ) : null}
        </>
      ) : null}

      <SectionHeader title={t('appearance')} />
      <Segmented
        value={preference}
        onChange={(value: ThemePreference) => setPreference(value)}
        options={[
          { value: 'system', label: t('themeSystem') },
          { value: 'light', label: t('themeLight') },
          { value: 'dark', label: t('themeDark') },
        ]}
      />
      <SectionHeader title={t('language')} />
      <Segmented
        value={lang}
        onChange={(value: Lang) => setLang(value)}
        options={[
          { value: 'en', label: 'English' },
          { value: 'ar', label: 'العربية' },
        ]}
      />

      <View style={{ gap: space.md, marginTop: space.md }}>
        <Button label={t('changePassword')} icon={KeyRound} variant="secondary" onPress={() => setPasswordOpen(true)} />
        <Button label={t('signOut')} icon={LogOut} variant="dangerSoft" onPress={() => setSignOutOpen(true)} />
        <Text variant="caption" color="secondary" center>
          {t('version', { v: appVersion })}
        </Text>
      </View>

      <PasswordSheet open={passwordOpen} onClose={() => setPasswordOpen(false)} onDone={() => toast.show(t('passwordChanged'))} />

      <Sheet visible={signOutOpen} onClose={() => setSignOutOpen(false)} title={t('signOutTitle')}>
        <Text color="secondary">{t('signOutBody')}</Text>
        <Button label={t('signOut')} variant="danger" onPress={() => { setSignOutOpen(false); signOut(); }} />
        <Button label={t('cancel')} variant="ghost" onPress={() => setSignOutOpen(false)} />
      </Sheet>
    </Screen>
  );
}

function formatStamp(value: string, locale: string) {
  // Odoo returns UTC "YYYY-MM-DD HH:MM:SS".
  const date = new Date(value.replace(' ', 'T') + 'Z');
  if (isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(date);
}

function OtpCard({ initialCode, initialSeconds }: { initialCode: string; initialSeconds: number }) {
  const { t } = useLang();
  const { colors } = useTheme();
  const toast = useToast();
  const [code, setCode] = useState(initialSeconds > 0 ? initialCode : '');
  const [left, setLeft] = useState(initialSeconds > 0 ? initialSeconds : 0);
  const [busy, setBusy] = useState(false);

  const counting = left > 0;
  useEffect(() => {
    if (!counting) return;
    const id = setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [counting]);

  const generate = async () => {
    setBusy(true);
    try {
      const result = await Api.generateOtp();
      setCode(result.otp_number);
      setLeft(result.expires_in_seconds || 300);
    } catch (error) {
      toast.show(errorMessage(error, t), 'error');
    } finally {
      setBusy(false);
    }
  };

  const active = !!code && left > 0;
  return (
    <Card style={{ gap: space.md }}>
      <Text variant="bodyStrong">{t('otpTitle')}</Text>
      <Text variant="label" color="secondary">
        {t('otpHint')}
      </Text>
      {active ? (
        <View style={[styles.otp, { backgroundColor: colors.accentSoft }]}>
          <Text variant="display" tabular accessibilityLiveRegion="polite" style={{ letterSpacing: 6, color: colors.accentText, textAlign: 'center' }}>
            {code}
          </Text>
          <Text variant="caption" color="secondary" tabular center>
            {t('otpExpires', { n: left })}
          </Text>
        </View>
      ) : code ? (
        <Text variant="label" color="warning">
          {t('otpExpired')}
        </Text>
      ) : null}
      <Button label={t('otpGenerate')} variant="secondary" loading={busy} onPress={generate} />
    </Card>
  );
}

function PasswordSheet({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    const found: Record<string, string> = {};
    if (!current) found.current = t('passwordRequired');
    if (next.length < 8) found.next = t('passwordMin');
    if (confirm !== next) found.confirm = t('passwordMismatch');
    setErrors(found);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await Api.changePassword({ current_password: current, new_password: next, confirm_password: confirm });
      setCurrent('');
      setNext('');
      setConfirm('');
      onClose();
      onDone();
    } catch (error) {
      setErrors({ current: errorMessage(error, t) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet visible={open} onClose={onClose} title={t('changePassword')}>
      <Input label={t('currentPassword')} value={current} onChangeText={setCurrent} error={errors.current} secure ltr autoCapitalize="none" autoComplete="current-password" />
      <Input label={t('newPassword')} value={next} onChangeText={setNext} error={errors.next} secure ltr autoCapitalize="none" autoComplete="new-password" />
      <Input label={t('confirmPassword')} value={confirm} onChangeText={setConfirm} error={errors.confirm} secure ltr autoCapitalize="none" autoComplete="new-password" onSubmitEditing={submit} />
      <Button label={t('save')} loading={busy} onPress={submit} />
    </Sheet>
  );
}

const styles = StyleSheet.create({
  detail: { alignItems: 'center', gap: space.md, paddingTop: space.md, borderTopWidth: StyleSheet.hairlineWidth * 2 },
  bubble: { width: 40, height: 40, borderRadius: 20, alignItems: 'center', justifyContent: 'center' },
  otp: { borderRadius: radius.md, padding: space.lg, gap: space.xs },
});
