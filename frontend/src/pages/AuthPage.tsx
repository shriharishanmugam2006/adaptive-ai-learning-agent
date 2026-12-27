import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export function AuthPage({ initialTab = 'login' }: { initialTab?: 'login' | 'register' | 'reset' }) {
  const { signIn, signUp, signInWithGoogle, resetPassword, configured } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState<'login' | 'register' | 'reset'>(initialTab);
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setMessage('');
    setBusy(true);
    try {
      if (tab === 'login') {
        await signIn(email, password);
        navigate('/dashboard');
      } else if (tab === 'register') {
        await signUp(email, password, fullName);
        setMessage('Account created. Check your email if confirmation is required, then sign in.');
      } else {
        await resetPassword(email);
        setMessage('Password reset instructions sent to your email.');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="min-h-screen flex items-center justify-center p-4" style={{ background: 'var(--bg-primary)' }}>
      <div className="w-full max-w-md card-surface p-7 shadow-xl">
        <div className="text-center mb-6">
          <div
            className="w-12 h-12 rounded-2xl mx-auto flex items-center justify-center font-extrabold text-white text-xl mb-3"
            style={{ background: 'var(--btn-primary)' }}
          >
            L
          </div>
          <h1 className="text-2xl font-extrabold" style={{ color: 'var(--text-primary)' }}>
            LUMINA AI
          </h1>
          <p className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
            Learn Smarter. Test Better.
          </p>
        </div>

        {!configured && (
          <div className="mb-4 p-3 rounded-xl text-xs border" style={{ borderColor: '#F59E0B55', background: '#F59E0B1A', color: 'var(--text-primary)' }}>
            Supabase is not configured yet. Copy <code>frontend/.env.example</code> to <code>frontend/.env</code> with your project URL and anon key.
          </div>
        )}

        <div className="grid grid-cols-3 gap-1 p-1 rounded-xl mb-5" style={{ background: 'var(--bg-panel)' }}>
          {(['login', 'register', 'reset'] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => {
                setTab(t);
                setError('');
                setMessage('');
              }}
              className="py-1.5 rounded-lg text-xs font-semibold capitalize transition"
              style={tab === t ? { background: 'var(--btn-primary)', color: '#fff' } : { color: 'var(--text-secondary)' }}
            >
              {t === 'reset' ? 'Reset' : t}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {tab === 'register' && (
            <div>
              <label htmlFor="full-name" className="block text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Full Name</label>
              <input
                id="full-name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full px-3 py-2 rounded-xl text-sm border outline-none"
                style={{ background: 'var(--bg-panel)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
              />
            </div>
          )}
          <div>
            <label htmlFor="email" className="block text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Email</label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 rounded-xl text-sm border outline-none"
              style={{ background: 'var(--bg-panel)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            />
          </div>
          {tab !== 'reset' && (
            <div>
              <label htmlFor="password" className="block text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Password</label>
              <input
                id="password"
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3 py-2 rounded-xl text-sm border outline-none"
                style={{ background: 'var(--bg-panel)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
              />
            </div>
          )}

          {error && <div className="p-2.5 rounded-lg text-xs text-red-400 bg-red-500/10 border border-red-500/30">{error}</div>}
          {message && <div className="p-2.5 rounded-lg text-xs text-emerald-400 bg-emerald-500/10 border border-emerald-500/30">{message}</div>}

          <button type="submit" disabled={busy || !configured} className="w-full py-2.5 rounded-xl text-sm font-semibold btn-accent">
            {busy ? 'Please wait…' : tab === 'login' ? 'Sign In' : tab === 'register' ? 'Create Account' : 'Send Reset Link'}
          </button>
        </form>

        <div className="my-4 flex items-center gap-3 text-[11px]" style={{ color: 'var(--text-muted)' }}>
          <div className="flex-1 h-px" style={{ background: 'var(--border-color)' }} />
          OR
          <div className="flex-1 h-px" style={{ background: 'var(--border-color)' }} />
        </div>

        <button
          type="button"
          disabled={!configured || busy}
          onClick={() => signInWithGoogle().catch((err) => setError(err.message))}
          className="w-full py-2.5 rounded-xl text-sm font-semibold border transition hover:opacity-85 disabled:opacity-50"
          style={{ borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
        >
          Continue with Google
        </button>
      </div>
    </main>
  );
}
