import { CloseButton } from './ui/CloseButton';
import React, { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { LayoutDashboard, Layers, ScanLine, ChartNoAxesCombined, Cpu, Bell, FileText, Users, Settings, Radio, ChevronRight } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiClient } from '../api/client';
import { Device } from '../types';
import { useDialogAccessibility } from '../hooks/useDialogAccessibility';
import { usePreferences } from '../hooks/usePreferences';
import { deviceAvailability } from '../lib/deviceStatus';

interface SidebarProps { isOpen?: boolean; onClose?: () => void; }

export const Sidebar: React.FC<SidebarProps> = ({ isOpen = false, onClose }) => {
  const { user } = useAuth();
  const { pollingInterval } = usePreferences();
  const [devices, setDevices] = useState<Device[] | null>(null);
  const [timeoutSeconds, setTimeoutSeconds] = useState(90);
  const [unavailable, setUnavailable] = useState(false);
  const [now, setNow] = useState(Date.now);
  const [mobile, setMobile] = useState(() => window.matchMedia('(max-width: 1023px)').matches);
  const dialogRef = useDialogAccessibility(isOpen && mobile, () => onClose?.(), 'Navigation');
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    const media = window.matchMedia('(max-width: 1023px)');
    const update = () => setMobile(media.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    let active = true;
    const refresh = () => {
      void apiClient.getDevices().then(data => {
        if (active) { setDevices(data); setNow(Date.now()); setUnavailable(false); }
      }).catch(() => { if (active) setUnavailable(true); });
      void apiClient.getSettings().then(cfg => {
        if (active && Number.isFinite(cfg?.device_offline_timeout_seconds)) {
          setTimeoutSeconds(cfg.device_offline_timeout_seconds);
        }
      }).catch(() => {});
    };
    refresh();
    const timer = pollingInterval > 0 ? setInterval(() => { refresh(); }, pollingInterval * 1000) : undefined;
    return () => { active = false; clearInterval(timer); };
  }, [pollingInterval]);
  const reporting = devices?.filter(device => ['ONLINE', 'SCANNING'].includes(deviceAvailability(device, now, timeoutSeconds))).length ?? 0;
  const links = [
    { to: '/', label: 'Overview', icon: LayoutDashboard },
    { to: '/batches', label: 'Incubation Batches', icon: Layers },
    { to: '/scans', label: 'Candling Scans', icon: ScanLine },
    { to: '/analytics', label: 'Analytics', icon: ChartNoAxesCombined },
    { to: '/devices', label: 'Configuration', icon: Cpu },
    { to: '/notifications', label: 'Notifications', icon: Bell },
    ...(user?.role === 'ADMIN' || user?.role === 'MANAGER' ? [{ to: '/logs', label: 'Audit Logs', icon: FileText }] : []),
    ...(user?.role === 'ADMIN' ? [{ to: '/users', label: 'Users & Access', icon: Users }] : []),
    { to: user?.role === 'OPERATOR' ? '/settings?tab=account' : '/settings', label: user?.role === 'OPERATOR' ? 'My Account' : 'Settings', icon: Settings },
  ];
  return (
    <div ref={dialogRef} className={`mobile-navigation ${isOpen ? 'is-open' : ''} lg:visible lg:relative lg:w-64 lg:shrink-0`} id="dashboard-navigation">
      {isOpen && mobile && <div className="fixed inset-0 bg-black/40" onClick={onClose} aria-hidden="true" />}
      <aside className="hatchery-sidebar relative w-64 h-full flex flex-col">
        <div className="lg:hidden sidebar-mobile-header flex items-center justify-between px-4 py-3"><span className="font-semibold text-sm">Navigation</span><CloseButton onClick={onClose} aria-label="Close navigation" /></div>
        <div className="sidebar-identity">Hatchery Operations</div>
        <nav aria-label="Main navigation" className="sidebar-nav px-3 py-2 flex flex-col justify-evenly gap-1 flex-1 min-h-0 overflow-y-auto">
          {links.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={onClose} className="nav-link"><Icon className="w-[18px] h-[18px] shrink-0" strokeWidth={1.85} aria-hidden="true" /><span className="truncate">{label}</span></NavLink>)}
        </nav>
        <div className="sidebar-connections px-3.5 py-3.5 space-y-2 shrink-0">
          <NavLink
            to="/devices"
            onClick={onClose}
            className="sidebar-connection-link action-link w-full flex items-center gap-2 px-2 py-1.5 -mx-2 rounded-lg text-[13px] font-semibold text-white hover:bg-white/10 transition-colors"
          >
            <Radio className="w-[17px] h-[17px] shrink-0 text-[#f9e3df]" strokeWidth={2} aria-hidden="true" />
            <span className="truncate">Edge App Connections</span>
            <ChevronRight className="w-4 h-4 ml-auto shrink-0 opacity-80" aria-hidden="true" />
          </NavLink>
          <div className="space-y-1 pl-0.5">
            <p className="sidebar-status text-[12.5px] font-medium flex items-center gap-2 text-[#fff5f2]" role="status">
              <span
                aria-hidden="true"
                className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                  unavailable ? 'bg-amber-300 ring-2 ring-amber-300/30' : reporting > 0 ? 'bg-emerald-400 ring-2 ring-emerald-400/30' : 'bg-white/40'
                }`}
              />
              <span>{unavailable ? 'Edge status unavailable' : devices === null ? 'Checking edge apps…' : devices.length === 0 ? 'No edge apps registered' : `${reporting} of ${devices.length} edge apps online`}</span>
            </p>
            <p className="sidebar-note text-[11px] leading-snug text-[#f2c9c4] pl-[18px]">
              {pollingInterval > 0 ? `Polls every ${pollingInterval}s · ${timeoutSeconds}s timeout` : `Auto-refresh off · ${timeoutSeconds}s timeout`}
            </p>
          </div>
        </div>
      </aside>
    </div>
  );
};
