import React from 'react';
import { Stack } from 'expo-router';
import { useTheme } from '@/theme/ThemeProvider';

export default function AppLayout() {
  const { colors } = useTheme();
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }}>
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="leave-new" options={{ presentation: 'modal', animation: 'slide_from_bottom' }} />
      <Stack.Screen name="advance-new" options={{ presentation: 'modal', animation: 'slide_from_bottom' }} />
      <Stack.Screen name="hr-message-new" options={{ presentation: 'modal', animation: 'slide_from_bottom' }} />
    </Stack>
  );
}
