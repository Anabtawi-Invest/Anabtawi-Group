import React, { useRef, useState } from 'react';
import { Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { ShieldAlert } from 'lucide-react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Button } from '@/components/Button';
import { Input, TextInputRef } from '@/components/Input';
import { Text } from '@/components/Text';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { ApiError } from '@/api/client';
import { useSession } from '@/session/SessionProvider';
import { useTheme } from '@/theme/ThemeProvider';
import { radius, space } from '@/theme/tokens';

export default function SignIn() {
  const { signIn, appVersion } = useSession();
  const { colors } = useTheme();
  const { t, lang, setLang, row } = useLang();
  const insets = useSafeAreaInsets();
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef<TextInputRef>(null);

  const submit = async () => {
    const missingLogin = !login.trim();
    const missingPassword = !password;
    setLoginError(missingLogin ? t('loginRequired') : null);
    setPasswordError(missingPassword ? t('passwordRequired') : null);
    setFormError(null);
    setLocked(false);
    if (missingLogin || missingPassword) return;
    setBusy(true);
    try {
      await signIn(login, password);
    } catch (error) {
      setLocked(error instanceof ApiError && error.code === 'DEVICE_ALREADY_REGISTERED');
      setFormError(errorMessage(error, t));
    } finally {
      setBusy(false);
    }
  };

  // Navy hero in both themes keeps the gold brand mark on its own background.
  const heroBg = '#090B18';

  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
        <View style={[styles.hero, { backgroundColor: heroBg, paddingTop: insets.top + space.xl }]}>
          <Pressable
            onPress={() => setLang(lang === 'en' ? 'ar' : 'en')}
            accessibilityRole="button"
            accessibilityLabel={lang === 'en' ? 'العربية' : 'English'}
            style={[styles.langBtn, { borderColor: 'rgba(255,255,255,0.28)' }]}
          >
            <Text variant="label" style={{ color: '#F4F2EA' }}>
              {lang === 'en' ? 'العربية' : 'English'}
            </Text>
          </Pressable>
          <Image source={require('../../assets/brand/symbol.png')} style={styles.symbol} resizeMode="contain" accessibilityIgnoresInvertColors accessible={false} />
          <Text variant="title" style={{ color: '#F4F2EA' }} center>
            {t('welcomeBack')}
          </Text>
          <Text center style={{ color: '#B9BDD0', maxWidth: 340 }}>
            {t('signInSubtitle')}
          </Text>
        </View>

        <View style={[styles.sheet, { backgroundColor: colors.bg }]}>
          <View style={styles.form}>
            {formError ? (
              <View
                accessibilityRole="alert"
                accessibilityLiveRegion="polite"
                style={[row, styles.alert, { backgroundColor: colors.dangerSoft, borderColor: colors.danger }]}
              >
                <ShieldAlert size={20} color={colors.danger} />
                <Text variant="label" color="danger" style={{ flex: 1 }}>
                  {formError}
                </Text>
              </View>
            ) : null}
            <Input
              label={t('login')}
              value={login}
              onChangeText={setLogin}
              error={loginError}
              ltr
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="username"
              textContentType="username"
              keyboardType="email-address"
              returnKeyType="next"
              onSubmitEditing={() => passwordRef.current?.focus()}
              editable={!busy}
            />
            <Input
              ref={passwordRef}
              label={t('password')}
              value={password}
              onChangeText={setPassword}
              error={passwordError}
              ltr
              secure
              autoCapitalize="none"
              autoComplete="current-password"
              textContentType="password"
              returnKeyType="go"
              onSubmitEditing={submit}
              editable={!busy}
            />
            <Button label={busy ? t('signingIn') : t('signIn')} onPress={submit} loading={busy} size="lg" />
            {locked ? (
              <Text variant="caption" color="secondary" center>
                {t('deviceLocked')}
              </Text>
            ) : null}
          </View>
          <Text variant="caption" color="secondary" center>
            {t('version', { v: appVersion })}
          </Text>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: 'center', gap: space.md, paddingHorizontal: space.xl, paddingBottom: space.xxxl + space.lg },
  langBtn: {
    alignSelf: 'flex-end',
    minHeight: 40,
    paddingHorizontal: space.lg,
    justifyContent: 'center',
    borderRadius: radius.pill,
    borderWidth: 1,
  },
  symbol: { width: 132, height: 66, marginVertical: space.md },
  sheet: {
    flex: 1,
    marginTop: -space.xl,
    borderTopLeftRadius: radius.xl,
    borderTopRightRadius: radius.xl,
    paddingHorizontal: space.xl,
    paddingTop: space.xl,
    paddingBottom: space.xl,
    alignItems: 'center',
    gap: space.xl,
  },
  form: { width: '100%', maxWidth: 440, gap: space.lg },
  alert: { alignItems: 'center', gap: space.sm, padding: space.md, borderRadius: radius.md, borderWidth: 1 },
});
