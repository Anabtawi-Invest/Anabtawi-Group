import { ApiError } from '@/api/client';
import type { TranslationKey } from '@/i18n/en';

export function errorMessage(error: unknown, t: (key: TranslationKey) => string): string {
  if (!(error instanceof ApiError)) return t('genericError');
  switch (error.code) {
    case 'network':
      return t('networkError');
    case 'access_denied':
      return t('invalidCredentials');
    case 'DEVICE_ALREADY_REGISTERED':
      return t('deviceLocked');
    case 'session_expired':
    case 'unauthorized':
      return t('sessionExpired');
    case 'invalid_state':
      return t('alreadyHandled');
    case 'location_accuracy':
      return t('locationWeak');
    case 'server_error':
      return t('genericError');
    default:
      // Validation messages come from Odoo and already explain what to fix.
      return error.message && error.message !== 'Request failed' ? error.message : t('genericError');
  }
}
