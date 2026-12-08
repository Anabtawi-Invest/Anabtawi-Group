import React from 'react';
import { Platform, StyleSheet } from 'react-native';
import { Tabs } from 'expo-router';
import { Banknote, ClipboardCheck, FileText, House, Inbox, MessagesSquare, UserRound } from 'lucide-react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { fontFamily } from '@/components/Text';
import { useManagerSummary } from '@/hooks/queries';
import { useLang } from '@/i18n';
import { useTheme } from '@/theme/ThemeProvider';

export default function TabsLayout() {
  const { colors } = useTheme();
  const { t, lang } = useLang();
  const insets = useSafeAreaInsets();
  const summary = useManagerSummary();
  const isManager = !!summary.data?.is_manager;
  const pending =
    (summary.data?.pending_leaves ?? 0) +
    (summary.data?.pending_overtime ?? 0) +
    (summary.data?.pending_advances ?? 0);

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.textSecondary,
        tabBarHideOnKeyboard: true,
        tabBarLabelStyle: { fontFamily: fontFamily(lang, '600'), fontSize: 11, marginTop: 2 },
        tabBarStyle: {
          backgroundColor: colors.surface,
          borderTopColor: colors.border,
          borderTopWidth: StyleSheet.hairlineWidth * 2,
          height: 76 + insets.bottom,
          paddingTop: 8,
          paddingBottom: Math.max(insets.bottom, 10),
          ...(Platform.OS === 'web' ? { maxWidth: 720, width: '100%', alignSelf: 'center' } : null),
        },
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{ title: t('tabHome'), tabBarIcon: ({ color }) => <House size={24} color={color} strokeWidth={2} /> }}
      />
      <Tabs.Screen
        name="requests"
        options={{ title: t('tabRequests'), tabBarIcon: ({ color }) => <ClipboardCheck size={24} color={color} strokeWidth={2} /> }}
      />
      <Tabs.Screen
        name="advance"
        options={{ title: t('tabAdvance'), tabBarIcon: ({ color }) => <Banknote size={24} color={color} strokeWidth={2} /> }}
      />
      <Tabs.Screen
        name="approvals"
        options={{
          title: t('tabApprovals'),
          href: isManager ? undefined : null,
          tabBarBadge: pending > 0 ? pending : undefined,
          tabBarBadgeStyle: { backgroundColor: colors.danger, color: '#FFFFFF', fontFamily: fontFamily(lang, '700'), fontSize: 11 },
          tabBarIcon: ({ color }) => <Inbox size={24} color={color} strokeWidth={2} />,
        }}
      />
      <Tabs.Screen
        name="payslips"
        options={{ title: t('tabPayslips'), tabBarIcon: ({ color }) => <FileText size={24} color={color} strokeWidth={2} /> }}
      />
      <Tabs.Screen
        name="hr-messages"
        options={{
          title: t('tabHrMessage'),
          tabBarIcon: ({ color }) => <MessagesSquare size={24} color={color} strokeWidth={2} />,
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{ title: t('tabProfile'), tabBarIcon: ({ color }) => <UserRound size={24} color={color} strokeWidth={2} /> }}
      />
    </Tabs>
  );
}
