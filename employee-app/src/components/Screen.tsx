import React from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { type Href, useRouter } from 'expo-router';
import { ChevronLeft, ChevronRight } from 'lucide-react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';
import { minTouch, space } from '@/theme/tokens';
import { Text } from './Text';

type Props = {
  title?: string;
  subtitle?: string;
  right?: React.ReactNode;
  back?: boolean;
  /** Override back navigation (e.g. replace to a tab when history is empty). */
  onBack?: () => void;
  /** Used when the back button is pressed and there is no screen to return to. */
  backHref?: Href;
  refreshing?: boolean;
  onRefresh?: () => void;
  /** Extra bottom space so content clears a fixed bar */
  bottomInset?: number;
  scroll?: boolean;
  children: React.ReactNode;
};

export const CONTENT_MAX_WIDTH = 720;

export function Screen({
  title,
  subtitle,
  right,
  back,
  onBack,
  backHref = '/',
  refreshing,
  onRefresh,
  bottomInset = 24,
  scroll = true,
  children,
}: Props) {
  const { colors } = useTheme();
  const { row, isRTL, t } = useLang();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const Back = isRTL ? ChevronRight : ChevronLeft;

  const handleBack = () => {
    if (onBack) {
      onBack();
      return;
    }
    if (router.canGoBack()) {
      router.back();
      return;
    }
    router.replace(backHref);
  };

  const header =
    title || back ? (
      <View style={styles.header}>
        {back ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t('back')}
            hitSlop={8}
            onPress={handleBack}
            style={[styles.backBtn, { backgroundColor: colors.surface, borderColor: colors.border }]}
          >
            <Back size={22} color={colors.text} />
          </Pressable>
        ) : null}
        <View style={[row, styles.titleRow]}>
          <View style={{ flex: 1, gap: 2 }}>
            {title ? (
              <Text variant="title" accessibilityRole="header">
                {title}
              </Text>
            ) : null}
            {subtitle ? <Text color="secondary">{subtitle}</Text> : null}
          </View>
          {right}
        </View>
      </View>
    ) : null;

  const body = (
    <View style={[styles.inner, { gap: space.lg }]}>
      {header}
      {children}
    </View>
  );

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: insets.top }}>
      {scroll ? (
        <ScrollView
          contentContainerStyle={{ paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: bottomInset + insets.bottom, alignItems: 'center' }}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          contentInsetAdjustmentBehavior="never"
          refreshControl={onRefresh ? <RefreshControl refreshing={!!refreshing} onRefresh={onRefresh} tintColor={colors.primary} colors={[colors.primary]} /> : undefined}
        >
          {body}
        </ScrollView>
      ) : (
        <View style={{ flex: 1, paddingHorizontal: space.lg, paddingTop: space.md, alignItems: 'center' }}>{body}</View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  inner: { width: '100%', maxWidth: CONTENT_MAX_WIDTH },
  header: { gap: space.md, marginBottom: space.xs },
  titleRow: { alignItems: 'center', gap: space.md },
  backBtn: {
    width: minTouch - 4,
    height: minTouch - 4,
    borderRadius: 999,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
