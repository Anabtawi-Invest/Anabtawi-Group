export type ColorTokens = {
  bg: string;
  surface: string;
  surfaceAlt: string;
  text: string;
  textSecondary: string;
  textOnPrimary: string;
  border: string;
  primary: string;
  primaryPressed: string;
  primarySoft: string;
  accent: string;
  accentText: string;
  accentSoft: string;
  success: string;
  successSoft: string;
  warning: string;
  warningSoft: string;
  danger: string;
  dangerSoft: string;
  info: string;
  infoSoft: string;
  scrim: string;
  shadow: string;
};

// Brand: Anabtawi gold on deep navy. Light mode uses a navy primary with gold
// reserved for brand moments; dark mode flips to a gold primary on navy.
export const lightColors: ColorTokens = {
  bg: '#F6F5F0',
  surface: '#FFFFFF',
  surfaceAlt: '#EEECE4',
  text: '#11142B',
  textSecondary: '#555A70',
  textOnPrimary: '#FFFFFF',
  border: '#E3E0D6',
  primary: '#1B2150',
  primaryPressed: '#12173B',
  primarySoft: '#E9EAF5',
  accent: '#B58A34',
  accentText: '#7A5712',
  accentSoft: '#F5ECD6',
  success: '#0B7A55',
  successSoft: '#DDF3EA',
  warning: '#9A5200',
  warningSoft: '#FBEBD0',
  danger: '#B9302A',
  dangerSoft: '#FADFDD',
  info: '#2B52C9',
  infoSoft: '#E3EBFC',
  scrim: 'rgba(9,11,24,0.5)',
  shadow: '#0B0E24',
};

export const darkColors: ColorTokens = {
  bg: '#090B18',
  surface: '#12152A',
  surfaceAlt: '#1B1F38',
  text: '#F4F2EA',
  textSecondary: '#A9AEC4',
  textOnPrimary: '#15120A',
  border: '#2A2F4D',
  primary: '#D9B56C',
  primaryPressed: '#C79F52',
  primarySoft: '#262B4A',
  accent: '#D9B56C',
  accentText: '#E8CC90',
  accentSoft: '#2B2412',
  success: '#4FD1A1',
  successSoft: '#123A2D',
  warning: '#F5B45A',
  warningSoft: '#3E2B0F',
  danger: '#FF8F89',
  dangerSoft: '#4A1B19',
  info: '#8FAEFF',
  infoSoft: '#1B2850',
  scrim: 'rgba(0,0,0,0.6)',
  shadow: '#000000',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32, xxxl: 48 } as const;
export const radius = { sm: 10, md: 14, lg: 20, xl: 28, pill: 999 } as const;
export const minTouch = 48;

export type TextVariant = 'display' | 'title' | 'heading' | 'body' | 'bodyStrong' | 'label' | 'caption';

export const typeScale: Record<TextVariant, { size: number; line: number; weight: '400' | '500' | '600' | '700' }> = {
  display: { size: 34, line: 40, weight: '700' },
  title: { size: 24, line: 30, weight: '700' },
  heading: { size: 18, line: 24, weight: '600' },
  body: { size: 16, line: 24, weight: '400' },
  bodyStrong: { size: 16, line: 24, weight: '600' },
  label: { size: 14, line: 20, weight: '500' },
  caption: { size: 12, line: 16, weight: '500' },
};

export const motion = { fast: 150, base: 220, slow: 320 } as const;
