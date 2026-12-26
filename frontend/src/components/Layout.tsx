import React, { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  BarChart3,
  HelpCircle,
  History,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Settings,
  Sparkles,
  Sun,
  Trophy,
  Upload,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { QuickGuide } from './QuickGuide';
import { QuickHelp } from './QuickHelp';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/chat', label: 'AI Chat', icon: MessageSquare },
  { to: '/documents', label: 'Upload Documents', icon: Upload },
  { to: '/studio', label: 'Learning Studio', icon: Sparkles },
  { to: '/trivia', label: 'Trivia Time', icon: Trophy },
  { to: '/history', label: 'Quiz History', icon: History },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export function Layout() {
  const { user, signOut } = useAuth();
  const { mode, setMode } = useTheme();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  const handleLogout = async () => {
    await signOut();
    navigate('/login');
  };

  const sidebarContent = (
    <div className="flex flex-col h-full p-4">
      <div className="flex items-center gap-3 px-2 py-2 mb-4">
        <div
          className="w-9 h-9 rounded-xl flex items-center justify-center font-extrabold text-white text-base shrink-0"
          style={{ background: 'var(--btn-primary)' }}
        >
          L
        </div>
        <div className="min-w-0">
          <div className="font-bold text-sm leading-tight" style={{ color: 'var(--text-primary)' }}>
            LUMINA AI
          </div>
          <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
            Learn Smarter. Test Better.
          </div>
        </div>
      </div>

      <div className="text-[11px] font-semibold uppercase tracking-wider px-3 mb-2" style={{ color: 'var(--text-muted)' }}>
        Workspace
      </div>
      <nav className="flex-1 space-y-1">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition ${
                isActive ? 'text-white shadow-sm' : 'hover:opacity-90'
              }`
            }
            style={({ isActive }) =>
              isActive
                ? { background: 'var(--btn-primary)' }
                : { color: 'var(--text-secondary)' }
            }
          >
            <Icon className="w-4 h-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="pt-4 mt-4 border-t" style={{ borderColor: 'var(--border-color)' }}>
        <div className="px-2 mb-3">
          <div className="text-xs font-semibold truncate" style={{ color: 'var(--text-primary)' }}>
            {(user?.user_metadata?.full_name as string) || user?.email?.split('@')[0] || 'Student'}
          </div>
          <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
            {user?.email}
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold border transition hover:opacity-80"
          style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
        >
          <LogOut className="w-3.5 h-3.5" />
          Logout
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex" style={{ background: 'var(--bg-primary)' }}>
      {/* Desktop Sidebar */}
      <aside
        className="hidden md:block w-64 shrink-0 border-r sticky top-0 h-screen"
        style={{ background: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
      >
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="w-64 h-full border-r" style={{ background: 'var(--bg-card)', borderColor: 'var(--border-color)' }}>
            {sidebarContent}
          </div>
          <button
            type="button"
            aria-label="Close navigation"
            className="flex-1 bg-black/50"
            onClick={() => setMobileOpen(false)}
          />
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header
          className="h-14 border-b px-4 md:px-6 flex items-center justify-between sticky top-0 z-30"
          style={{ background: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
        >
          <div className="flex items-center gap-3">
            <button
              type="button"
              className="md:hidden p-1.5 rounded-lg border"
              style={{ borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
              onClick={() => setMobileOpen((v) => !v)}
            >
              {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
            <span className="text-sm font-semibold whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
              LUMINA AI <span className="hidden lg:inline" style={{ color: 'var(--text-muted)' }}>· Learn Smarter. Test Better.</span>
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setGuideOpen(true)}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold btn-outline transition"
              title="Open Quick Guide & Tour"
            >
              <HelpCircle className="w-3.5 h-3.5" style={{ color: 'var(--accent-color)' }} />
              <span className="hidden sm:inline">Quick Guide</span>
            </button>
            <button
              type="button"
              onClick={() => setHelpOpen(true)}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold btn-accent transition"
              title="Open Quick Help Support Assistant"
            >
              <LifeBuoy className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Quick Help</span>
            </button>
            <button
              type="button"
              onClick={() => setMode('dark')}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition"
              style={
                mode === 'dark'
                  ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                  : { borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }
              }
            >
              <Moon className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Dark</span>
            </button>
            <button
              type="button"
              onClick={() => setMode('light')}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition"
              style={
                mode === 'light'
                  ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                  : { borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }
              }
            >
              <Sun className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Light</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
        <QuickGuide open={guideOpen} onClose={() => setGuideOpen(false)} />
        <QuickHelp open={helpOpen} onClose={() => setHelpOpen(false)} />
      </div>
    </div>
  );
}
