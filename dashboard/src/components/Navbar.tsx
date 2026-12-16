import { usePreferences } from '../hooks/usePreferences';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  CalendarClock,
  CheckCheck,
  ChevronDown,
  Cpu,
  Database,
  LogOut,
  Menu,
  Radio,
  Settings,
  ShieldAlert,
  SlidersHorizontal,
  User,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { LogoutModal } from './LogoutModal';
import { apiClient } from '../api/client';
import { Badge } from './Badge';
import { NotificationItem } from '../types';
import ovalensLogo from '../assets/logos/ovalens_logo_final.svg';

interface NavbarProps {
  onToggleSidebar?: () => void;
  sidebarOpen?: boolean;
}

function formatNotificationTime(iso: string): string {
  const parsed = Date.parse(iso);
  if (!Number.isFinite(parsed)) return '';
  const diffSeconds = Math.max(0, Math.floor((Date.now() - parsed) / 1000));
  if (diffSeconds < 60) return 'Just now';
  const diffMinutes = Math.floor(diffSeconds / 60);
  if (diffMinutes < 60) return `${diffMinutes}m ago`;
  const diffHours = Math.floor(diffMinutes / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return new Date(parsed).toLocaleDateString('en-PH', { month: 'short', day: 'numeric' });
}

export const Navbar: React.FC<NavbarProps> = ({ onToggleSidebar, sidebarOpen = false }) => {
  const { user, logout } = useAuth();
  const { pollingInterval } = usePreferences();
  const navigate = useNavigate();
  const [showLogoutModal, setShowLogoutModal] = useState(false);
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifError, setNotifError] = useState(false);
  const [isMarkingAll, setIsMarkingAll] = useState(false);
  const [isApiOnline, setIsApiOnline] = useState<boolean | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const notifContainerRef = useRef<HTMLDivElement>(null);
  const notifTriggerRef = useRef<HTMLButtonElement>(null);

  const loadNotifications = useCallback(async () => {
    try {
      const feed = await apiClient.getNotifications();
      setNotifications(feed.items);
      setUnreadCount(feed.unread_count);
      setNotifError(false);
    } catch {
      setNotifError(true);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const checkBackend = async () => {
      const healthy = await apiClient.checkHealth();
      if (active) setIsApiOnline(healthy);
    };
    void checkBackend();
    void loadNotifications();
    const onUpdated = () => { void loadNotifications(); };
    window.addEventListener('ovalens:notifications-updated', onUpdated);
    const interval = pollingInterval > 0
      ? setInterval(() => {
          void checkBackend();
          void loadNotifications();
        }, pollingInterval * 1000)
      : undefined;
    return () => {
      active = false;
      window.removeEventListener('ovalens:notifications-updated', onUpdated);
      clearInterval(interval);
    };
  }, [pollingInterval, loadNotifications]);

  useEffect(() => {
    if (!isDropdownOpen) return;
    menuRef.current?.querySelector<HTMLButtonElement>('button')?.focus();
    const outside = (event: PointerEvent) => {
      if (!dropdownRef.current?.contains(event.target as Node)) setIsDropdownOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [isDropdownOpen]);

  useEffect(() => {
    if (!isNotifOpen) return;
    void loadNotifications();
    const outside = (event: PointerEvent) => {
      if (!notifContainerRef.current?.contains(event.target as Node)) setIsNotifOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [isNotifOpen, loadNotifications]);

  const getInitials = (name?: string) => {
    const parts = name?.replace(/\([^)]*\)/g, '').trim().split(/\s+/).filter(Boolean) ?? [];
    return parts.length > 1 ? `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase() : (parts[0]?.slice(0, 2).toUpperCase() || 'OP');
  };

  const handleNavigate = (path: string) => {
    setIsDropdownOpen(false);
    navigate(path);
  };

  const handleNotificationSelect = async (item: NotificationItem) => {
    setIsNotifOpen(false);
    if (!item.is_read) {
      setNotifications(prev => prev.map(entry => (
        entry.notification_id === item.notification_id ? { ...entry, is_read: true } : entry
      )));
      setUnreadCount(prev => Math.max(0, prev - 1));
      try {
        await apiClient.markNotificationRead(item.notification_id);
        window.dispatchEvent(new CustomEvent('ovalens:notifications-updated'));
      } catch {
        void loadNotifications();
      }
    }
    navigate(item.href);
  };

  const handleMarkAllRead = async () => {
    if (isMarkingAll || unreadCount === 0) return;
    setIsMarkingAll(true);
    try {
      await apiClient.markAllNotificationsRead();
      setNotifications(prev => prev.map(entry => ({ ...entry, is_read: true })));
      setUnreadCount(0);
      window.dispatchEvent(new CustomEvent('ovalens:notifications-updated'));
    } catch {
      void loadNotifications();
    } finally {
      setIsMarkingAll(false);
    }
  };

  const handleNotifKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      setIsNotifOpen(false);
      notifTriggerRef.current?.focus();
    }
  };

  const handleMenuKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      setIsDropdownOpen(false);
      triggerRef.current?.focus();
    }
    if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      event.preventDefault();
      const buttons = Array.from(menuRef.current?.querySelectorAll<HTMLButtonElement>('button') ?? []);
      const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length;
      buttons[next]?.focus();
    }
  };
  const menuAction = 'w-full flex items-center gap-2.5 min-h-11 px-2.5 py-2 rounded-lg hover:bg-slate-100 hover:text-brand transition-colors text-left text-sm';
  const previewItems = notifications.slice(0, 6);
  const categoryLabel: Record<string, string> = {
    MILESTONE: 'Milestone',
    REVIEW: 'Review',
    DEVICE: 'Device',
    DEFECT: 'Defect',
    ACCOUNTABILITY: 'Accountability',
    ADAPT: 'Adapt',
  };

  return <>
    <header className="h-14 shrink-0 border-b border-border bg-card px-3 sm:px-5 flex items-center justify-between gap-2 sticky top-0 z-40">
      <div className="flex items-center gap-2 min-w-0">
        <button onClick={onToggleSidebar} className="lg:hidden flex items-center justify-center h-11 w-11 rounded-lg text-slate-600 hover:text-brand hover:bg-slate-100" aria-label={sidebarOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={sidebarOpen} aria-controls="dashboard-navigation">
          <Menu className="w-5 h-5" aria-hidden="true" />
        </button>
        <div className="flex items-center gap-2.5 min-w-0">
          <img src={ovalensLogo} alt="OvaLens logo" className="w-7 h-7 object-contain shrink-0" width={28} height={28} />
          <div className="min-w-0 flex items-baseline gap-2">
            <span className="font-semibold text-sm sm:text-base text-foreground truncate">OvaLens</span>
            <span className="text-xs text-slate-500 hidden md:inline truncate">Foundation University</span>
          </div>
        </div>
      </div>

      <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
        <div
          className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border border-border bg-slate-50 text-xs"
          role="status"
          aria-label={`Backend API: ${isApiOnline === null ? 'Checking' : isApiOnline ? 'Connected' : 'Unavailable'}`}
        >
          <span
            aria-hidden="true"
            className={`w-2 h-2 rounded-full shrink-0 ${
              isApiOnline === null ? 'bg-slate-400' : isApiOnline ? 'bg-agri-green' : 'bg-amber-600'
            }`}
          />
          <span className="hidden md:inline text-slate-600">API</span>
          <span className={`font-medium ${isApiOnline === null ? 'text-slate-600' : isApiOnline ? 'text-agri-green' : 'text-amber-700'}`}>
            {isApiOnline === null ? 'Checking' : isApiOnline ? 'Online' : 'Offline'}
          </span>
        </div>

        <div
          className="relative"
          ref={notifContainerRef}
          onKeyDown={handleNotifKeyDown}
          onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsNotifOpen(false);
          }}
        >
          <button
            ref={notifTriggerRef}
            type="button"
            onClick={() => {
              setIsDropdownOpen(false);
              setIsNotifOpen(prev => !prev);
            }}
            className={`relative flex items-center justify-center h-11 w-11 rounded-lg transition-colors ${isNotifOpen ? 'bg-slate-100 text-brand' : 'text-slate-600 hover:bg-slate-100/80 hover:text-foreground'}`}
            aria-expanded={isNotifOpen}
            aria-controls="notifications-menu"
            aria-label={unreadCount > 0 ? `Notifications (${unreadCount} unread)` : 'Notifications'}
          >
            <Bell className="w-[18px] h-[18px]" aria-hidden="true" />
            {unreadCount > 0 && (
              <span className="absolute top-1.5 right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#800000] text-white ring-2 ring-card text-xs font-semibold leading-none flex items-center justify-center tabular-nums">
                {unreadCount > 99 ? '99+' : unreadCount}
              </span>
            )}
          </button>

          {isNotifOpen && (
            <div
              id="notifications-menu"
              role="region"
              aria-label="Hatchery notifications"
              className="absolute right-0 mt-1.5 w-80 sm:w-[360px] max-w-[calc(100vw-1.5rem)] bg-card border border-border rounded-xl shadow-xl z-50 overflow-hidden"
            >
              <div className="px-3.5 py-2 border-b border-border flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <h2 className="font-semibold text-sm text-foreground">Notifications</h2>
                  <span className="text-xs text-slate-500 tabular-nums">
                    {unreadCount > 0 ? `${unreadCount} unread` : 'Caught up'}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => { void handleMarkAllRead(); }}
                  disabled={unreadCount === 0 || isMarkingAll}
                  className="text-xs font-medium text-brand hover:bg-slate-100 disabled:opacity-45 disabled:hover:bg-transparent inline-flex items-center gap-1 min-h-11 -my-2 px-2 rounded-lg shrink-0 transition-colors"
                >
                  <CheckCheck className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Mark all read</span>
                </button>
              </div>

              {notifError && (
                <p role="alert" className="px-3.5 py-2 text-xs bg-amber-50 text-amber-900 border-b border-amber-200">
                  Could not refresh notifications.
                </p>
              )}

              <div className="max-h-72 overflow-y-auto divide-y divide-border">
                {previewItems.length === 0 ? (
                  <div className="px-3.5 py-6 text-center text-xs text-slate-500">
                    All caught up — no active alerts.
                  </div>
                ) : (
                  previewItems.map(item => {
                    const Icon = item.category === 'ACCOUNTABILITY'
                      ? ShieldAlert
                      : item.category === 'DEVICE'
                        ? Cpu
                        : item.category === 'ADAPT'
                          ? Radio
                          : item.severity === 'error'
                            ? AlertOctagon
                            : item.severity === 'warning'
                              ? AlertTriangle
                              : CalendarClock;
                    const iconColor = item.severity === 'error'
                      ? 'text-red-600'
                      : item.severity === 'warning'
                        ? 'text-amber-600'
                        : 'text-brand';
                    return (
                      <button
                        key={item.notification_id}
                        type="button"
                        onClick={() => { void handleNotificationSelect(item); }}
                        className={`w-full text-left px-3.5 py-2.5 flex items-start gap-2.5 transition-colors hover:bg-slate-50 ${item.is_read ? 'opacity-75' : 'bg-maroon-50/70'}`}
                      >
                        <Icon className={`w-4 h-4 shrink-0 mt-0.5 ${iconColor}`} aria-hidden="true" />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className={`text-xs truncate ${item.is_read ? 'font-medium text-foreground' : 'font-semibold text-foreground'}`}>
                              {item.title}
                            </span>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <span className="text-xs text-slate-500 tabular-nums">{formatNotificationTime(item.created_at)}</span>
                              {!item.is_read && <span className="w-2 h-2 rounded-full bg-[#800000]" aria-label="Unread" />}
                            </div>
                          </div>
                          <p className="text-xs text-slate-600 truncate mt-0.5">
                            {categoryLabel[item.category] ?? item.category} · {item.message}
                          </p>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>

              <div className="border-t border-border bg-slate-50/70 px-3.5 py-1">
                <button
                  type="button"
                  onClick={() => {
                    setIsNotifOpen(false);
                    navigate('/notifications');
                  }}
                  className="w-full min-h-11 -my-1 flex items-center justify-between text-xs font-medium text-brand hover:underline"
                >
                  <span>
                    {notifications.length > previewItems.length
                      ? `View all ${notifications.length} notifications`
                      : 'Open notifications'}
                  </span>
                  <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="relative" ref={dropdownRef} onKeyDown={handleMenuKeyDown} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDropdownOpen(false); }}>
          <button
            ref={triggerRef}
            onClick={() => { setIsNotifOpen(false); setIsDropdownOpen(prev => !prev); }}
            className={`flex items-center gap-2 h-11 rounded-lg px-1.5 sm:px-2 transition-colors ${isDropdownOpen ? 'bg-slate-100' : 'hover:bg-slate-100/80'}`}
            aria-expanded={isDropdownOpen}
            aria-controls="account-menu"
            aria-label="Open account menu"
          >
            <span className="w-7 h-7 rounded-full bg-slate-100 text-brand border border-border flex items-center justify-center text-xs font-semibold shrink-0">{getInitials(user?.full_name)}</span>
            <span className="hidden sm:block text-sm font-medium text-foreground max-w-36 truncate">{user?.full_name || 'Hatchery staff'}</span>
            <ChevronDown className={`w-3.5 h-3.5 text-slate-500 shrink-0 ${isDropdownOpen ? 'rotate-180' : ''}`} aria-hidden="true" />
          </button>
          {isDropdownOpen && <div ref={menuRef} id="account-menu" aria-label="Account actions" className="absolute right-0 mt-1.5 w-64 max-w-[calc(100vw-1.5rem)] bg-card border border-border rounded-xl shadow-xl p-1.5 z-50">
            <div className="px-2.5 py-2 border-b border-border mb-1 flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-sm font-medium break-words leading-snug">{user?.full_name || 'Hatchery staff'}</p>
                <p className="text-xs text-slate-500 break-all mt-0.5">{user?.email || 'Email unavailable'}</p>
              </div>
              <Badge type="role" value={user?.role || 'OPERATOR'} />
            </div>
            <div className="text-slate-700">
              <button onClick={() => handleNavigate('/settings?tab=account')} className={menuAction}><User className="w-4 h-4 shrink-0" aria-hidden="true" />Profile & password</button>
              {user?.role !== 'OPERATOR' && <button onClick={() => handleNavigate('/settings?tab=facility')} className={menuAction}><Settings className="w-4 h-4 shrink-0" aria-hidden="true" />Facility settings</button>}
              {user?.role !== 'OPERATOR' && <button onClick={() => handleNavigate('/settings?tab=backups')} className={menuAction}><Database className="w-4 h-4 shrink-0" aria-hidden="true" />Database backups</button>}
              <button onClick={() => handleNavigate('/settings?tab=preferences')} className={menuAction}><SlidersHorizontal className="w-4 h-4 shrink-0" aria-hidden="true" />Display preferences</button>
            </div>
            <div className="border-t border-border mt-1 pt-1"><button onClick={() => { setIsDropdownOpen(false); setShowLogoutModal(true); }} className={`${menuAction} text-red-700 hover:bg-red-50`}><LogOut className="w-4 h-4 shrink-0" aria-hidden="true" />Sign out</button></div>
          </div>}
        </div>
      </div>
    </header>
    <LogoutModal isOpen={showLogoutModal} onClose={() => setShowLogoutModal(false)} onConfirm={logout} user={user} />
  </>;
};
