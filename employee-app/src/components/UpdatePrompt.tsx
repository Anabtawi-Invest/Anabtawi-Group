import React, { useState } from 'react';
import { Image, Linking, StyleSheet, View } from 'react-native';
import { Download } from 'lucide-react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useUpdateCheck } from '@/hooks/useUpdateCheck';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { radius, space } from '@/theme/tokens';
import { Button } from './Button';
import { Card } from './Card';
import { Text } from './Text';

let dismissedVersion = '';

/** Optional update: dismissible card on Home. Android APK only. */
export function UpdateBanner() {
  const { state, info, downloadUrl } = useUpdateCheck();
  const { t } = useLang();
  const { colors } = useTheme();
  const [hidden, setHidden] = useState(dismissedVersion === info?.latest_version);

  if (state !== 'optional' || hidden || !info) return null;
  return (
    <Card tone="accent" style={{ gap: space.md }} accessibilityLabel={t('updateAvailable')}>
      <View style={[styles.row, { gap: space.md }]}>
        <View style={[styles.bubble, { backgroundColor: colors.surface }]}>
          <Download size={20} color={colors.accentText} />
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <Text variant="bodyStrong">{t('updateAvailable')}</Text>
          <Text variant="label" color="secondary">
            {t('updateReady', { v: info.latest_version })}
          </Text>
        </View>
      </View>
      <View style={[styles.row, { gap: space.md }]}>
        <View style={{ flex: 1 }}>
          <Button
            label={t('later')}
            variant="ghost"
            onPress={() => {
              dismissedVersion = info.latest_version;
              setHidden(true);
            }}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Button label={t('update')} icon={Download} onPress={() => Linking.openURL(downloadUrl)} />
        </View>
      </View>
    </Card>
  );
}

/** Required update: replaces the whole app until the new version is installed. */
export function ForcedUpdateScreen() {
  const { info, downloadUrl } = useUpdateCheck();
  const { t } = useLang();
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.forced, { paddingTop: insets.top + space.xxxl, paddingBottom: insets.bottom + space.xl }]}>
      <Image source={require('../../assets/brand/symbol.png')} style={styles.symbol} resizeMode="contain" accessible={false} />
      <View style={{ gap: space.md, alignItems: 'center' }}>
        <Text variant="title" center style={{ color: '#F4F2EA' }} accessibilityRole="header">
          {t('updateRequired')}
        </Text>
        <Text center style={{ color: '#B9BDD0', maxWidth: 340 }}>
          {info?.update_message || t('updateRequiredBody')}
        </Text>
      </View>
      <View style={{ width: '100%', maxWidth: 360 }}>
        <Button
          label={t('update')}
          icon={Download}
          size="lg"
          onPress={() => Linking.openURL(downloadUrl)}
          style={{ backgroundColor: '#D9B56C' }}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  bubble: { width: 40, height: 40, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center' },
  forced: {
    flex: 1,
    backgroundColor: '#090B18',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.xl,
  },
  symbol: { width: 132, height: 66 },
});
