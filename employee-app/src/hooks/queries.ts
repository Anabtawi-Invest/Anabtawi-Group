import { useQuery } from '@tanstack/react-query';
import { Api } from '@/api/endpoints';
import { useSession } from '@/session/SessionProvider';

// Keys are shared so a mutation can invalidate exactly what it changed.
export const keys = {
  profile: ['profile'] as const,
  attendanceStatus: ['attendance', 'status'] as const,
  attendanceHistory: (params?: {
    limit?: number;
    offset?: number;
    date_from?: string;
    date_to?: string;
  }) => ['attendance', 'history', params?.limit ?? 5, params?.offset ?? 0, params?.date_from ?? '', params?.date_to ?? ''] as const,
  balances: ['leave', 'balances'] as const,
  leaves: ['leave', 'list'] as const,
  overtimeCategories: ['overtime', 'categories'] as const,
  overtime: ['overtime', 'list'] as const,
  payslips: ['payslips'] as const,
  managerSummary: ['manager', 'summary'] as const,
  managerLeaves: ['manager', 'leaves'] as const,
  managerOvertime: ['manager', 'overtime'] as const,
  managerAdvances: ['manager', 'advances'] as const,
  advances: ['advance', 'list'] as const,
  advanceInputTypes: ['advance', 'input-types'] as const,
  hrMessages: ['hr-messages', 'list'] as const,
};

function useAuthedQuery<T>(key: readonly unknown[], fn: () => Promise<T>, options?: { staleTime?: number; enabled?: boolean }) {
  const { token } = useSession();
  return useQuery({
    queryKey: key,
    queryFn: fn,
    enabled: !!token && (options?.enabled ?? true),
    staleTime: options?.staleTime ?? 30_000,
  });
}

export const useProfile = () => useAuthedQuery(keys.profile, Api.profile, { staleTime: 5 * 60_000 });
export const useAttendanceStatus = () => useAuthedQuery(keys.attendanceStatus, Api.attendanceStatus, { staleTime: 10_000 });
export const useAttendanceHistory = (params?: {
  limit?: number;
  offset?: number;
  date_from?: string;
  date_to?: string;
}) =>
  useAuthedQuery(keys.attendanceHistory(params), () =>
    Api.attendanceHistory({
      limit: params?.limit ?? 5,
      offset: params?.offset ?? 0,
      date_from: params?.date_from || undefined,
      date_to: params?.date_to || undefined,
    }),
  );
export const useBalances = () => useAuthedQuery(keys.balances, Api.leaveBalances, { staleTime: 60_000 });
export const useLeaves = () => useAuthedQuery(keys.leaves, Api.leaveList);
export const useOvertimeCategories = () => useAuthedQuery(keys.overtimeCategories, Api.overtimeCategories, { staleTime: 10 * 60_000 });
export const useOvertime = () => useAuthedQuery(keys.overtime, Api.overtimeList);
export const usePayslips = () => useAuthedQuery(keys.payslips, Api.payslips, { staleTime: 5 * 60_000 });
export const useManagerSummary = () => useAuthedQuery(keys.managerSummary, Api.managerSummary, { staleTime: 20_000 });
export const useManagerLeaves = (enabled: boolean) => useAuthedQuery(keys.managerLeaves, Api.managerLeaves, { staleTime: 10_000, enabled });
export const useManagerOvertime = (enabled: boolean) => useAuthedQuery(keys.managerOvertime, Api.managerOvertime, { staleTime: 10_000, enabled });
export const useManagerAdvances = (enabled: boolean) => useAuthedQuery(keys.managerAdvances, Api.managerAdvances, { staleTime: 10_000, enabled });
export const useAdvances = () => useAuthedQuery(keys.advances, Api.advanceList);
export const useAdvanceInputTypes = (enabled = true) =>
  useAuthedQuery(keys.advanceInputTypes, Api.advanceInputTypes, { staleTime: 10 * 60_000, enabled });
export const useHrMessages = () => useAuthedQuery(keys.hrMessages, Api.hrMessageList);
