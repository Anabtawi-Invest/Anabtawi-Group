import { useState } from 'react';
import { Platform } from 'react-native';
import * as Haptics from 'expo-haptics';
import * as Location from 'expo-location';
import { useQueryClient } from '@tanstack/react-query';
import { Api } from '@/api/endpoints';
import { useToast } from '@/components/Toast';
import { useLang } from '@/i18n';
import { errorMessage } from '@/lib/errors';
import { buildAttendanceGreeting, type AttendanceGreeting } from '@/lib/attendanceGreeting';
import { keys } from './queries';

type Place = { latitude: number; longitude: number; accuracy: number };

async function readPlace(): Promise<Place | 'denied' | 'unavailable'> {
  try {
    const current = await Location.getForegroundPermissionsAsync();
    const permission = current.granted ? current : await Location.requestForegroundPermissionsAsync();
    if (!permission.granted) return 'denied';
    const position = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
    return {
      latitude: position.coords.latitude,
      longitude: position.coords.longitude,
      accuracy: position.coords.accuracy ?? 9999,
    };
  } catch {
    return 'unavailable';
  }
}

/** Check in / out. Location is mandatory for check-in when HR requires it; check-out never blocks on GPS. */
export function useAttendanceAction(geoRequired: boolean, checkedIn: boolean) {
  const { t, lang } = useLang();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<'idle' | 'locating' | 'saving'>('idle');
  const [greeting, setGreeting] = useState<AttendanceGreeting | null>(null);

  const run = async () => {
    if (busy) return;
    setBusy(true);
    try {
      let body: Partial<Place> = {};
      const mustLocate = geoRequired && !checkedIn;
      if (mustLocate || geoRequired) {
        setPhase('locating');
        const place = await readPlace();
        if (typeof place === 'object') body = place;
        else if (mustLocate) {
          toast.show(place === 'denied' ? t('locationNeeded') : t('locationWeak'), 'error');
          return;
        }
      }
      setPhase('saving');
      const result = await Api.attendanceAction(body);
      if (Platform.OS !== 'web') Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
      toast.show(result.action === 'check_in' ? t('checkedInToast') : t('checkedOutToast'));
      setGreeting(
        buildAttendanceGreeting({
          action: result.action,
          fixedSchedule: Boolean(result.greeting_fixed_schedule),
          undertimeExempt: Boolean(result.greeting_undertime_exempt),
          employeeId: result.employee_id ?? 0,
          checkInUtc: result.check_in_utc,
          checkOutUtc: result.check_out_utc,
          lang,
        }),
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.attendanceStatus }),
        queryClient.invalidateQueries({ queryKey: ['attendance', 'history'] }),
      ]);
    } catch (error) {
      if (Platform.OS !== 'web') Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error).catch(() => {});
      toast.show(errorMessage(error, t), 'error');
    } finally {
      setPhase('idle');
      setBusy(false);
    }
  };

  return { run, busy, phase, greeting, clearGreeting: () => setGreeting(null) };
}
