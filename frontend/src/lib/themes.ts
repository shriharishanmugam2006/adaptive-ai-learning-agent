export type ThemeMode = 'dark' | 'light';

export interface ThemePreset {
  key: string;
  name: string;
  description: string;
  accentDark: string;
  accentLight: string;
  btnDark: string;
  btnLight: string;
}

export const THEME_PRESETS: ThemePreset[] = [
  { key: 'ocean_blue', name: 'Ocean Blue', description: 'Crisp blue academic focus', accentDark: '#60A5FA', accentLight: '#2563EB', btnDark: '#2563EB', btnLight: '#1D4ED8' },
  { key: 'royal_purple', name: 'Royal Purple', description: 'Refined violet elegance', accentDark: '#A78BFA', accentLight: '#6D28D9', btnDark: '#6D28D9', btnLight: '#5B21B6' },
  { key: 'emerald_green', name: 'Emerald Green', description: 'Calm growth & clarity', accentDark: '#34D399', accentLight: '#059669', btnDark: '#059669', btnLight: '#047857' },
  { key: 'sunset_orange', name: 'Sunset Orange', description: 'Warm energizing study tone', accentDark: '#FB923C', accentLight: '#EA580C', btnDark: '#EA580C', btnLight: '#C2410C' },
  { key: 'rose_pink', name: 'Rose Pink', description: 'Modern coral rose accent', accentDark: '#FB7185', accentLight: '#E11D48', btnDark: '#E11D48', btnLight: '#BE123C' },
  { key: 'midnight', name: 'Midnight', description: 'Deep indigo night workspace', accentDark: '#818CF8', accentLight: '#4F46E5', btnDark: '#4338CA', btnLight: '#3730A3' },
  { key: 'teal', name: 'Teal', description: 'Balanced turquoise precision', accentDark: '#2DD4BF', accentLight: '#0D9488', btnDark: '#0D9488', btnLight: '#0F766E' },
  { key: 'monochrome', name: 'Monochrome', description: 'Minimal distraction-free slate', accentDark: '#CBD5E1', accentLight: '#334155', btnDark: '#475569', btnLight: '#1E293B' },
  { key: 'soft_academic', name: 'Soft Academic', description: 'Signature LUMINA AI lavender', accentDark: '#A78BFA', accentLight: '#6D28D9', btnDark: '#6D28D9', btnLight: '#6D28D9' },
];

export function applyThemeCssVars(mode: ThemeMode, presetKey: string): void {
  const preset = THEME_PRESETS.find((p) => p.key === presetKey) ?? THEME_PRESETS[8];
  const root = document.documentElement;
  if (mode === 'dark') {
    root.style.setProperty('--bg-primary', '#0F172A');
    root.style.setProperty('--bg-card', '#111827');
    root.style.setProperty('--bg-panel', '#1E293B');
    root.style.setProperty('--text-primary', '#F8FAFC');
    root.style.setProperty('--text-secondary', '#CBD5E1');
    root.style.setProperty('--text-muted', '#94A3B8');
    root.style.setProperty('--border-color', '#334155');
    root.style.setProperty('--accent-color', preset.accentDark);
    root.style.setProperty('--accent-soft', `${preset.accentDark}26`);
    root.style.setProperty('--btn-primary', preset.btnDark);
  } else {
    root.style.setProperty('--bg-primary', '#FAF9FF');
    root.style.setProperty('--bg-card', '#FFFFFF');
    root.style.setProperty('--bg-panel', '#F3F4F6');
    root.style.setProperty('--text-primary', '#1E1B4B');
    root.style.setProperty('--text-secondary', '#334155');
    root.style.setProperty('--text-muted', '#64748B');
    root.style.setProperty('--border-color', '#E2E8F0');
    root.style.setProperty('--accent-color', preset.accentLight);
    root.style.setProperty('--accent-soft', `${preset.accentLight}1A`);
    root.style.setProperty('--btn-primary', preset.btnLight);
  }
}
