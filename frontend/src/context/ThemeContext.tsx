import React, { createContext, useContext, useEffect, useState } from 'react';
import { applyThemeCssVars, ThemeMode } from '../lib/themes';

interface ThemeContextValue {
  mode: ThemeMode;
  preset: string;
  setMode: (mode: ThemeMode) => void;
  setPreset: (preset: string) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [mode, setModeState] = useState<ThemeMode>(
    () =>
      ((localStorage.getItem('lumina_ai_theme_mode') ||
        localStorage.getItem('quizai_theme_mode')) as ThemeMode) || 'dark'
  );
  const [preset, setPresetState] = useState<string>(
    () =>
      localStorage.getItem('lumina_ai_theme_preset') ||
      localStorage.getItem('quizai_theme_preset') ||
      'soft_academic'
  );

  useEffect(() => {
    applyThemeCssVars(mode, preset);
    localStorage.setItem('lumina_ai_theme_mode', mode);
    localStorage.setItem('lumina_ai_theme_preset', preset);
  }, [mode, preset]);

  return (
    <ThemeContext.Provider
      value={{
        mode,
        preset,
        setMode: setModeState,
        setPreset: setPresetState,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error('useTheme must be used inside ThemeProvider');
  return ctx;
}
