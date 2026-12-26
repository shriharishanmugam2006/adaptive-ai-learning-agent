import { useEffect, useState } from 'react';
import { api } from '../lib/api';
import { useTheme } from '../context/ThemeContext';
import { THEME_PRESETS } from '../lib/themes';

export function SettingsPage() {
  const { mode, preset, setMode, setPreset } = useTheme();
  const [notice, setNotice] = useState('');

  useEffect(() => {
    api
      .get<{ theme?: { theme_preference?: 'dark' | 'light'; theme_preset?: string } }>('/settings')
      .then((res) => {
        const pref = res.theme?.theme_preference;
        const p = res.theme?.theme_preset;
        if (pref === 'dark' || pref === 'light') setMode(pref);
        if (p && THEME_PRESETS.some((item) => item.key === p)) setPreset(p);
      })
      .catch(() => {
        // Keep local preference when offline/unauthenticated
      });
  }, [setMode, setPreset]);

  const persist = async (nextMode: 'dark' | 'light', nextPreset: string) => {
    setMode(nextMode);
    setPreset(nextPreset);
    setNotice('');
    try {
      await api.patch('/settings/theme', {
        theme_preference: nextMode,
        theme_preset: nextPreset,
      });
      setNotice('Theme preference saved to your account.');
    } catch {
      setNotice('Applied locally (connect FastAPI + Supabase to sync across devices).');
    }
  };

  return (
    <div className="space-y-6">
      <div className="card-surface p-6 space-y-5">
        <div>
          <h1 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Settings & Theme Customisation</h1>
          <p className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
            Choose Dark or Light mode and your preferred LUMINA AI colour preset.
          </p>
        </div>

        <div className="flex gap-2">
          {(['dark', 'light'] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => persist(m, preset)}
              className="px-4 py-2 rounded-xl text-sm font-semibold capitalize border transition"
              style={
                mode === m
                  ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                  : { borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }
              }
            >
              {m} Mode
            </button>
          ))}
        </div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {THEME_PRESETS.map((p) => {
            const active = preset === p.key;
            const swatch = mode === 'dark' ? p.accentDark : p.accentLight;
            return (
              <button
                key={p.key}
                type="button"
                onClick={() => persist(mode, p.key)}
                className="panel-surface p-4 text-left transition hover:scale-[1.01]"
                style={active ? { borderColor: swatch, borderWidth: 2 } : undefined}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>{p.name}</span>
                  <span className="w-4 h-4 rounded-full" style={{ background: swatch }} />
                </div>
                <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{p.description}</div>
              </button>
            );
          })}
        </div>

        {notice && <div className="text-xs font-medium" style={{ color: 'var(--accent-color)' }}>{notice}</div>}
      </div>
    </div>
  );
}
