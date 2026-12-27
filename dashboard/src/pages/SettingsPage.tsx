import { readPreferences, savePreferences } from '../hooks/usePreferences';
import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Building,
  Save,
  CheckCircle2,
  AlertTriangle,
  User as UserIcon,
  Key,
  HardDrive,
  Download,
  Sliders,
  Database,
  RefreshCw,
  Eye,
  EyeOff,
  Sun,
  Moon,
  Clock,
  Layers,
  RotateCcw,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import { ConfirmationModal } from '../components/ui/ConfirmationModal';
import { Badge } from '../components/Badge';

type SettingsTab = 'facility' | 'account' | 'backups' | 'preferences';

interface BackupArchive {
  filename: string;
  file_size_kb: number;
  created_at: string;
}

export const SettingsPage: React.FC = () => {
  const { user, updateUser } = useAuth();
  const canManage = user?.role === 'ADMIN' || user?.role === 'MANAGER';
  const isAdmin = user?.role === 'ADMIN';
  const [saveError, setSaveError] = useState<string | null>(null);
  const [backupError, setBackupError] = useState<string | null>(null);
  const [backupListError, setBackupListError] = useState<string | null>(null);
  const [hasLoadedBackups, setHasLoadedBackups] = useState(false);
  const [downloadingBackup, setDownloadingBackup] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [failedDownload, setFailedDownload] = useState<string | null>(null);
  const [theme, setTheme] = useState<'light' | 'dark'>(() => readPreferences().theme);
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('tab') as SettingsTab | null;

  const [activeTab, setActiveTab] = useState<SettingsTab>(() => {
    if (tabParam && (canManage || ['account', 'preferences'].includes(tabParam)) && ['facility', 'account', 'backups', 'preferences'].includes(tabParam)) {
      return tabParam;
    }
    return canManage ? 'facility' : 'account';
  });

  useEffect(() => {
    if (tabParam && (canManage || ['account', 'preferences'].includes(tabParam)) && ['facility', 'account', 'backups', 'preferences'].includes(tabParam)) {
      setActiveTab(tabParam);
    }
    if (!canManage && (activeTab === 'facility' || activeTab === 'backups')) {
      setActiveTab('account');
    }
  }, [tabParam, canManage, activeTab]);

  const handleTabChange = (tab: SettingsTab) => {
    setActiveTab(tab);
    setSearchParams({ tab });
  };

  // --- Facility Settings State ---
  const [facilityName, setFacilityName] = useState('Foundation University Automated Hatchery');
  const [institution, setInstitution] = useState('Foundation University - Dumaguete City');
  const [confidenceThreshold, setConfidenceThreshold] = useState(0.85);
  const [penoyPrice, setPenoyPrice] = useState(14.00);
  const [ducklingPrice, setDucklingPrice] = useState(40.00);
  const [kwhRate, setKwhRate] = useState(12.50);
  const [kwhSavedPerEgg, setKwhSavedPerEgg] = useState(0.20);
  const [deviceOfflineTimeoutSeconds, setDeviceOfflineTimeoutSeconds] = useState(90);
  const [lowFertilityAlertThreshold, setLowFertilityAlertThreshold] = useState(60.0);
  const [highReviewRateAlertThreshold, setHighReviewRateAlertThreshold] = useState(20.0);
  const [overdueGraceDays, setOverdueGraceDays] = useState(1);

  const [originalFacility, setOriginalFacility] = useState<any>(null);
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isError, setIsError] = useState<boolean>(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  // --- Account & Profile State ---
  const [fullName, setFullName] = useState(user?.full_name || '');
  const [isSavingProfile, setIsSavingProfile] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  // Password Change State
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [isChangingPassword, setIsChangingPassword] = useState(false);
  const [passwordSuccess, setPasswordSuccess] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  // --- Backups State ---
  const [backups, setBackups] = useState<BackupArchive[]>([]);
  const [isLoadingBackups, setIsLoadingBackups] = useState(false);
  const [isCreatingBackup, setIsCreatingBackup] = useState(false);
  const [backupSuccess, setBackupSuccess] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<string | null>(null);
  const [isRestoringBackup, setIsRestoringBackup] = useState(false);
  const [restoreMessage, setRestoreMessage] = useState<string | null>(null);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  // --- Preferences State ---
  const [pollingInterval, setPollingInterval] = useState<number>(() => {
    return readPreferences().pollingInterval;
  });
  const [tableDensity, setTableDensity] = useState<'compact' | 'comfortable'>(() => {
    return (localStorage.getItem('ovalens_table_density') as 'compact' | 'comfortable') || 'comfortable';
  });
  const [defaultPageSize, setDefaultPageSize] = useState<10 | 20 | 50>(() => readPreferences().defaultPageSize);
  const [prefSaved, setPrefSaved] = useState(false);

  useEffect(() => {
    if (user?.full_name) {
      setFullName(user.full_name);
    }
  }, [user]);

  const fetchSettings = async () => {
    setIsLoading(true);
    setIsError(false);
    try {
      const data = await apiClient.getSettings();
      if (!data || typeof data !== 'object') throw new Error('Invalid settings response');
      if (data) {
        if (data.facility_name) setFacilityName(data.facility_name);
        if (data.institution) setInstitution(data.institution);
        if (data.confidence_threshold !== undefined) setConfidenceThreshold(data.confidence_threshold);
        if (data.penoy_unit_price_php !== undefined) setPenoyPrice(data.penoy_unit_price_php);
        else if (data.penoy_unit_price !== undefined) setPenoyPrice(data.penoy_unit_price);
        if (data.duckling_unit_price_php !== undefined) setDucklingPrice(data.duckling_unit_price_php);
        else if (data.duckling_unit_price !== undefined) setDucklingPrice(data.duckling_unit_price);
        if (data.electricity_kwh_rate_php !== undefined) setKwhRate(data.electricity_kwh_rate_php);
        else if ((data as any).kwh_rate_php !== undefined) setKwhRate((data as any).kwh_rate_php);
        if (data.kwh_saved_per_culled_egg !== undefined) setKwhSavedPerEgg(data.kwh_saved_per_culled_egg);
        if (data.device_offline_timeout_seconds !== undefined) setDeviceOfflineTimeoutSeconds(data.device_offline_timeout_seconds);
        if (data.low_fertility_alert_threshold !== undefined) setLowFertilityAlertThreshold(data.low_fertility_alert_threshold);
        if (data.high_review_rate_alert_threshold !== undefined) setHighReviewRateAlertThreshold(data.high_review_rate_alert_threshold);
        if (data.overdue_grace_days !== undefined) setOverdueGraceDays(data.overdue_grace_days);

        setOriginalFacility({
          facility_name: data.facility_name || 'Foundation University Automated Hatchery',
          institution: data.institution || 'Foundation University - Dumaguete City',
          confidence_threshold: data.confidence_threshold ?? 0.85,
          penoy_unit_price_php: data.penoy_unit_price_php ?? (data as any).penoy_unit_price ?? 14.00,
          duckling_unit_price_php: data.duckling_unit_price_php ?? (data as any).duckling_unit_price ?? 40.00,
          electricity_kwh_rate_php: data.electricity_kwh_rate_php ?? (data as any).kwh_rate_php ?? 12.50,
          kwh_saved_per_culled_egg: data.kwh_saved_per_culled_egg ?? 0.20,
          device_offline_timeout_seconds: data.device_offline_timeout_seconds ?? 90,
          low_fertility_alert_threshold: data.low_fertility_alert_threshold ?? 60.0,
          high_review_rate_alert_threshold: data.high_review_rate_alert_threshold ?? 20.0,
          overdue_grace_days: data.overdue_grace_days ?? 1,
        });
      }
    } catch (err) {
      console.error('Failed to load settings:', err);
      setIsError(true);
    } finally {
      setIsLoading(false);
    }
  };

  const fetchBackupsList = async () => {
    setIsLoadingBackups(true);
    setBackupListError(null);
    try {
      const data = await apiClient.getBackups();
      if (!Array.isArray(data)) throw new Error('Invalid backup catalog response');
      setBackups(data);
      setHasLoadedBackups(true);
    } catch {
      setBackupListError(hasLoadedBackups
        ? 'Backup records could not be refreshed. Previously loaded archives are shown and may be out of date.'
        : 'Backup records could not be loaded. Retry to check the available archives.');
    } finally {
      setIsLoadingBackups(false);
    }
  };

  const handleDownloadBackup = async (filename: string) => {
    if (downloadingBackup) return;
    setDownloadingBackup(filename);
    setDownloadError(null);
    setFailedDownload(null);
    try {
      const blob = await apiClient.downloadBackup(filename);
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      try {
        link.click();
      } finally {
        link.remove();
        // Keep the URL alive until the browser has started the download.
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      }
    } catch {
      setDownloadError(`The archive ${filename} could not be downloaded. Retry the download.`);
      setFailedDownload(filename);
    } finally {
      setDownloadingBackup(null);
    }
  };

  useEffect(() => {
    if (canManage) fetchSettings();
    else setIsLoading(false);
  }, [canManage]);

  useEffect(() => {
    if (canManage && activeTab === 'backups') {
      fetchBackupsList();
    }
  }, [activeTab, canManage]);

  const calculateDiffs = () => {
    if (!originalFacility) return [];
    const diffs = [];
    if (originalFacility.penoy_unit_price_php !== penoyPrice) {
      diffs.push({ label: 'Penoy Selling Price', oldValue: `₱${Number(originalFacility.penoy_unit_price_php).toFixed(2)}`, newValue: `₱${Number(penoyPrice).toFixed(2)}` });
    }
    if (originalFacility.duckling_unit_price_php !== ducklingPrice) {
      diffs.push({ label: 'Duckling Selling Price', oldValue: `₱${Number(originalFacility.duckling_unit_price_php).toFixed(2)}`, newValue: `₱${Number(ducklingPrice).toFixed(2)}` });
    }
    if (originalFacility.electricity_kwh_rate_php !== kwhRate) {
      diffs.push({ label: 'Electricity Rate', oldValue: `₱${Number(originalFacility.electricity_kwh_rate_php).toFixed(2)}/kWh`, newValue: `₱${Number(kwhRate).toFixed(2)}/kWh` });
    }
    if (originalFacility.kwh_saved_per_culled_egg !== kwhSavedPerEgg) {
      diffs.push({ label: 'Energy Saved per Egg', oldValue: `${Number(originalFacility.kwh_saved_per_culled_egg).toFixed(2)} kWh`, newValue: `${Number(kwhSavedPerEgg).toFixed(2)} kWh` });
    }
    if (originalFacility.confidence_threshold !== confidenceThreshold) {
      diffs.push({ label: 'AI Confidence Threshold', oldValue: `${Number(originalFacility.confidence_threshold * 100).toFixed(0)}%`, newValue: `${Number(confidenceThreshold * 100).toFixed(0)}%` });
    }
    if (originalFacility.facility_name !== facilityName) {
      diffs.push({ label: 'Facility Name', oldValue: originalFacility.facility_name, newValue: facilityName });
    }
    if (originalFacility.institution !== institution) {
      diffs.push({ label: 'Institution Affiliation', oldValue: originalFacility.institution, newValue: institution });
    }
    if (originalFacility.device_offline_timeout_seconds !== deviceOfflineTimeoutSeconds) {
      diffs.push({ label: 'Device Offline Timeout', oldValue: `${originalFacility.device_offline_timeout_seconds}s`, newValue: `${deviceOfflineTimeoutSeconds}s` });
    }
    if (originalFacility.low_fertility_alert_threshold !== lowFertilityAlertThreshold) {
      diffs.push({ label: 'Low Fertility Alert Threshold', oldValue: `${originalFacility.low_fertility_alert_threshold}%`, newValue: `${lowFertilityAlertThreshold}%` });
    }
    if (originalFacility.high_review_rate_alert_threshold !== highReviewRateAlertThreshold) {
      diffs.push({ label: 'High Review Rate Alert Threshold', oldValue: `${originalFacility.high_review_rate_alert_threshold}%`, newValue: `${highReviewRateAlertThreshold}%` });
    }
    if (originalFacility.overdue_grace_days !== overdueGraceDays) {
      diffs.push({ label: 'Overdue Task Grace Days', oldValue: `${originalFacility.overdue_grace_days}d`, newValue: `${overdueGraceDays}d` });
    }
    return diffs;
  };

  const handleExecuteSaveFacility = async () => {
    setIsSaving(true);
    setSaveError(null);
    setSaveSuccess(false);
    try {
      await apiClient.updateSettings({
        facility_name: facilityName,
        institution,
        confidence_threshold: confidenceThreshold,
        penoy_unit_price_php: penoyPrice,
        duckling_unit_price_php: ducklingPrice,
        electricity_kwh_rate_php: kwhRate,
        kwh_saved_per_culled_egg: kwhSavedPerEgg,
        device_offline_timeout_seconds: deviceOfflineTimeoutSeconds,
        low_fertility_alert_threshold: lowFertilityAlertThreshold,
        high_review_rate_alert_threshold: highReviewRateAlertThreshold,
        overdue_grace_days: overdueGraceDays,
      });
      setOriginalFacility({
        facility_name: facilityName,
        institution,
        confidence_threshold: confidenceThreshold,
        penoy_unit_price_php: penoyPrice,
        duckling_unit_price_php: ducklingPrice,
        electricity_kwh_rate_php: kwhRate,
        kwh_saved_per_culled_egg: kwhSavedPerEgg,
        device_offline_timeout_seconds: deviceOfflineTimeoutSeconds,
        low_fertility_alert_threshold: lowFertilityAlertThreshold,
        high_review_rate_alert_threshold: highReviewRateAlertThreshold,
        overdue_grace_days: overdueGraceDays,
      });
      setIsConfirmOpen(false);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3500);
    } catch (err) {
      setSaveError('Settings could not be saved. Your edits are retained. Try saving again.');
      setIsConfirmOpen(false);
    } finally {
      setIsSaving(false);
    }
  };

  const handleUpdateProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fullName.trim()) {
      setProfileError('Full name cannot be empty.');
      return;
    }
    setIsSavingProfile(true);
    setProfileError(null);
    try {
      const updated = await apiClient.updateMyProfile(fullName.trim());
      updateUser(updated);
      setProfileSuccess(true);
      setTimeout(() => setProfileSuccess(false), 3500);
    } catch (err: any) {
      setProfileError(err?.response?.data?.detail || 'Failed to update profile name.');
    } finally {
      setIsSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPasswordError(null);

    if (!currentPassword) {
      setPasswordError('Please enter your current password.');
      return;
    }
    if (newPassword.length < 6) {
      setPasswordError('New password must be at least 6 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError('New passwords do not match.');
      return;
    }

    setIsChangingPassword(true);
    try {
      await apiClient.changeMyPassword(currentPassword, newPassword);
      setPasswordSuccess(true);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setTimeout(() => setPasswordSuccess(false), 4000);
    } catch (err: any) {
      setPasswordError(err?.response?.data?.detail || 'Password update failed. Verify your current password.');
    } finally {
      setIsChangingPassword(false);
    }
  };

  const handleCreateBackup = async () => {
    setIsCreatingBackup(true);
    setBackupError(null);
    try {
      await apiClient.createBackup();
      setBackupSuccess(true);
      await fetchBackupsList();
      setTimeout(() => setBackupSuccess(false), 4000);
    } catch (err) {
      setBackupError('The backup could not be created. Try again.');
    } finally {
      setIsCreatingBackup(false);
    }
  };

  const handleConfirmRestoreBackup = async () => {
    if (!restoreTarget) return;
    setIsRestoringBackup(true);
    setRestoreError(null);
    setRestoreMessage(null);
    try {
      const res = await apiClient.restoreBackup(restoreTarget);
      const summary = Object.entries(res.restored_counts || {})
        .filter(([, count]) => count > 0)
        .map(([table, count]) => `${table}: ${count}`)
        .join(', ');
      setRestoreMessage(
        summary
          ? `Restored snapshot ${restoreTarget} (${summary}).`
          : `Checked snapshot ${restoreTarget} — all archived records are already present.`
      );
      setRestoreTarget(null);
      await fetchSettings();
    } catch (err: any) {
      setRestoreError(err?.response?.data?.detail || `Could not restore snapshot ${restoreTarget}.`);
      setRestoreTarget(null);
    } finally {
      setIsRestoringBackup(false);
    }
  };

  const handleSavePreferences = (e: React.FormEvent) => {
    e.preventDefault();
    savePreferences({ pollingInterval, tableDensity, theme, defaultPageSize });
    setPrefSaved(true);
    setTimeout(() => setPrefSaved(false), 3000);
  };

  return (
    <div className="space-y-6 min-w-0 pb-8">
      {/* Page Header */}
      <div className="page-header">
        <div>
          <h1>Settings &amp; System Preferences</h1>
          <p className="page-description">
            Manage institutional constants, your user credentials, database backup archives, and UI alerts.
          </p>
        </div>
      </div>

      {/* Tabs Navigation */}
      <div className="page-actions border-b border-border pb-3 flex flex-wrap gap-2" role="group" aria-label="Settings sections">
        {canManage && (
          <button
            type="button"
            aria-pressed={activeTab === 'facility'}
            onClick={() => handleTabChange('facility')}
            className={activeTab === 'facility' ? 'primary-action shadow-xs' : 'secondary-action'}
          >
            <Building aria-hidden="true" className="w-4 h-4" />
            <span>Facility &amp; Economics</span>
          </button>
        )}

        <button
          type="button"
          aria-pressed={activeTab === 'account'}
          onClick={() => handleTabChange('account')}
          className={activeTab === 'account' ? 'primary-action shadow-xs' : 'secondary-action'}
        >
          <UserIcon aria-hidden="true" className="w-4 h-4" />
          <span>My Profile &amp; Password</span>
        </button>

        {canManage && (
          <button
            type="button"
            aria-pressed={activeTab === 'backups'}
            onClick={() => handleTabChange('backups')}
            className={activeTab === 'backups' ? 'primary-action shadow-xs' : 'secondary-action'}
          >
            <HardDrive aria-hidden="true" className="w-4 h-4" />
            <span>Database Backups</span>
          </button>
        )}

        <button
          type="button"
          aria-pressed={activeTab === 'preferences'}
          onClick={() => handleTabChange('preferences')}
          className={activeTab === 'preferences' ? 'primary-action shadow-xs' : 'secondary-action'}
        >
          <Sliders aria-hidden="true" className="w-4 h-4" />
          <span>Display preferences</span>
        </button>
      </div>

      {/* ========================================================================= */}
      {/* TAB 1: FACILITY & ECONOMICS                                               */}
      {/* ========================================================================= */}
      {canManage && activeTab === 'facility' && isError && !originalFacility && (
        <DataUnavailableState
          title="Settings Service Offline"
          description="Unable to load persistent facility settings. Account and display preferences remain available in the sections above."
          onRetry={fetchSettings}
          isRetrying={isLoading}
        />
      )}
      {canManage && activeTab === 'facility' && isLoading && !originalFacility && (
        <div role="status" aria-busy="true" className="fu-card p-5 sm:p-6 space-y-4">
          <p className="text-slate-600">Loading facility settings…</p>
          <div aria-hidden="true" className="h-24 bg-slate-100 rounded animate-pulse" />
        </div>
      )}
      {canManage && activeTab === 'facility' && isError && originalFacility && (
        <div role="alert" className="feedback-warning space-y-3">
          <p>Facility settings could not be refreshed. Previously loaded values and your edits are retained and may be out of date.</p>
          <button type="button" onClick={() => { void fetchSettings(); }} disabled={isLoading} className="secondary-action">
            <RefreshCw aria-hidden="true" />
            Retry
          </button>
        </div>
      )}
      {canManage && activeTab === 'facility' && isLoading && originalFacility && (
        <p role="status" className="text-slate-600">Refreshing facility settings…</p>
      )}

      {canManage && activeTab === 'facility' && originalFacility && (
        <form onSubmit={(e) => { e.preventDefault(); setIsConfirmOpen(true); }} className="space-y-6">
          {saveError && <p role="alert" className="p-4 bg-red-50 text-red-800 border border-red-300 rounded-xl">{saveError}</p>}
          {saveSuccess && (
            <div role="status" className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg flex items-center gap-2.5 text-emerald-800 text-sm font-medium">
              <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Facility settings successfully saved to PostgreSQL database!</span>
            </div>
          )}

          <section aria-labelledby="facility-profile-heading" className="fu-card p-5 sm:p-6">
            <header className="mb-5 space-y-1 border-b border-border pb-4">
              <h2 id="facility-profile-heading" className="section-heading">Institution &amp; Facility Profile</h2>
              <p className="max-w-prose text-sm text-muted-foreground">Primary hatchery identification printed on session records and official certificates.</p>
            </header>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-5">
              <div>
                <label htmlFor="settingspage-field-1" className="mb-1.5 block text-sm font-medium text-foreground">
                  Facility name
                </label>
                <input
                  id="settingspage-field-1"
                  type="text"
                  value={facilityName}
                  onChange={(e) => setFacilityName(e.target.value)}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium placeholder:text-muted-foreground/60 hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
              </div>
              <div>
                <label htmlFor="settingspage-field-2" className="mb-1.5 block text-sm font-medium text-foreground">
                  Institution name
                </label>
                <input
                  id="settingspage-field-2"
                  type="text"
                  value={institution}
                  onChange={(e) => setInstitution(e.target.value)}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium placeholder:text-muted-foreground/60 hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
              </div>
            </div>
          </section>

          <section aria-labelledby="facility-economics-heading" className="fu-card p-5 sm:p-6">
            <header className="mb-5 space-y-1 border-b border-border pb-4">
              <h2 id="facility-economics-heading" className="section-heading">Economic Valuation &amp; Utility Tariffs</h2>
              <p className="max-w-prose text-sm text-muted-foreground">Prices for Penoy and ducklings, plus inputs for estimating incubator energy savings.</p>
            </header>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,13rem),1fr))] gap-5">
              <div className="space-y-1.5">
                <label htmlFor="settingspage-day-10-penoy-unit-price" className="block text-sm font-medium text-foreground">
                  Day-10 Penoy unit price
                </label>
                <div className="relative">
                  <div aria-hidden="true" className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-muted-foreground font-semibold text-sm">
                    ₱
                  </div>
                  <input
                    id="settingspage-day-10-penoy-unit-price"
                    type="number"
                    step="0.50"
                    min="0"
                    value={penoyPrice}
                    onChange={(e) => setPenoyPrice(Number(e.target.value))}
                    className="w-full min-h-11 pl-9 pr-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                    required
                  />
                </div>
                <p className="text-xs text-muted-foreground">Culled Day 10 salvage market value.</p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="settingspage-day-28-duckling-selling-price" className="block text-sm font-medium text-foreground">
                  Day-28 duckling selling price
                </label>
                <div className="relative">
                  <div aria-hidden="true" className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-muted-foreground font-semibold text-sm">
                    ₱
                  </div>
                  <input
                    id="settingspage-day-28-duckling-selling-price"
                    type="number"
                    step="1.00"
                    min="0"
                    value={ducklingPrice}
                    onChange={(e) => setDucklingPrice(Number(e.target.value))}
                    className="w-full min-h-11 pl-9 pr-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                    required
                  />
                </div>
                <p className="text-xs text-muted-foreground">Hatched Day 28 duckling selling price.</p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="settingspage-electricity-tariff-rate-kwh" className="block text-sm font-medium text-foreground">
                  Electricity tariff rate
                </label>
                <div className="relative">
                  <div aria-hidden="true" className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-muted-foreground font-semibold text-sm">
                    ₱
                  </div>
                  <input
                    id="settingspage-electricity-tariff-rate-kwh"
                    type="number"
                    step="0.10"
                    min="0"
                    value={kwhRate}
                    onChange={(e) => setKwhRate(Number(e.target.value))}
                    className="w-full min-h-11 pl-9 pr-14 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                    required
                  />
                  <div aria-hidden="true" className="absolute inset-y-0 right-0 pr-3.5 flex items-center pointer-events-none text-xs text-muted-foreground font-medium">
                    /kWh
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">Institutional utility tariff per kWh.</p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="settingspage-kwh-saved-per-culled-egg" className="block text-sm font-medium text-foreground">
                  Energy saved per egg
                </label>
                <div className="relative">
                  <input
                    id="settingspage-kwh-saved-per-culled-egg"
                    type="number"
                    step="0.01"
                    min="0"
                    value={kwhSavedPerEgg}
                    onChange={(e) => setKwhSavedPerEgg(Number(e.target.value))}
                    className="w-full min-h-11 pl-3.5 pr-16 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                    required
                  />
                  <div aria-hidden="true" className="absolute inset-y-0 right-0 pr-3.5 flex items-center pointer-events-none text-xs text-muted-foreground font-medium">
                    kWh/egg
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">Energy avoided by culling Day 10 Penoy.</p>
              </div>
            </div>
          </section>

          <section aria-labelledby="facility-sorter-heading" className="fu-card p-5 sm:p-6">
            <header className="mb-5 space-y-1 border-b border-border pb-4">
              <h2 id="facility-sorter-heading" className="section-heading">AI Vision Baseline Parameters</h2>
              <p className="max-w-prose text-sm text-muted-foreground">Facility-wide minimum confidence cutoff. Station-specific stepper timing and servo angles are calibrated per sorter in Device configuration.</p>
            </header>
            <div className="max-w-md">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label htmlFor="settingspage-yolov8-confidence-threshold" className="text-sm font-medium text-foreground">
                    YOLOv8 confidence cutoff
                  </label>
                  <span aria-hidden="true" className="text-sm font-semibold tabular-nums text-foreground">
                    {(confidenceThreshold * 100).toFixed(0)}%
                  </span>
                </div>
                <input
                  id="settingspage-yolov8-confidence-threshold"
                  type="range"
                  min="0.70"
                  max="0.99"
                  step="0.01"
                  value={confidenceThreshold}
                  onChange={(e) => setConfidenceThreshold(Number(e.target.value))}
                  aria-valuetext={`${(confidenceThreshold * 100).toFixed(0)}%`}
                  className="block h-11 w-full cursor-pointer accent-brand"
                />
                <div className="flex flex-wrap justify-between gap-x-2 gap-y-1 text-xs tabular-nums text-muted-foreground">
                  <span>70% (Min)</span>
                  <span>85% (Standard)</span>
                  <span>99% (Max)</span>
                </div>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  Scans below this score trigger <strong className="font-semibold text-foreground">Manual Review</strong> diverter routing.
                </p>
              </div>
            </div>
          </section>

          <section aria-labelledby="facility-status-thresholds-heading" className="fu-card p-5 sm:p-6">
            <header className="mb-5 space-y-1 border-b border-border pb-4">
              <h2 id="facility-status-thresholds-heading" className="section-heading">Status &amp; Alert Thresholds</h2>
              <p className="max-w-prose text-sm text-muted-foreground">Control device offline timing, unusual defect triggers, and overdue accountability reminders.</p>
            </header>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,13rem),1fr))] gap-5">
              <div className="space-y-1.5">
                <label htmlFor="settings-device-offline-timeout" className="block text-sm font-medium text-foreground">
                  Device offline timeout (sec)
                </label>
                <input
                  id="settings-device-offline-timeout"
                  type="number"
                  min={15}
                  max={3600}
                  step={5}
                  value={deviceOfflineTimeoutSeconds}
                  onChange={(e) => setDeviceOfflineTimeoutSeconds(Number(e.target.value))}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
                <p className="text-xs text-muted-foreground">Marks station Offline when heartbeat stalls (15–3600s).</p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="settings-low-fertility-threshold" className="block text-sm font-medium text-foreground">
                  Low fertility alert (%)
                </label>
                <input
                  id="settings-low-fertility-threshold"
                  type="number"
                  min={0}
                  max={100}
                  step={1}
                  value={lowFertilityAlertThreshold}
                  onChange={(e) => setLowFertilityAlertThreshold(Number(e.target.value))}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
                <p className="text-xs text-muted-foreground">Flags batch defect alert when Day 10 fertility falls below cutoff.</p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="settings-high-review-threshold" className="block text-sm font-medium text-foreground">
                  High manual review alert (%)
                </label>
                <input
                  id="settings-high-review-threshold"
                  type="number"
                  min={1}
                  max={100}
                  step={1}
                  value={highReviewRateAlertThreshold}
                  onChange={(e) => setHighReviewRateAlertThreshold(Number(e.target.value))}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
                <p className="text-xs text-muted-foreground">Flags lighting/camera review alerts above this Manual Review share.</p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="settings-overdue-grace-days" className="block text-sm font-medium text-foreground">
                  Overdue grace window (days)
                </label>
                <input
                  id="settings-overdue-grace-days"
                  type="number"
                  min={0}
                  max={14}
                  step={1}
                  value={overdueGraceDays}
                  onChange={(e) => setOverdueGraceDays(Number(e.target.value))}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium tabular-nums hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
                <p className="text-xs text-muted-foreground">Escalates unstarted Day 10/28 batches into Accountability alerts.</p>
              </div>
            </div>
          </section>

          {/* Action Footer */}
          <div className="fu-card p-5 sm:p-6 flex flex-wrap items-center justify-between gap-4 border border-border shadow-xs">
            <div className="flex items-center gap-2.5 text-xs text-muted-foreground">
              {calculateDiffs().length > 0 ? (
                <>
                  <span className="w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse" aria-hidden="true" />
                  <span className="font-medium text-foreground">
                    {calculateDiffs().length} unsaved parameter {calculateDiffs().length === 1 ? 'change' : 'changes'} pending
                  </span>
                </>
              ) : (
                <>
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" aria-hidden="true" />
                  <span>All facility constants synchronized with database</span>
                </>
              )}
            </div>

            <div className="page-actions">
              <button
                type="button"
                onClick={fetchSettings}
                disabled={isLoading || isSaving}
                className="secondary-action"
              >
                <RefreshCw aria-hidden="true" />
                Reset to Saved
              </button>
              <button
                type="submit"
                disabled={isSaving || isLoading}
                className="primary-action"
              >
                <Save aria-hidden="true" className="w-4 h-4" />
                <span>{isSaving ? 'Saving Changes...' : 'Save Facility Constants'}</span>
              </button>
            </div>
          </div>
        </form>
      )}

      {/* ========================================================================= */}
      {/* TAB 2: MY PROFILE & PASSWORD                                              */}
      {/* ========================================================================= */}
      {activeTab === 'account' && (
        <div className="space-y-6">
          {/* Account Details Card */}
          <div className="fu-card p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-4 pb-5 border-b border-border mb-5">
              <div className="flex items-center gap-3.5 min-w-0">
                <div aria-hidden="true" className="shrink-0 w-12 h-12 rounded-xl bg-brand/10 border border-brand/20 flex items-center justify-center text-brand font-bold text-lg shadow-xs">
                  {user?.full_name?.charAt(0).toUpperCase() || 'U'}
                </div>
                <div className="min-w-0">
                  <h2 className="text-lg font-semibold text-foreground [overflow-wrap:anywhere]">{user?.full_name}</h2>
                  <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">{user?.email}</p>
                </div>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                <Badge type="role" value={user?.role || 'OPERATOR'} />
                <Badge value={user?.is_active ? 'ACTIVE' : 'INACTIVE'} />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
              <div className="bg-muted/40 p-3.5 rounded-lg border border-border">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground block mb-1">Account ID</span>
                <span className="font-mono text-sm text-foreground break-all">{user?.user_id}</span>
              </div>
              <div className="bg-muted/40 p-3.5 rounded-lg border border-border">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground block mb-1">Registration Date</span>
                <span className="text-sm text-foreground font-medium">
                  {user?.created_at ? new Date(user.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' }) : 'Official Hatchery Account'}
                </span>
              </div>
            </div>
          </div>

          {/* Edit Profile Name Form */}
          <div className="fu-card p-5 sm:p-6">
            <div className="flex items-start justify-between gap-4 pb-4 mb-5 border-b border-border">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-lg bg-brand/10 border border-brand/20 flex items-center justify-center text-brand shrink-0">
                  <UserIcon aria-hidden="true" className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="section-heading text-base font-semibold text-foreground">Edit Profile Information</h2>
                  <p className="text-xs text-muted-foreground mt-0.5">Update your display name as it appears across hatchery logs and exported certificates.</p>
                </div>
              </div>
            </div>

            {profileSuccess && (
              <div role="status" className="mb-4 p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg flex items-center gap-2.5 text-emerald-800 text-sm font-medium">
                <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Profile name updated successfully!</span>
              </div>
            )}

            {profileError && (
              <div role="alert" className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg flex items-center gap-2.5 text-red-800 text-sm font-medium">
                <AlertTriangle aria-hidden="true" className="w-4 h-4 text-red-600 shrink-0" />
                <span>{profileError}</span>
              </div>
            )}

            <form onSubmit={handleUpdateProfile} className="space-y-4">
              <div>
                <label htmlFor="settingspage-field-5" className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                  Display Name / Research Title
                </label>
                <input
                  id="settingspage-field-5"
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Engr. Ryle Gabotero (Lead Researcher)"
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium placeholder:text-muted-foreground/60 hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  required
                />
                <p className="text-xs text-muted-foreground mt-1.5">This name will appear on candling session records and official PDF certificates.</p>
              </div>

              <div className="page-actions justify-end">
                <button
                  type="submit"
                  disabled={isSavingProfile || fullName === user?.full_name}
                  className="primary-action"
                >
                  <Save aria-hidden="true" className="w-3.5 h-3.5" />
                  <span>{isSavingProfile ? 'Saving...' : 'Update Name'}</span>
                </button>
              </div>
            </form>
          </div>

          {/* Change Password Form */}
          <div className="fu-card p-5 sm:p-6">
            <div className="flex items-start justify-between gap-4 pb-4 mb-5 border-b border-border">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-lg bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-700 shrink-0">
                  <Key aria-hidden="true" className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="section-heading text-base font-semibold text-foreground">Change Account Password</h2>
                  <p className="text-xs text-muted-foreground mt-0.5">Ensure your new password contains at least 6 characters.</p>
                </div>
              </div>
            </div>

            {passwordSuccess && (
              <div role="status" className="mb-4 p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg flex items-center gap-2.5 text-emerald-800 text-sm font-medium">
                <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Password changed successfully! Keep your new credentials secure.</span>
              </div>
            )}

            {passwordError && (
              <div role="alert" className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg flex items-center gap-2.5 text-red-800 text-sm font-medium">
                <AlertTriangle aria-hidden="true" className="w-4 h-4 text-red-600 shrink-0" />
                <span>{passwordError}</span>
              </div>
            )}

            <form onSubmit={handleChangePassword} className="space-y-4 max-w-lg">
              <div>
                <label htmlFor="settingspage-field-6" className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                  Current Password
                </label>
                <div className="relative">
                  <input
                    id="settingspage-field-6"
                    type={showCurrentPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="w-full min-h-11 px-3.5 py-2.5 pr-12 text-sm bg-card border border-border rounded-lg text-foreground font-medium placeholder:text-muted-foreground/60 hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                    placeholder="Enter current password"
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowCurrentPassword(!showCurrentPassword)}
                    aria-label={showCurrentPassword ? 'Hide current password' : 'Show current password'}
                    aria-pressed={showCurrentPassword}
                    className="absolute right-0 top-1/2 -translate-y-1/2 min-h-11 w-11 flex items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 hover:text-foreground"
                  >
                    {showCurrentPassword ? <EyeOff aria-hidden="true" className="w-4 h-4" /> : <Eye aria-hidden="true" className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label htmlFor="settingspage-field-7" className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                  New Password
                </label>
                <div className="relative">
                  <input
                    id="settingspage-field-7"
                    type={showNewPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="w-full min-h-11 px-3.5 py-2.5 pr-12 text-sm bg-card border border-border rounded-lg text-foreground font-medium placeholder:text-muted-foreground/60 hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                    placeholder="Minimum 6 characters"
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword(!showNewPassword)}
                    aria-label={showNewPassword ? 'Hide new password' : 'Show new password'}
                    aria-pressed={showNewPassword}
                    className="absolute right-0 top-1/2 -translate-y-1/2 min-h-11 w-11 flex items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 hover:text-foreground"
                  >
                    {showNewPassword ? <EyeOff aria-hidden="true" className="w-4 h-4" /> : <Eye aria-hidden="true" className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label htmlFor="settingspage-field-8" className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                  Confirm New Password
                </label>
                <input
                  id="settingspage-field-8"
                  type="password"
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="w-full min-h-11 px-3.5 py-2.5 text-sm bg-card border border-border rounded-lg text-foreground font-medium placeholder:text-muted-foreground/60 hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors shadow-xs"
                  placeholder="Re-enter new password"
                  required
                />
              </div>

              <div className="page-actions pt-2">
                <button
                  type="submit"
                  disabled={isChangingPassword || !currentPassword || !newPassword}
                  className="primary-action"
                >
                  <Key aria-hidden="true" className="w-3.5 h-3.5" />
                  <span>{isChangingPassword ? 'Changing Password...' : 'Update Password'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* TAB 3: DATABASE BACKUPS                                                   */}
      {/* ========================================================================= */}
      {canManage && activeTab === 'backups' && (
        <div className="space-y-6">
          <div className="fu-card p-5 sm:p-6">
            <div className="section-header pb-4 mb-5 border-b border-border">
              <div className="flex items-start gap-3 min-w-0">
                <div className="w-9 h-9 rounded-lg bg-brand/10 border border-brand/20 flex items-center justify-center text-brand shrink-0 mt-0.5">
                  <Database aria-hidden="true" className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="section-heading text-base font-semibold text-foreground">Automated PostgreSQL Database Snapshots</h2>
                  <p className="text-xs text-muted-foreground mt-0.5">Generate gzip-compressed JSON archives of all batches, scans, users, and audit logs.</p>
                </div>
              </div>

              <div className="page-actions">
                <button type="button" onClick={() => { void fetchBackupsList(); }} disabled={isLoadingBackups} className="secondary-action">
                  <RefreshCw aria-hidden="true" />
                  {isLoadingBackups ? 'Refreshing…' : 'Refresh archives'}
                </button>
                <button type="button" onClick={handleCreateBackup} disabled={isCreatingBackup} className="primary-action">
                  <Database aria-hidden="true" />
                  <span>{isCreatingBackup ? 'Generating Snapshot…' : 'Create Backup Snapshot'}</span>
                </button>
              </div>
            </div>

            {backupError && (
              <div role="alert" className="mt-4 p-4 bg-red-50 text-red-800 border border-red-300 rounded-xl space-y-3">
                <p>{backupError}</p>
                <button type="button" onClick={handleCreateBackup} disabled={isCreatingBackup} className="secondary-action">
                  <RefreshCw aria-hidden="true" />
                  Retry creating backup
                </button>
              </div>
            )}
            {downloadError && (
              <div role="alert" className="mt-4 p-4 bg-red-50 text-red-800 border border-red-300 rounded-xl space-y-3 [overflow-wrap:anywhere]">
                <p>{downloadError}</p>
                {failedDownload && (
                  <button type="button" onClick={() => { void handleDownloadBackup(failedDownload); }} disabled={Boolean(downloadingBackup)} className="secondary-action">
                    <Download aria-hidden="true" />
                    Retry download
                  </button>
                )}
              </div>
            )}
            {downloadingBackup && <p role="status" className="mt-4 text-slate-600 [overflow-wrap:anywhere]">Downloading {downloadingBackup}…</p>}
            {backupSuccess && (
              <div role="status" className="mt-4 p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg flex items-center gap-2.5 text-emerald-800 text-sm font-medium">
                <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>New database backup snapshot created successfully!</span>
              </div>
            )}
            {restoreError && (
              <div role="alert" className="mt-4 p-4 bg-red-50 text-red-800 border border-red-300 rounded-xl [overflow-wrap:anywhere]">
                <p>{restoreError}</p>
              </div>
            )}
            {restoreMessage && (
              <div role="status" className="mt-4 p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg flex items-center gap-2.5 text-emerald-800 text-sm font-medium [overflow-wrap:anywhere]">
                <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>{restoreMessage}</span>
              </div>
            )}

            <div className="mt-5">
              <h3 className="font-semibold text-foreground mb-3 text-sm">Available Backup Archives</h3>

              {backupListError && (
                <div role="alert" className="feedback-warning mb-4 space-y-3">
                  <p>{backupListError}</p>
                  <button type="button" onClick={() => { void fetchBackupsList(); }} disabled={isLoadingBackups} className="secondary-action">
                    <RefreshCw aria-hidden="true" />
                    Retry loading archives
                  </button>
                </div>
              )}
              {isLoadingBackups && (
                <div role="status" aria-busy="true" className="py-4 text-slate-600">
                  {hasLoadedBackups ? 'Refreshing backup catalog… Previously loaded archives remain visible.' : 'Loading backup catalog…'}
                </div>
              )}
              {hasLoadedBackups && backups.length === 0 ? (
                <div className="py-8 text-center text-slate-600 bg-slate-50 rounded-lg border border-border">
                  No backup archives found. Click "Create Backup Snapshot" to generate the first archive.
                </div>
              ) : hasLoadedBackups && backups.length > 0 ? (
                <div className="table-scroll bordered-table" tabIndex={0} role="region" aria-label="Backup archives table, scroll horizontally on smaller screens" aria-busy={isLoadingBackups}>
                  <table className="w-full min-w-[680px] text-left">
                    <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                      <tr>
                        <th scope="col" className="px-4 py-2.5">Archive Filename</th>
                        <th scope="col" className="px-4 py-2.5">Size</th>
                        <th scope="col" className="px-4 py-2.5">Created (local time)</th>
                        <th scope="col" className="px-4 py-2.5 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {backups.map((b) => (
                        <tr key={b.filename} className="hover:bg-muted/30 transition-colors">
                          <td className="px-4 font-mono text-foreground font-medium max-w-80 [overflow-wrap:anywhere]">
                            <div className="flex items-center gap-2">
                              <span className="inline-block px-1.5 py-0.5 rounded text-[10px] font-bold bg-maroon-50 text-brand uppercase border border-maroon-200">
                                JSON.GZ
                              </span>
                              <span>{b.filename}</span>
                            </div>
                          </td>
                          <td className="px-4 text-muted-foreground tabular-nums">{b.file_size_kb} KB</td>
                          <td className="px-4 text-muted-foreground tabular-nums">{new Date(b.created_at).toLocaleString()}</td>
                          <td className="px-4 text-right">
                            <div className="inline-flex items-center justify-end gap-2">
                              <button
                                type="button"
                                onClick={() => { void handleDownloadBackup(b.filename); }}
                                disabled={Boolean(downloadingBackup) || isRestoringBackup}
                                aria-label={`Download archive ${b.filename}`}
                                className="secondary-action"
                              >
                                <Download aria-hidden="true" />
                                <span>{downloadingBackup === b.filename ? 'Downloading…' : 'Download .gz'}</span>
                              </button>
                              {isAdmin && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setRestoreError(null);
                                    setRestoreMessage(null);
                                    setRestoreTarget(b.filename);
                                  }}
                                  disabled={Boolean(downloadingBackup) || isRestoringBackup}
                                  aria-label={`Restore archive ${b.filename}`}
                                  className="secondary-action"
                                >
                                  <RotateCcw aria-hidden="true" />
                                  <span>Restore</span>
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* TAB 4: UI & ALERT PREFERENCES                                             */}
      {/* ========================================================================= */}
      {activeTab === 'preferences' && (
        <form onSubmit={handleSavePreferences} className="space-y-6">
          {prefSaved && (
            <div role="status" className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-lg flex items-center gap-2.5 text-emerald-800 text-sm font-medium">
              <CheckCircle2 aria-hidden="true" className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Display and notification preferences saved to browser storage!</span>
            </div>
          )}

          <div className="fu-card p-5 sm:p-6">
            <div className="flex items-start justify-between gap-4 pb-4 mb-5 border-b border-border">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-lg bg-brand/10 border border-brand/20 flex items-center justify-center text-brand shrink-0">
                  <Sliders aria-hidden="true" className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="section-heading text-base font-semibold text-foreground">Display preferences</h2>
                  <p className="text-xs text-muted-foreground mt-0.5">Choose the scan refresh interval, appearance, and table spacing.</p>
                </div>
              </div>
            </div>

            <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {/* Polling Interval */}
              <div className="p-4 rounded-lg bg-muted/30 border border-border/80 space-y-2.5">
                <div className="flex items-center gap-2">
                  <Clock aria-hidden="true" className="w-4 h-4 text-brand" />
                  <label htmlFor="settingspage-field-9" className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Background Data Polling Frequency
                  </label>
                </div>
                <select
                  id="settingspage-field-9"
                  value={pollingInterval}
                  onChange={(e) => setPollingInterval(Number(e.target.value))}
                  className="w-full text-sm pl-3.5 pr-9 py-2.5 border border-border rounded-lg bg-card text-foreground font-medium hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors cursor-pointer shadow-xs"
                >
                  <option value={5}>5 seconds (Real-time Live Candling)</option>
                  <option value={10}>10 seconds (Standard Operational)</option>
                  <option value={30}>30 seconds (Low Network Usage)</option>
                  <option value={0}>Manual Refresh Only</option>
                </select>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  Controls how often the dashboard automatically polls PostgreSQL for active egg scans and candling heartbeats.
                </p>
              </div>

              {/* Theme Appearance */}
              <div className="p-4 rounded-lg bg-muted/30 border border-border/80 space-y-2.5">
                <div className="flex items-center gap-2">
                  {theme === 'dark' ? <Moon aria-hidden="true" className="w-4 h-4 text-brand" /> : <Sun aria-hidden="true" className="w-4 h-4 text-brand" />}
                  <label htmlFor="dashboard-theme" className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Theme Appearance
                  </label>
                </div>
                <select
                  id="dashboard-theme"
                  value={theme}
                  onChange={(e) => setTheme(e.target.value as 'light' | 'dark')}
                  className="w-full text-sm pl-3.5 pr-9 py-2.5 border border-border rounded-lg bg-card text-foreground font-medium hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors cursor-pointer shadow-xs"
                >
                  <option value="light">Light Slate (Standard Daylight)</option>
                  <option value="dark">Dark Slate (Hatchery Candling Room)</option>
                </select>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  Dark slate reduces glare during darkroom candling operations; Light slate optimizes contrast for daytime administrative work.
                </p>
              </div>

              {/* Default Pagination Size */}
              <div className="p-4 rounded-lg bg-muted/30 border border-border/80 space-y-2.5 md:col-span-2">
                <div className="flex items-center gap-2">
                  <Layers aria-hidden="true" className="w-4 h-4 text-brand" />
                  <label htmlFor="dashboard-default-page-size" className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Default Pagination Size
                  </label>
                </div>
                <select
                  id="dashboard-default-page-size"
                  value={defaultPageSize}
                  onChange={(e) => setDefaultPageSize(Number(e.target.value) as 10 | 20 | 50)}
                  className="w-full sm:max-w-xs text-sm pl-3.5 pr-9 py-2.5 border border-border rounded-lg bg-card text-foreground font-medium hover:border-slate-400 focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/10 transition-colors cursor-pointer shadow-xs"
                >
                  <option value={10}>10 items per page (Default)</option>
                  <option value={20}>20 items per page</option>
                  <option value={50}>50 items per page</option>
                </select>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  Sets the initial rows or cards shown per page across Batches, Candling Scans, Users, and Audit Logs.
                </p>
              </div>
            </div>

            {/* Table Density */}
            <div className="p-4 rounded-lg bg-muted/30 border border-border/80 flex flex-col sm:flex-row gap-4 sm:items-center justify-between">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <Layers aria-hidden="true" className="w-4 h-4 text-brand" />
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground block">
                    Table Row Density
                  </span>
                </div>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  Choose tighter spacing for high-volume scan data inspection, or comfortable spacing for standard monitors.
                </p>
              </div>
              <div className="page-actions shrink-0" role="group" aria-label="Table density">
                <button
                  type="button"
                  onClick={() => setTableDensity('compact')}
                  aria-pressed={tableDensity === 'compact'}
                  className={tableDensity === 'compact' ? 'primary-action' : 'secondary-action'}
                >
                  Compact
                </button>
                <button
                  type="button"
                  onClick={() => setTableDensity('comfortable')}
                  aria-pressed={tableDensity === 'comfortable'}
                  className={tableDensity === 'comfortable' ? 'primary-action' : 'secondary-action'}
                >
                  Comfortable
                </button>
              </div>
            </div>
            </div>
          </div>

          <div className="page-actions justify-end">
            <button
              type="submit"
              className="primary-action"
            >
              <Save aria-hidden="true" className="w-3.5 h-3.5" />
              <span>Save UI Preferences</span>
            </button>
          </div>
        </form>
      )}

      {/* Confirmation Modal for Backup Snapshot Restore */}
      <ConfirmationModal
        isOpen={Boolean(restoreTarget)}
        onClose={() => { if (!isRestoringBackup) setRestoreTarget(null); }}
        onConfirm={handleConfirmRestoreBackup}
        title="Restore Database Snapshot?"
        description={`Missing records from ${restoreTarget ?? 'this archive'} will be inserted transactionally into PostgreSQL without overwriting existing rows.`}
        confirmText="Restore Archive"
        cancelText="Cancel"
        variant="warning"
        isLoading={isRestoringBackup}
      />

      {/* Confirmation Modal for Facility Parameters */}
      <ConfirmationModal
        isOpen={isConfirmOpen}
        onClose={() => { if (!isSaving) setIsConfirmOpen(false); }}
        onConfirm={handleExecuteSaveFacility}
        title="Confirm Facility Parameter Changes"
        description="You are about to modify system-wide economic constants and hardware parameters. This will update future financial yield projections."
        diffs={calculateDiffs()}
        confirmText="Save Changes"
        cancelText="Keep editing"
        variant="primary"
        isLoading={isSaving}
      />
    </div>
  );
};

export default SettingsPage;
