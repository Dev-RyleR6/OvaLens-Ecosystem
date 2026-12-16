import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Camera, Cpu, ExternalLink, Layers, Pencil, Radio, RefreshCw, RotateCcw, Save, Send, Trash2, Upload } from 'lucide-react';
import { apiClient } from '../api/client';
import { Badge } from '../components/Badge';
import { ModelTrainingVisuals } from '../components/ModelTrainingVisuals';
import { ConfirmationModal } from '../components/ui/ConfirmationModal';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import { Dialog } from '../components/ui/dialog';
import { EmptyState } from '../components/ui/EmptyState';
import { useAuth } from '../context/AuthContext';
import { usePreferences } from '../hooks/usePreferences';
import { deviceAvailability } from '../lib/deviceStatus';
import type { CalibrationSyncState, Device, EdgeCalibrationPatch, ModelRelease, ModelSyncState } from '../types';
import './DevicesPage.css';

type Availability = ReturnType<typeof deviceAvailability>;
type ConfigTab = 'devices' | 'models';
type Calibration = {
  speedUs: string;
  settleMs: string;
  holdMs: string;
  fertileAngle: string;
  infertileAngle: string;
  neutralAngle: string;
  sortConfidence: string;
  holderSteps: string;
  sorterSteps: string;
  gateClearanceSteps: string;
  passageMs: string;
};
type Feedback = { tone: 'success' | 'warning' | 'danger'; text: string };

const stationStatus: Record<Availability, string> = {
  ONLINE: 'Online',
  SCANNING: 'Online',
  OFFLINE: 'Offline',
  ERROR: 'Error',
  STALE: 'Offline',
  UNKNOWN: 'Offline',
};

const rigNames: Record<string, string> = {
  unified_v4: 'Single-ESP32 Unified (v4)',
  three_v3: 'Three-board (v3)',
  dual_v2: 'Dual-board (v2)',
};

const isOnline = (status: Availability) => status === 'ONLINE' || status === 'SCANNING';

function Fact({ label, children }: { label: string; children?: ReactNode }) {
  return (
    <div className="sorter-fact">
      <dt>{label}</dt>
      <dd>{children ?? <span className="sorter-muted">Not reported</span>}</dd>
    </div>
  );
}

function readCalibration(device: Device): Calibration {
  const rig = device.telemetry?.iot_rig;
  const model = device.telemetry?.ai_model;
  return {
    speedUs: rig?.stepper_speed_us != null ? String(rig.stepper_speed_us) : '',
    settleMs: rig?.settle_ms != null ? String(rig.settle_ms) : '',
    holdMs: rig?.hold_ms != null ? String(rig.hold_ms) : '',
    fertileAngle: rig?.fertile_angle != null ? String(rig.fertile_angle) : '',
    infertileAngle: rig?.infertile_angle != null ? String(rig.infertile_angle) : '',
    neutralAngle: rig?.neutral_angle != null ? String(rig.neutral_angle) : '',
    sortConfidence: model?.sort_confidence != null ? String(model.sort_confidence) : '',
    holderSteps: rig?.holder_steps != null ? String(rig.holder_steps) : '',
    sorterSteps: rig?.sorter_steps != null ? String(rig.sorter_steps) : '',
    gateClearanceSteps: rig?.gate_clearance_steps != null ? String(rig.gate_clearance_steps) : '',
    passageMs: rig?.passage_ms != null ? String(rig.passage_ms) : '',
  };
}

function buildEdgeCalibrationPatch(calibration: Calibration): EdgeCalibrationPatch | undefined {
  const patch: EdgeCalibrationPatch = {};
  const addInt = (key: keyof EdgeCalibrationPatch, raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) return;
    const val = Number(trimmed);
    if (Number.isInteger(val)) (patch as Record<string, number>)[key] = val;
  };
  addInt('holder_steps', calibration.holderSteps);
  addInt('sorter_steps', calibration.sorterSteps);
  addInt('gate_clearance_steps', calibration.gateClearanceSteps);
  addInt('speed_us', calibration.speedUs);
  addInt('settle_ms', calibration.settleMs);
  addInt('hold_ms', calibration.holdMs);
  addInt('passage_ms', calibration.passageMs);
  addInt('neutral_angle', calibration.neutralAngle);
  addInt('fertile_angle', calibration.fertileAngle);
  addInt('infertile_angle', calibration.infertileAngle);
  if (calibration.sortConfidence.trim()) {
    const sc = Number(calibration.sortConfidence.trim());
    if (Number.isFinite(sc)) patch.sort_confidence = sc;
  }
  return Object.keys(patch).length > 0 ? patch : undefined;
}

function calibrationSyncBadge(sync?: CalibrationSyncState | null) {
  if (!sync) return null;
  if (sync.status === 'PENDING') {
    return <span className="status-badge status-warning status-small">Pending on station (rev #{sync.revision})</span>;
  }
  if (sync.status === 'ACCEPTED') {
    return <span className="status-badge status-success status-small">Applied on station (rev #{sync.revision})</span>;
  }
  return <span className="status-badge status-danger status-small">Declined on station (rev #{sync.revision})</span>;
}

function modelSyncBadge(sync?: ModelSyncState | null) {
  if (!sync) return null;
  if (sync.status === 'PENDING') {
    return <span className="status-badge status-warning status-small">Pending {sync.version_tag} (rev #{sync.revision})</span>;
  }
  if (sync.status === 'ACCEPTED') {
    return <span className="status-badge status-success status-small">Installed {sync.version_tag} (rev #{sync.revision})</span>;
  }
  return <span className="status-badge status-danger status-small">Declined {sync.version_tag} (rev #{sync.revision})</span>;
}

function safeExternalUrl(raw?: string | null): string | null {
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.toString() : null;
  } catch {
    return null;
  }
}

function formatMetricPct(val?: number | null) {
  return typeof val === 'number' && Number.isFinite(val) ? `${val.toFixed(1)}%` : '—';
}

function formatUptime(seconds?: number) {
  if (seconds == null) return undefined;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`;
}

function formatRelativeAge(iso?: string, now = Date.now()) {
  if (!iso) return undefined;
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return undefined;
  const diffSec = Math.max(0, Math.round((now - ts) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return `${Math.floor(diffHr / 24)}d ago`;
}

function formatPort(port?: string, status?: string) {
  return [port, status?.toLowerCase().replace(/_/g, ' ')].filter(Boolean).join(' · ') || undefined;
}

function measurement(value: number | undefined, unit: string) {
  return value == null ? undefined : `${value} ${unit}`;
}

function DeviceDiagnostics({ device }: { device: Device }) {
  const telemetry = device.telemetry;
  const model = telemetry?.ai_model;
  const rig = telemetry?.iot_rig;
  const profile = rig?.rig_profile;
  const portStatus = rig?.ports_status;

  return (
    <div className="sorter-diagnostics-grid">
      <div className="sorter-spec-group">
        <h4>Station &amp; network</h4>
        <dl>
          <Fact label="Hostname">{telemetry?.hostname || undefined}</Fact>
          <Fact label="IP address">{device.ip_address || undefined}</Fact>
          <Fact label="Edge endpoint">{device.edge_url || undefined}</Fact>
          <Fact label="Platform">{telemetry?.hardware_platform || device.hardware_platform || undefined}</Fact>
          <Fact label="Operating system">{telemetry?.os_version || undefined}</Fact>
          <Fact label="Python version">{telemetry?.python_version || undefined}</Fact>
          <Fact label="Uptime">{formatUptime(telemetry?.uptime_seconds)}</Fact>
        </dl>
      </div>

      <div className="sorter-spec-group">
        <h4>Vision pipeline</h4>
        <dl>
          <Fact label="Model">{model?.model_version || device.model_version || undefined}</Fact>
          <Fact label="Runtime">{model?.engine_type || undefined}</Fact>
          <Fact label="Sort threshold">{model?.sort_confidence == null ? undefined : `${(model.sort_confidence * 100).toFixed(0)}%`}</Fact>
          <Fact label="Warmup">{model?.warmup_complete == null ? undefined : model.warmup_complete ? 'Complete' : 'Incomplete'}</Fact>
        </dl>
      </div>

      <div className="sorter-spec-group">
        <h4>Controller &amp; I/O</h4>
        <dl>
          <Fact label="Rig profile">{profile ? rigNames[profile] ?? profile : undefined}</Fact>
          {profile === 'unified_v4' ? (
            <Fact label="Unified Serial Bus (UNIFIED_V3)">{formatPort(rig?.conveyor_port, portStatus?.conveyor)}</Fact>
          ) : (
            <>
              <Fact label="Conveyor port">{formatPort(rig?.conveyor_port, portStatus?.conveyor)}</Fact>
              <Fact label={profile === 'three_v3' ? 'Servo / sensor port' : 'Servo port'}>{formatPort(rig?.servo_port, portStatus?.servo)}</Fact>
              {profile === 'three_v3' && <Fact label="Lamp port">{formatPort(rig?.light_port, portStatus?.light)}</Fact>}
            </>
          )}
          {rig?.board_state?.fault && <Fact label="Board fault"><span className="sorter-alert-text">{rig.board_state.fault}</span></Fact>}
          <Fact label="Fertile angle">{rig?.fertile_angle == null ? undefined : `${rig.fertile_angle}°`}</Fact>
          <Fact label="Neutral angle">{rig?.neutral_angle == null ? undefined : `${rig.neutral_angle}°`}</Fact>
          <Fact label="Infertile angle">{rig?.infertile_angle == null ? undefined : `${rig.infertile_angle}°`}</Fact>
          {profile === 'unified_v4' && (
            <>
              <Fact label="Stepper / sleep">GPIO 16 / 4 / 17</Fact>
              <Fact label="Gate servo">GPIO 32</Fact>
              <Fact label="IR sensor · Lamp">GPIO 26 · GPIO 27</Fact>
            </>
          )}
        </dl>
      </div>

      <div className="sorter-spec-group">
        <h4>Stepper &amp; capture timing</h4>
        <dl>
          <Fact label="Holder spacing">{measurement(rig?.holder_steps, 'steps')}</Fact>
          <Fact label="Sorter offset">{measurement(rig?.sorter_steps, 'steps')}</Fact>
          <Fact label="Settle time">{measurement(rig?.settle_ms, 'ms')}</Fact>
          <Fact label="Hold time">{measurement(rig?.hold_ms, 'ms')}</Fact>
          <Fact label="Step half-period">{measurement(rig?.stepper_speed_us, 'µs')}</Fact>
          {profile && rigNames[profile] && <Fact label="Optical lockout">600 ms</Fact>}
        </dl>
      </div>
    </div>
  );
}

export function DevicesPage() {
  const { user } = useAuth();
  const { pollingInterval } = usePreferences();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab: ConfigTab = searchParams.get('tab') === 'models' ? 'models' : 'devices';
  const handleTabChange = (tab: ConfigTab) => {
    setSearchParams(tab === 'devices' ? {} : { tab });
  };
  const canCalibrate = user?.role === 'ADMIN' || user?.role === 'MANAGER';
  const isAdmin = user?.role === 'ADMIN';
  const [devices, setDevices] = useState<Device[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('');
  const [timeoutSeconds, setTimeoutSeconds] = useState(90);
  const [isRefreshing, setIsRefreshing] = useState(true);
  const [isError, setIsError] = useState(false);
  const [now, setNow] = useState(Date.now);
  const [drafts, setDrafts] = useState<Record<string, Calibration | undefined>>({});
  const [nameDrafts, setNameDrafts] = useState<Record<string, string | undefined>>({});
  const [savingDeviceId, setSavingDeviceId] = useState<string | null>(null);
  const [renamingDeviceId, setRenamingDeviceId] = useState<string | null>(null);
  const [renameFeedback, setRenameFeedback] = useState<Record<string, Feedback | undefined>>({});
  const [deleteTarget, setDeleteTarget] = useState<Device | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteFeedback, setDeleteFeedback] = useState<Feedback | null>(null);
  const [probingDeviceId, setProbingDeviceId] = useState<string | null>(null);
  const [probeFeedback, setProbeFeedback] = useState<Record<string, Feedback | undefined>>({});
  const [saveFeedback, setSaveFeedback] = useState<Record<string, Feedback | undefined>>({});
  const [snapshots, setSnapshots] = useState<Record<string, { url: string; captured: string }>>({});
  const [loadingSnapshot, setLoadingSnapshot] = useState<Record<string, boolean>>({});
  const [snapshotError, setSnapshotError] = useState<Record<string, boolean>>({});
  const [modelReleases, setModelReleases] = useState<ModelRelease[]>([]);
  const [isLoadingModels, setIsLoadingModels] = useState(true);
  const [modelFeedback, setModelFeedback] = useState<Feedback | null>(null);
  const [pushTargetRelease, setPushTargetRelease] = useState<ModelRelease | null>(null);
  const [pushSelectedDeviceIds, setPushSelectedDeviceIds] = useState<string[]>([]);
  const [isPushingBatch, setIsPushingBatch] = useState(false);
  const [pushError, setPushError] = useState<string | null>(null);
  const [deleteReleaseTarget, setDeleteReleaseTarget] = useState<ModelRelease | null>(null);
  const [isDeletingRelease, setIsDeletingRelease] = useState(false);

  // Model Upload & Edit Modal State
  const [isUploadModalOpen, setIsUploadModalOpen] = useState(false);
  const [editingRelease, setEditingRelease] = useState<ModelRelease | null>(null);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [resultsCsvFile, setResultsCsvFile] = useState<File | null>(null);
  const [uploadVersionTag, setUploadVersionTag] = useState('');
  const [uploadMap50, setUploadMap50] = useState('');
  const [uploadMap5095, setUploadMap5095] = useState('');
  const [uploadPrecision, setUploadPrecision] = useState('');
  const [uploadRecall, setUploadRecall] = useState('');
  const [uploadF1, setUploadF1] = useState('');
  const [uploadEpochs, setUploadEpochs] = useState('');
  const [uploadDatasetSummary, setUploadDatasetSummary] = useState('');
  const [uploadNotes, setUploadNotes] = useState('');
  const [uploadArtifactsUrl, setUploadArtifactsUrl] = useState('');
  const [uploadNotebookUrl, setUploadNotebookUrl] = useState('');
  const [isUploadingModel, setIsUploadingModel] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const snapshotUrls = useRef(new Map<string, string>());
  const mounted = useRef(false);

  const fetchDevices = useCallback(async (background = false) => {
    if (!background) setIsRefreshing(true);
    try {
      const [list, settings, releases] = await Promise.all([
        apiClient.getDevices(),
        apiClient.getSettings().catch(() => null),
        apiClient.getModelReleases().catch(() => null),
      ]);
      if (settings && Number.isFinite(settings.device_offline_timeout_seconds)) {
        setTimeoutSeconds(settings.device_offline_timeout_seconds);
      }
      if (Array.isArray(releases)) {
        setModelReleases(releases);
      }
      setIsLoadingModels(false);
      setDevices(list);
      setSelectedDeviceId(previous => list.some(device => device.device_id === previous)
        ? previous
        : list[0]?.device_id ?? '');
      setNow(Date.now());
      setIsError(false);
    } catch {
      setIsError(true);
      setIsLoadingModels(false);
    } finally {
      if (!background) setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void fetchDevices();
    const poll = pollingInterval > 0 ? setInterval(() => { void fetchDevices(true); }, pollingInterval * 1000) : undefined;
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    const urls = snapshotUrls.current;
    return () => {
      mounted.current = false;
      clearInterval(timer);
      clearInterval(poll);
      urls.forEach(url => URL.revokeObjectURL(url));
      urls.clear();
    };
  }, [fetchDevices, pollingInterval]);

  const checkConnection = async (deviceId: string) => {
    setProbingDeviceId(deviceId);
    setProbeFeedback(previous => ({ ...previous, [deviceId]: undefined }));
    try {
      const result = await apiClient.getDeviceLive(deviceId);
      setProbeFeedback(previous => ({
        ...previous,
        [deviceId]: result.is_live
          ? { tone: 'success', text: 'The edge app responded to the connection check.' }
          : { tone: 'warning', text: 'The edge app did not respond. Showing its last recorded data.' },
      }));
      if (result.is_live && result.device) {
        setDevices(previous => previous.map(device => device.device_id === deviceId
          ? { ...device, ...result.device, telemetry: result.telemetry }
          : device));
        setNow(Date.now());
      }
    } catch {
      setProbeFeedback(previous => ({
        ...previous,
        [deviceId]: { tone: 'danger', text: 'Connection check failed. Try again.' },
      }));
    } finally {
      setProbingDeviceId(null);
    }
  };

  const captureSnapshot = async (deviceId: string) => {
    setLoadingSnapshot(previous => ({ ...previous, [deviceId]: true }));
    setSnapshotError(previous => ({ ...previous, [deviceId]: false }));
    try {
      const url = await apiClient.getDeviceCameraSnapshot(deviceId);
      if (!mounted.current) {
        if (url) URL.revokeObjectURL(url);
        return;
      }
      if (!url) {
        setSnapshotError(previous => ({ ...previous, [deviceId]: true }));
        return;
      }

      const oldUrl = snapshotUrls.current.get(deviceId);
      if (oldUrl) URL.revokeObjectURL(oldUrl);
      snapshotUrls.current.set(deviceId, url);
      setSnapshots(previous => ({ ...previous, [deviceId]: { url, captured: new Date().toISOString() } }));
    } catch {
      setSnapshotError(previous => ({ ...previous, [deviceId]: true }));
    } finally {
      setLoadingSnapshot(previous => ({ ...previous, [deviceId]: false }));
    }
  };

  const saveCalibration = async (deviceId: string, calibration: Calibration) => {
    const patch = buildEdgeCalibrationPatch(calibration);
    if (!patch) {
      setSaveFeedback(previous => ({
        ...previous,
        [deviceId]: { tone: 'warning', text: 'Enter at least one calibration parameter before sending an update.' },
      }));
      return;
    }
    setSavingDeviceId(deviceId);
    setSaveFeedback(previous => ({ ...previous, [deviceId]: undefined }));
    try {
      const saved = await apiClient.updateDeviceCalibration(deviceId, {
        edge_calibration: patch,
        stage_for_edge: true,
      });
      setDevices(previous => previous.map(device => device.device_id === deviceId
        ? {
          ...device,
          calibration_sync: saved.calibration_sync ?? device.calibration_sync,
        }
        : device));
      setDrafts(previous => ({ ...previous, [deviceId]: undefined }));
      setSaveFeedback(previous => ({
        ...previous,
        [deviceId]: {
          tone: 'success',
          text: `Calibration update rev #${saved.calibration_sync?.revision ?? 1} staged for the Edge operator to accept or decline.`,
        },
      }));
    } catch {
      setSaveFeedback(previous => ({
        ...previous,
        [deviceId]: { tone: 'danger', text: 'Could not save calibration. Your edits are still here. Try again.' },
      }));
    } finally {
      setSavingDeviceId(null);
    }
  };

  const saveDeviceName = async (deviceId: string, nextName: string) => {
    const trimmed = nextName.trim();
    if (!trimmed) {
      setRenameFeedback(previous => ({
        ...previous,
        [deviceId]: { tone: 'warning', text: 'Station name cannot be blank.' },
      }));
      return;
    }
    setRenamingDeviceId(deviceId);
    setRenameFeedback(previous => ({ ...previous, [deviceId]: undefined }));
    try {
      const saved = await apiClient.updateDeviceCalibration(deviceId, {
        device_name: trimmed,
        stage_for_edge: false,
      });
      setDevices(previous => previous.map(device => device.device_id === deviceId
        ? { ...device, device_name: saved.device_name }
        : device));
      setNameDrafts(previous => ({ ...previous, [deviceId]: undefined }));
      setRenameFeedback(previous => ({
        ...previous,
        [deviceId]: { tone: 'success', text: `Station renamed to "${saved.device_name}".` },
      }));
    } catch {
      setRenameFeedback(previous => ({
        ...previous,
        [deviceId]: { tone: 'danger', text: 'Could not update the station name. Try again.' },
      }));
    } finally {
      setRenamingDeviceId(null);
    }
  };

  const confirmDeleteDevice = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    setDeleteFeedback(null);
    try {
      await apiClient.deleteDevice(deleteTarget.device_id);
      const removedId = deleteTarget.device_id;
      const removedName = deleteTarget.device_name;
      setDevices(previous => {
        const remaining = previous.filter(item => item.device_id !== removedId);
        if (selectedDeviceId === removedId) {
          setSelectedDeviceId(remaining[0]?.device_id ?? '');
        }
        return remaining;
      });
      setDeleteTarget(null);
      setDeleteFeedback({ tone: 'success', text: `Removed station "${removedName}" (${removedId}).` });
    } catch (error: any) {
      const detail = error?.response?.data?.detail;
      setDeleteFeedback({
        tone: 'danger',
        text: typeof detail === 'string' ? detail : 'Could not delete this station. Stations with session history are protected.',
      });
      setDeleteTarget(null);
    } finally {
      setIsDeleting(false);
    }
  };

  const resetUploadModal = () => {
    setEditingRelease(null);
    setUploadFile(null);
    setResultsCsvFile(null);
    setUploadVersionTag('');
    setUploadMap50('');
    setUploadMap5095('');
    setUploadPrecision('');
    setUploadRecall('');
    setUploadF1('');
    setUploadEpochs('');
    setUploadDatasetSummary('');
    setUploadNotes('');
    setUploadArtifactsUrl('');
    setUploadNotebookUrl('');
    setUploadError(null);
  };

  const openEditModelModal = (release: ModelRelease) => {
    const m = release.metrics || {};
    setEditingRelease(release);
    setUploadFile(null);
    setResultsCsvFile(null);
    setUploadVersionTag(release.version_tag);
    setUploadMap50(typeof m.map50 === 'number' ? String(m.map50) : '');
    setUploadMap5095(typeof m.map50_95 === 'number' ? String(m.map50_95) : '');
    setUploadPrecision(typeof m.precision === 'number' ? String(m.precision) : '');
    setUploadRecall(typeof m.recall === 'number' ? String(m.recall) : '');
    setUploadF1(typeof m.f1 === 'number' ? String(m.f1) : '');
    setUploadEpochs(typeof m.epochs === 'number' ? String(m.epochs) : '');
    setUploadDatasetSummary(m.dataset_summary ?? '');
    setUploadNotes(release.notes ?? '');
    setUploadArtifactsUrl(release.artifacts_url ?? '');
    setUploadNotebookUrl(release.notebook_url ?? '');
    setUploadError(null);
    setIsUploadModalOpen(true);
  };

  const handleUploadModelSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!uploadVersionTag.trim() || isUploadingModel) return;
    if (!editingRelease && !uploadFile) return;
    setIsUploadingModel(true);
    setUploadError(null);
    try {
      const formData = new FormData();
      formData.append('version_tag', uploadVersionTag.trim());

      if (editingRelease) {
        formData.append('notes', uploadNotes.trim());
        formData.append('map50', uploadMap50.trim());
        formData.append('map50_95', uploadMap5095.trim());
        formData.append('precision', uploadPrecision.trim());
        formData.append('recall', uploadRecall.trim());
        formData.append('f1', uploadF1.trim());
        formData.append('epochs', uploadEpochs.trim());
        formData.append('dataset_summary', uploadDatasetSummary.trim());
        formData.append('artifacts_url', uploadArtifactsUrl.trim());
        formData.append('notebook_url', uploadNotebookUrl.trim());
        if (resultsCsvFile) formData.append('results_csv', resultsCsvFile);

        const updated = await apiClient.updateModelRelease(editingRelease.release_id, formData);
        setModelReleases(previous => previous.map(item => (
          item.release_id === updated.release_id ? updated : item
        )));
        setIsUploadModalOpen(false);
        resetUploadModal();
        void fetchDevices(true);
        setModelFeedback({
          tone: 'success',
          text: `Updated model release "${updated.version_tag}".`,
        });
        return;
      }

      if (!uploadFile) return;
      formData.append('file', uploadFile);
      if (uploadNotes.trim()) formData.append('notes', uploadNotes.trim());
      if (uploadMap50.trim()) formData.append('map50', uploadMap50.trim());
      if (uploadMap5095.trim()) formData.append('map50_95', uploadMap5095.trim());
      if (uploadPrecision.trim()) formData.append('precision', uploadPrecision.trim());
      if (uploadRecall.trim()) formData.append('recall', uploadRecall.trim());
      if (uploadF1.trim()) formData.append('f1', uploadF1.trim());
      if (uploadEpochs.trim()) formData.append('epochs', uploadEpochs.trim());
      if (uploadDatasetSummary.trim()) formData.append('dataset_summary', uploadDatasetSummary.trim());
      if (uploadArtifactsUrl.trim()) formData.append('artifacts_url', uploadArtifactsUrl.trim());
      if (uploadNotebookUrl.trim()) formData.append('notebook_url', uploadNotebookUrl.trim());
      if (resultsCsvFile) formData.append('results_csv', resultsCsvFile);

      const created = await apiClient.uploadModelRelease(formData);
      setModelReleases(previous => [created, ...previous]);
      setIsUploadModalOpen(false);
      resetUploadModal();
      setModelFeedback({
        tone: 'success',
        text: `Validated and uploaded model "${created.version_tag}" (${created.precision}, ${(created.file_size_bytes / (1024 * 1024)).toFixed(2)} MB).`,
      });
    } catch (error: any) {
      const detail = error?.response?.data?.detail;
      setUploadError(
        typeof detail === 'string'
          ? detail
          : editingRelease
            ? 'Could not save changes to this model release.'
            : 'Model validation or upload failed. Verify two-class Fertile/Infertile weights and try again.',
      );
    } finally {
      setIsUploadingModel(false);
    }
  };

  const openPushModal = (release: ModelRelease) => {
    setPushError(null);
    setPushTargetRelease(release);
    if (device) {
      setPushSelectedDeviceIds([device.device_id]);
    } else if (devices.length > 0) {
      setPushSelectedDeviceIds([devices[0].device_id]);
    } else {
      setPushSelectedDeviceIds([]);
    }
  };

  const togglePushStation = (stationId: string) => {
    setPushError(null);
    setPushSelectedDeviceIds(prev => (
      prev.includes(stationId) ? prev.filter(id => id !== stationId) : [...prev, stationId]
    ));
  };

  const handleConfirmPushToDevices = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!pushTargetRelease || pushSelectedDeviceIds.length === 0 || isPushingBatch) return;
    setIsPushingBatch(true);
    setPushError(null);
    setModelFeedback(null);

    const results = await Promise.allSettled(
      pushSelectedDeviceIds.map(id => apiClient.pushModelToDevice(pushTargetRelease.release_id, id)),
    );
    const succeeded: Device[] = [];
    const failures: string[] = [];
    results.forEach((res, idx) => {
      const stationId = pushSelectedDeviceIds[idx];
      if (res.status === 'fulfilled') {
        succeeded.push(res.value);
      } else {
        const stationName = devices.find(d => d.device_id === stationId)?.device_name || stationId;
        failures.push(stationName);
      }
    });

    if (succeeded.length > 0) {
      const byId = new Map(succeeded.map(d => [d.device_id, d]));
      setDevices(prev => prev.map(item => byId.get(item.device_id) ?? item));
    }

    setIsPushingBatch(false);
    if (failures.length === 0) {
      const targetNames = succeeded.map(d => `"${d.device_name}"`).join(', ');
      const pushedTag = pushTargetRelease.version_tag;
      setPushTargetRelease(null);
      setModelFeedback({
        tone: 'success',
        text: `Pushed "${pushedTag}" to ${succeeded.length} station${succeeded.length === 1 ? '' : 's'} (${targetNames}). Edge operators will see an Accept/Decline prompt.`,
      });
    } else {
      setPushError(
        succeeded.length > 0
          ? `Pushed to ${succeeded.length} station(s), but failed for: ${failures.join(', ')}.`
          : `Could not push model release to: ${failures.join(', ')}.`,
      );
    }
  };

  const confirmDeleteRelease = async () => {
    if (!deleteReleaseTarget || isDeletingRelease) return;
    setIsDeletingRelease(true);
    setModelFeedback(null);
    try {
      await apiClient.deleteModelRelease(deleteReleaseTarget.release_id);
      const removedTag = deleteReleaseTarget.version_tag;
      const removedId = deleteReleaseTarget.release_id;
      setModelReleases(previous => previous.filter(r => r.release_id !== removedId));
      setDeleteReleaseTarget(null);
      setModelFeedback({ tone: 'success', text: `Deleted model release "${removedTag}".` });
    } catch (error: any) {
      const detail = error?.response?.data?.detail;
      setModelFeedback({
        tone: 'danger',
        text: typeof detail === 'string' ? detail : 'Could not delete this model release.',
      });
      setDeleteReleaseTarget(null);
    } finally {
      setIsDeletingRelease(false);
    }
  };

  const device = devices.find(item => item.device_id === selectedDeviceId) ?? devices[0];
  const onlineCount = devices.filter(item => isOnline(deviceAvailability(item, now, timeoutSeconds))).length;

  const renderStation = () => {
    if (!device) {
      if (isError) {
        return (
          <DataUnavailableState
            title="Device records unavailable"
            description="The dashboard could not load registered stations."
            onRetry={() => fetchDevices()}
            isRetrying={isRefreshing}
          />
        );
      }
      if (isRefreshing) return <p role="status" className="sorter-loading">Loading device records…</p>;
      return <EmptyState title="No sorter devices registered" description="Registered edge stations will appear here." />;
    }

    const id = device.device_id;
    const status = deviceAvailability(device, now, timeoutSeconds);
    const online = isOnline(status);
    const storedCalibration = readCalibration(device);
    const calibration = drafts[id] ?? storedCalibration;
    const hasUnsavedCalibration = Boolean(drafts[id]) && (
      calibration.speedUs !== storedCalibration.speedUs
      || calibration.settleMs !== storedCalibration.settleMs
      || calibration.holdMs !== storedCalibration.holdMs
      || calibration.fertileAngle !== storedCalibration.fertileAngle
      || calibration.infertileAngle !== storedCalibration.infertileAngle
      || calibration.neutralAngle !== storedCalibration.neutralAngle
      || calibration.sortConfidence !== storedCalibration.sortConfidence
      || calibration.holderSteps !== storedCalibration.holderSteps
      || calibration.sorterSteps !== storedCalibration.sorterSteps
      || calibration.gateClearanceSteps !== storedCalibration.gateClearanceSteps
      || calibration.passageMs !== storedCalibration.passageMs
    );
    const calSync = device.calibration_sync;
    const patchPreview = buildEdgeCalibrationPatch(calibration);
    const holderStepsNum = Number(calibration.holderSteps);
    const speedUsNum = Number(calibration.speedUs);
    const holderTravelMs = Number.isInteger(holderStepsNum) && holderStepsNum > 0
      && Number.isInteger(speedUsNum) && speedUsNum > 0
      ? Math.round((holderStepsNum * 2 * speedUsNum) / 1000)
      : undefined;
    const permissionId = 'sorter-calibration-permission';
    const telemetry = device.telemetry;
    const camera = telemetry?.camera;
    const cameraInfo = [camera?.identity, camera?.resolution, camera?.fps ? `${camera.fps} fps` : null, camera?.is_mock ? 'Simulated camera' : null].filter(Boolean).join(' · ');
    const heartbeat = device.last_heartbeat && Number.isFinite(Date.parse(device.last_heartbeat)) ? device.last_heartbeat : undefined;
    const heartbeatAge = formatRelativeAge(heartbeat, now);
    const unsyncedScans = telemetry?.storage?.unsynced_scans;
    const snapshot = snapshots[id];
    const probe = probeFeedback[id];
    const saveResult = saveFeedback[id];
    const renameResult = renameFeedback[id];
    const stationNameValue = nameDrafts[id] ?? device.device_name;
    const hasNameChanged = stationNameValue.trim() !== device.device_name;
    const boardState = telemetry?.iot_rig?.board_state;

    function updateCalibration<K extends keyof Calibration>(field: K, value: Calibration[K]) {
      setDrafts(previous => ({ ...previous, [id]: { ...(previous[id] ?? calibration), [field]: value } }));
      setSaveFeedback(previous => ({ ...previous, [id]: undefined }));
    }

    return (
      <div className="sorter-workbench">
        <aside className="sorter-roster" aria-labelledby="sorter-roster-title">
          <div className="sorter-roster-heading">
            <h2 id="sorter-roster-title">Stations</h2>
            <span className="sorter-roster-count">{onlineCount}/{devices.length} online</span>
          </div>
          <ul className="sorter-roster-list">
            {devices.map(item => {
              const availability = deviceAvailability(item, now, timeoutSeconds);
              const age = formatRelativeAge(item.last_heartbeat, now);
              return (
                <li key={item.device_id}>
                  <button
                    type="button"
                    className="sorter-station"
                    aria-pressed={id === item.device_id}
                    onClick={() => setSelectedDeviceId(item.device_id)}
                  >
                    <span className="sorter-station-row">
                      <span aria-hidden="true" className="sorter-status-dot" data-status={availability} />
                      <span className="sorter-station-name">{item.device_name}</span>
                    </span>
                    <span className="sorter-station-meta">
                      <span>{item.device_id}</span>
                      <span>{stationStatus[availability]}{age ? ` · ${age}` : ''}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          <label className="sorter-roster-select">
            <span className="sr-only">Select station</span>
            <select value={id} onChange={event => setSelectedDeviceId(event.target.value)}>
              {devices.map(item => <option key={item.device_id} value={item.device_id}>{item.device_name}</option>)}
            </select>
          </label>
        </aside>

        <section key={id} className="sorter-inspector" aria-labelledby="sorter-station-title">
          <header className="sorter-inspector-header">
            <div className="min-w-0">
              <div className="sorter-station-title">
                <h2 id="sorter-station-title">{device.device_name}</h2>
                <Badge type="device" value={status} />
              </div>
              <p className="sorter-identifier">
                <span>{id}</span>
                {telemetry?.hardware_platform || device.hardware_platform ? (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>{telemetry?.hardware_platform || device.hardware_platform}</span>
                  </>
                ) : null}
                {telemetry?.uptime_seconds != null && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>Uptime {formatUptime(telemetry.uptime_seconds)}</span>
                  </>
                )}
              </p>
            </div>
            <button type="button" className="secondary-action" onClick={() => void checkConnection(id)} disabled={probingDeviceId !== null}>
              <Radio aria-hidden="true" />
              {probingDeviceId === id ? 'Checking…' : 'Check connection'}
            </button>
          </header>

          {probe && (
            <p role={probe.tone === 'danger' ? 'alert' : 'status'} className="sorter-feedback" data-tone={probe.tone}>{probe.text}</p>
          )}

          <div className="sorter-overview">
            <section className="sorter-camera" aria-labelledby="sorter-camera-title">
              <div className="sorter-section-heading">
                <div>
                  <h3 id="sorter-camera-title">Camera snapshot</h3>
                  {cameraInfo && <p className="sorter-camera-spec">{cameraInfo}</p>}
                </div>
                <button type="button" className="secondary-action" onClick={() => void captureSnapshot(id)} disabled={loadingSnapshot[id] || !online}>
                  <Camera aria-hidden="true" />
                  {loadingSnapshot[id] ? 'Capturing…' : snapshot ? 'Retake snapshot' : 'Capture snapshot'}
                </button>
              </div>
              <figure>
                <div className="sorter-camera-frame" data-captured={Boolean(snapshot)} aria-busy={loadingSnapshot[id] || undefined}>
                  {snapshot ? (
                    <img src={snapshot.url} alt={`Candling camera snapshot from ${device.device_name}`} />
                  ) : (
                    <div className="sorter-camera-placeholder">
                      <Camera size={22} strokeWidth={1.75} aria-hidden="true" />
                      <p className="sorter-camera-state">
                        {loadingSnapshot[id] ? 'Capturing snapshot…' : online ? 'No snapshot captured' : 'Camera unavailable'}
                      </p>
                      <p className="sorter-muted">
                        {online
                          ? 'Capture a frame to inspect candling illumination and egg cradle framing.'
                          : 'The station must be online to request a snapshot from the edge camera.'}
                      </p>
                    </div>
                  )}
                </div>
                {snapshot && (
                  <figcaption className="sorter-camera-caption">
                    <span>Latest frame from {camera?.identity || 'edge camera'}</span>
                    <time dateTime={snapshot.captured}>Captured at {new Date(snapshot.captured).toLocaleTimeString()}</time>
                  </figcaption>
                )}
              </figure>
              {snapshotError[id] && <p role="alert" className="sorter-feedback" data-tone="danger">Could not capture a snapshot. Check the connection and try again.</p>}
            </section>

            <section className="sorter-activity" aria-labelledby="sorter-activity-title">
              <h3 id="sorter-activity-title">Station activity</h3>
              <dl>
                <Fact label="Last heartbeat">
                  {heartbeat && (
                    <span className="sorter-heartbeat-value">
                      <time dateTime={heartbeat}>{new Date(heartbeat).toLocaleString('en-PH', { dateStyle: 'medium', timeStyle: 'short' })}</time>
                      {heartbeatAge && <span className="sorter-muted">({heartbeatAge})</span>}
                    </span>
                  )}
                </Fact>
                <Fact label="Active batch">{telemetry?.active_batch_code === undefined ? undefined : telemetry.active_batch_code || 'No active batch'}</Fact>
                <Fact label="Current operator">{telemetry?.active_operator === undefined ? undefined : telemetry.active_operator || 'Unassigned'}</Fact>
                <Fact label="Scans awaiting sync">
                  {unsyncedScans == null ? undefined : (
                    <span className={unsyncedScans > 0 ? 'sorter-sync-pending' : undefined}>
                      {unsyncedScans.toLocaleString()}
                    </span>
                  )}
                </Fact>
                <Fact label="Local buffer">{telemetry?.storage?.mode ? telemetry.storage.mode : undefined}</Fact>
                <Fact label="Vision model">{telemetry?.ai_model?.model_version || device.model_version || undefined}</Fact>
                {boardState && (
                  <Fact label="Controller state">
                    {boardState.fault && boardState.fault !== 'NONE'
                      ? <span className="sorter-alert-text">{boardState.fault}</span>
                      : [boardState.busy === '1' ? 'Busy' : 'Idle', boardState.light === '1' ? 'Lamp on' : 'Lamp off'].join(' · ')}
                  </Fact>
                )}
              </dl>
            </section>
          </div>

          <section className="sorter-section" aria-labelledby="sorter-management-title">
            <div className="sorter-section-bar">
              <div>
                <h3 id="sorter-management-title">Device management &amp; identity</h3>
                <p className="sorter-muted">Edit display name (preserved across edge reconnects) or remove decommissioned stations without session history.</p>
              </div>
              {isAdmin && (
                <button
                  type="button"
                  className="secondary-action text-red-700 hover:bg-red-50"
                  onClick={() => {
                    setDeleteFeedback(null);
                    setDeleteTarget(device);
                  }}
                >
                  <Trash2 aria-hidden="true" />
                  Delete station
                </button>
              )}
            </div>

            <form
              className="sorter-calibration"
              onSubmit={event => {
                event.preventDefault();
                if (canCalibrate && renamingDeviceId === null) void saveDeviceName(id, stationNameValue);
              }}
            >
              <div className="sorter-hw-grid sorter-hw-grid-primary">
                <div>
                  <label htmlFor={`station-name-${id}`}>Station name (editable)</label>
                  <input
                    id={`station-name-${id}`}
                    type="text"
                    maxLength={120}
                    value={stationNameValue}
                    disabled={!canCalibrate || renamingDeviceId === id}
                    onChange={event => {
                      setNameDrafts(previous => ({ ...previous, [id]: event.target.value }));
                      setRenameFeedback(previous => ({ ...previous, [id]: undefined }));
                    }}
                  />
                </div>
                <div>
                  <label htmlFor={`station-hw-${id}`}>Hardware platform</label>
                  <input id={`station-hw-${id}`} type="text" value={telemetry?.hardware_platform || device.hardware_platform || 'Not reported'} disabled />
                </div>
                <div>
                  <label htmlFor={`station-edge-${id}`}>Edge URL</label>
                  <input id={`station-edge-${id}`} type="text" value={device.edge_url || 'Not reported'} disabled />
                </div>
              </div>
              <div className="sorter-calibration-footer">
                <span className="sorter-muted">Heartbeat offline timeout: {timeoutSeconds}s (Facility settings)</span>
                <div className="page-actions">
                  {hasNameChanged && (
                    <button
                      type="button"
                      className="secondary-action"
                      disabled={renamingDeviceId !== null}
                      onClick={() => {
                        setNameDrafts(previous => ({ ...previous, [id]: undefined }));
                        setRenameFeedback(previous => ({ ...previous, [id]: undefined }));
                      }}
                    >
                      <RotateCcw aria-hidden="true" />
                      Reset
                    </button>
                  )}
                  <button
                    type="submit"
                    className="primary-action"
                    disabled={!canCalibrate || renamingDeviceId !== null || !hasNameChanged || !stationNameValue.trim()}
                  >
                    <Save aria-hidden="true" />
                    {renamingDeviceId === id ? 'Saving…' : 'Save station name'}
                  </button>
                </div>
              </div>
              {renameResult && (
                <p role={renameResult.tone === 'danger' ? 'alert' : 'status'} className="sorter-feedback" data-tone={renameResult.tone}>{renameResult.text}</p>
              )}
            </form>
          </section>

          <section className="sorter-section" aria-labelledby="sorter-diagnostics-title">
            <div className="sorter-section-bar">
              <h3 id="sorter-diagnostics-title">Hardware &amp; model telemetry</h3>
              {telemetry && !online && <span className="sorter-muted">Last reported values</span>}
            </div>
            <DeviceDiagnostics device={device} />
          </section>

          <section className="sorter-section" aria-labelledby="sorter-model-sync-title">
            <div className="sorter-section-bar">
              <div>
                <h3 id="sorter-model-sync-title">AI model rollout status</h3>
                <p className="sorter-muted">
                  Active model: <strong>{telemetry?.ai_model?.model_version || device.model_version}</strong>
                  {(telemetry?.ai_model as any)?.sha256 ? ` · SHA256 ${String((telemetry?.ai_model as any).sha256).slice(0, 12)}…` : ''}
                </p>
              </div>
              {modelSyncBadge(device.model_sync)}
            </div>
            {device.model_sync ? (
              <p
                role="status"
                className="sorter-feedback sorter-sync-notice"
                data-tone={device.model_sync.status === 'ACCEPTED' ? 'success' : device.model_sync.status === 'DECLINED' ? 'danger' : 'warning'}
              >
                {device.model_sync.status === 'PENDING' && (
                  <>Model update <strong>{device.model_sync.version_tag}</strong> (rev #{device.model_sync.revision}) staged by {device.model_sync.requested_by || 'manager'} — awaiting Edge operator Accept/Decline when idle.</>
                )}
                {device.model_sync.status === 'ACCEPTED' && (
                  <>Model <strong>{device.model_sync.version_tag}</strong> (rev #{device.model_sync.revision}) installed by {device.model_sync.responded_by || 'Edge operator'}{device.model_sync.responded_at ? ` at ${new Date(device.model_sync.responded_at).toLocaleString('en-PH', { dateStyle: 'medium', timeStyle: 'short' })}` : ''}.</>
                )}
                {device.model_sync.status === 'DECLINED' && (
                  <>Model update <strong>{device.model_sync.version_tag}</strong> (rev #{device.model_sync.revision}) declined by {device.model_sync.responded_by || 'Edge operator'}{device.model_sync.response_reason ? `: "${device.model_sync.response_reason}"` : '.'}</>
                )}
              </p>
            ) : (
              <p className="sorter-muted">No remote model updates have been pushed to this station yet. Select a release below to stage an update.</p>
            )}
          </section>

          <section className="sorter-section" aria-labelledby="sorter-calibration-title">
            <div className="sorter-section-bar">
              <div>
                <h3 id="sorter-calibration-title">Conveyor calibration</h3>
                <p className="sorter-muted">Saved to the backend and staged as an upcoming update for the Edge operator to accept or decline when idle.</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {hasUnsavedCalibration && <span className="status-badge status-warning status-small">Unsaved edits</span>}
                {calibrationSyncBadge(calSync)}
              </div>
            </div>

            {calSync && (
              <p
                role="status"
                className="sorter-feedback sorter-sync-notice"
                data-tone={calSync.status === 'ACCEPTED' ? 'success' : calSync.status === 'DECLINED' ? 'danger' : 'warning'}
              >
                {calSync.status === 'PENDING' && (
                  <>Update rev #{calSync.revision} staged by {calSync.requested_by || 'manager'} — awaiting local Edge operator approval when idle.</>
                )}
                {calSync.status === 'ACCEPTED' && (
                  <>Update rev #{calSync.revision} accepted and applied on station by {calSync.responded_by || 'Edge operator'}{calSync.responded_at ? ` at ${new Date(calSync.responded_at).toLocaleString('en-PH', { dateStyle: 'medium', timeStyle: 'short' })}` : ''}.</>
                )}
                {calSync.status === 'DECLINED' && (
                  <>Update rev #{calSync.revision} declined by {calSync.responded_by || 'Edge operator'}{calSync.response_reason ? `: "${calSync.response_reason}"` : '.'} Station kept its local settings.</>
                )}
              </p>
            )}

            <form className="sorter-calibration" onSubmit={event => {
              event.preventDefault();
              if (canCalibrate && savingDeviceId === null) void saveCalibration(id, calibration);
            }}>
              <div className="sorter-hw-grid sorter-hw-grid-primary">
                <div>
                  <label htmlFor={`cal-speed-us-${id}`}>STEP half-period (µs, 200–5000)</label>
                  <input
                    id={`cal-speed-us-${id}`}
                    type="number" min={200} max={5000} step={50}
                    value={calibration.speedUs}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('speedUs', event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor={`cal-settle-${id}`}>Capture settle (ms, 0–10000)</label>
                  <input
                    id={`cal-settle-${id}`}
                    type="number" min={0} max={10000} step={50}
                    value={calibration.settleMs}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('settleMs', event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor={`cal-hold-${id}`}>Result hold (ms, 0–10000)</label>
                  <input
                    id={`cal-hold-${id}`}
                    type="number" min={0} max={10000} step={50}
                    value={calibration.holdMs}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('holdMs', event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor={`cal-fertile-${id}`}>Fertile angle (0–180°)</label>
                  <input
                    id={`cal-fertile-${id}`}
                    type="number" min={0} max={180} step={1}
                    value={calibration.fertileAngle}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('fertileAngle', event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor={`cal-infertile-${id}`}>Infertile angle (0–180°)</label>
                  <input
                    id={`cal-infertile-${id}`}
                    type="number" min={0} max={180} step={1}
                    value={calibration.infertileAngle}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('infertileAngle', event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor={`cal-neutral-${id}`}>Neutral gate angle (0–180°)</label>
                  <input
                    id={`cal-neutral-${id}`}
                    type="number" min={0} max={180} step={1}
                    value={calibration.neutralAngle}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('neutralAngle', event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor={`cal-sort-conf-${id}`}>Sort confidence (0.70–0.99)</label>
                  <input
                    id={`cal-sort-conf-${id}`}
                    type="number" min={0.70} max={0.99} step={0.01}
                    value={calibration.sortConfidence}
                    disabled={!canCalibrate || savingDeviceId === id}
                    aria-describedby={!canCalibrate ? permissionId : undefined}
                    onChange={event => updateCalibration('sortConfidence', event.target.value)}
                  />
                </div>
              </div>

              <details className="sorter-hw-disclosure">
                <summary>Stepper geometry &amp; gate passage timing</summary>
                <div className="sorter-hw-grid">
                  <div>
                    <label htmlFor={`cal-holder-steps-${id}`}>Holder spacing (steps, 10–100000)</label>
                    <input
                      id={`cal-holder-steps-${id}`}
                      type="number" min={10} max={100000} step={10}
                      value={calibration.holderSteps}
                      disabled={!canCalibrate || savingDeviceId === id}
                      aria-describedby={!canCalibrate ? permissionId : undefined}
                      onChange={event => updateCalibration('holderSteps', event.target.value)}
                    />
                  </div>
                  <div>
                    <label htmlFor={`cal-sorter-steps-${id}`}>Chamber to gate (steps, 1–1000000)</label>
                    <input
                      id={`cal-sorter-steps-${id}`}
                      type="number" min={1} max={1000000} step={10}
                      value={calibration.sorterSteps}
                      disabled={!canCalibrate || savingDeviceId === id}
                      aria-describedby={!canCalibrate ? permissionId : undefined}
                      onChange={event => updateCalibration('sorterSteps', event.target.value)}
                    />
                  </div>
                  <div>
                    <label htmlFor={`cal-clearance-steps-${id}`}>Gate clearance (steps, 1–50000)</label>
                    <input
                      id={`cal-clearance-steps-${id}`}
                      type="number" min={1} max={50000} step={5}
                      value={calibration.gateClearanceSteps}
                      disabled={!canCalibrate || savingDeviceId === id}
                      aria-describedby={!canCalibrate ? permissionId : undefined}
                      onChange={event => updateCalibration('gateClearanceSteps', event.target.value)}
                    />
                  </div>
                  <div>
                    <label htmlFor={`cal-passage-ms-${id}`}>Gate passage wait (ms, 0–10000)</label>
                    <input
                      id={`cal-passage-ms-${id}`}
                      type="number" min={0} max={10000} step={50}
                      value={calibration.passageMs}
                      disabled={!canCalibrate || savingDeviceId === id}
                      aria-describedby={!canCalibrate ? permissionId : undefined}
                      onChange={event => updateCalibration('passageMs', event.target.value)}
                    />
                  </div>
                </div>
              </details>

              <div className="sorter-calibration-footer">
                <div className="sorter-delay-readout">
                  <span>Holder travel time</span>
                  <strong className={holderTravelMs != null && holderTravelMs < 600 ? 'sorter-alert-text' : undefined}>
                    {measurement(holderTravelMs, 'ms') ?? '—'}
                  </strong>
                  {holderTravelMs != null && holderTravelMs < 600 && (
                    <span className="sorter-alert-text">Must exceed 600 ms IR lockout</span>
                  )}
                </div>
                <div className="page-actions">
                  {hasUnsavedCalibration && (
                    <button
                      type="button"
                      className="secondary-action"
                      disabled={savingDeviceId !== null}
                      onClick={() => {
                        setDrafts(previous => ({ ...previous, [id]: undefined }));
                        setSaveFeedback(previous => ({ ...previous, [id]: undefined }));
                      }}
                    >
                      <RotateCcw aria-hidden="true" />
                      Reset
                    </button>
                  )}
                  <button
                    type="submit"
                    className="primary-action"
                    disabled={!canCalibrate || savingDeviceId !== null || !patchPreview}
                  >
                    {savingDeviceId === id ? 'Sending…' : 'Save & send update to station'}
                  </button>
                </div>
              </div>

              {!canCalibrate && <p id={permissionId} className="sorter-muted">Only administrators and managers can edit calibration records.</p>}
              {saveResult && (
                <p role={saveResult.tone === 'danger' ? 'alert' : 'status'} className="sorter-feedback" data-tone={saveResult.tone}>{saveResult.text}</p>
              )}
            </form>
          </section>
        </section>
      </div>
    );
  };

  return (
    <div className="sorter-devices" aria-busy={isRefreshing}>
      <header className="page-header">
        <div>
          <h1>Configuration</h1>
          <p className="page-description">Configure connected edge sorter stations, hardware calibration, and vision model releases.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="secondary-action" onClick={() => void fetchDevices()} disabled={isRefreshing}>
            <RefreshCw className={isRefreshing ? 'animate-spin' : undefined} aria-hidden="true" />
            {isRefreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </header>

      <div className="page-actions border-b border-border pb-3 flex flex-wrap gap-2" role="group" aria-label="Configuration sections">
        <button
          type="button"
          aria-pressed={activeTab === 'devices'}
          onClick={() => handleTabChange('devices')}
          className={activeTab === 'devices' ? 'primary-action shadow-xs' : 'secondary-action'}
        >
          <Cpu aria-hidden="true" className="w-4 h-4" />
          <span>Devices &amp; calibration</span>
        </button>
        <button
          type="button"
          aria-pressed={activeTab === 'models'}
          onClick={() => handleTabChange('models')}
          className={activeTab === 'models' ? 'primary-action shadow-xs' : 'secondary-action'}
        >
          <Layers aria-hidden="true" className="w-4 h-4" />
          <span>Vision models</span>
        </button>
      </div>

      {isError && device && <p role="alert" className="feedback-warning">Could not refresh stations. Showing the last loaded records.</p>}
      {deleteFeedback && (
        <p role={deleteFeedback.tone === 'danger' ? 'alert' : 'status'} className="sorter-feedback" data-tone={deleteFeedback.tone}>
          {deleteFeedback.text}
        </p>
      )}

      {activeTab === 'devices' && renderStation()}

      {activeTab === 'models' && (
        <>
        <section className="fu-card p-5 sm:p-6 space-y-4" aria-labelledby="model-releases-heading">
          <div className="sorter-section-bar">
            <div>
              <h2 id="model-releases-heading" className="section-heading flex items-center gap-2">
                <Layers className="w-5 h-5 text-brand" aria-hidden="true" />
                <span>Vision model releases &amp; metrics</span>
              </h2>
              <p className="page-description">
                Upload validated ONNX models or PyTorch <code>.pt</code> checkpoints with training metrics, then push updates to edge stations for operator approval.
              </p>
            </div>
            {canCalibrate && (
              <button
                type="button"
                className="primary-action"
                onClick={() => {
                  resetUploadModal();
                  setIsUploadModalOpen(true);
                }}
              >
                <Upload aria-hidden="true" />
                <span>Upload model release</span>
              </button>
            )}
          </div>

          {devices.length > 0 && device && (
            <div className="flex flex-wrap items-center justify-between gap-3 py-3 border-y border-border text-sm">
              <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                <label htmlFor="model-target-station" className="text-xs font-medium text-slate-600 shrink-0">
                  Target station
                </label>
                {devices.length > 1 ? (
                  <select
                    id="model-target-station"
                    value={device.device_id}
                    onChange={event => setSelectedDeviceId(event.target.value)}
                    className="min-h-11 border border-[var(--input)] rounded-lg px-3 py-1.5 text-sm font-medium"
                  >
                    {devices.map(item => (
                      <option key={item.device_id} value={item.device_id}>
                        {item.device_name} ({item.device_id})
                      </option>
                    ))}
                  </select>
                ) : (
                  <span id="model-target-station" className="font-medium text-foreground">
                    {device.device_name} <span className="text-xs text-slate-500">({device.device_id})</span>
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                <span>
                  Active: <strong className="text-foreground">{device.telemetry?.ai_model?.model_version || device.model_version || 'Default'}</strong>
                </span>
                {modelSyncBadge(device.model_sync)}
              </div>
            </div>
          )}

        {modelFeedback && (
          <p role={modelFeedback.tone === 'danger' ? 'alert' : 'status'} className="sorter-feedback" data-tone={modelFeedback.tone}>
            {modelFeedback.text}
          </p>
        )}

        {isLoadingModels ? (
          <p role="status" className="sorter-muted">Loading model releases…</p>
        ) : modelReleases.length === 0 ? (
          <EmptyState
            title="No model releases uploaded yet"
            description="Upload an .onnx model or YOLOv8 .pt weights above to track validation metrics and push updates to edge stations."
          />
        ) : (
          <div className="bordered-table overflow-hidden">
            <div className="table-scroll">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr>
                    <th scope="col" className="px-4 py-3">Release &amp; format</th>
                    <th scope="col" className="px-4 py-3">mAP@50</th>
                    <th scope="col" className="px-4 py-3">mAP@50-95</th>
                    <th scope="col" className="px-4 py-3">Precision</th>
                    <th scope="col" className="px-4 py-3">Recall</th>
                    <th scope="col" className="px-4 py-3">F1</th>
                    <th scope="col" className="px-4 py-3">Latency</th>
                    <th scope="col" className="px-4 py-3">Binary</th>
                    <th scope="col" className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {modelReleases.map(release => {
                    const metrics = release.metrics || {};
                    const sizeMb = (release.file_size_bytes / (1024 * 1024)).toFixed(2);
                    const isStagedHere = Boolean(
                      device?.model_sync?.status === 'PENDING' && device.model_sync.release_id === release.release_id
                    );
                    const artifactsHref = safeExternalUrl(release.artifacts_url);
                    const notebookHref = safeExternalUrl(release.notebook_url);
                    return (
                      <tr key={release.release_id}>
                        <td className="px-4 min-w-[220px]">
                          <div className="flex flex-wrap items-center gap-2">
                            <strong className="text-foreground">{release.version_tag}</strong>
                            <span className="status-badge status-neutral status-small">{release.precision}</span>
                            {release.source_format === 'PT_EXPORTED' && (
                              <span className="status-badge status-brand status-small">PT → ONNX</span>
                            )}
                          </div>
                          <p className="text-xs text-slate-600 mt-1">
                            {release.original_filename} · {metrics.epochs ? `${metrics.epochs} epochs` : 'Epochs —'}
                          </p>
                          {(metrics.dataset_summary || release.notes) && (
                            <p className="text-xs text-slate-500 mt-0.5 max-w-xs [overflow-wrap:anywhere]">
                              {metrics.dataset_summary || release.notes}
                            </p>
                          )}
                          {(artifactsHref || notebookHref) && (
                            <div className="flex flex-wrap items-center gap-3 mt-1.5 text-xs">
                              {artifactsHref && (
                                <a
                                  href={artifactsHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-link inline-flex items-center gap-1 min-h-[24px]"
                                >
                                  <span>Drive results</span>
                                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                                </a>
                              )}
                              {notebookHref && (
                                <a
                                  href={notebookHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-link inline-flex items-center gap-1 min-h-[24px]"
                                >
                                  <span>Notebook</span>
                                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                                </a>
                              )}
                            </div>
                          )}
                        </td>
                        <td className="px-4 font-semibold tabular-nums text-emerald-700">{formatMetricPct(metrics.map50)}</td>
                        <td className="px-4 tabular-nums">{formatMetricPct(metrics.map50_95)}</td>
                        <td className="px-4 tabular-nums">{formatMetricPct(metrics.precision)}</td>
                        <td className="px-4 tabular-nums">{formatMetricPct(metrics.recall)}</td>
                        <td className="px-4 tabular-nums font-medium">{formatMetricPct(metrics.f1)}</td>
                        <td className="px-4 tabular-nums">{typeof metrics.benchmark_ms === 'number' ? `${metrics.benchmark_ms} ms` : '—'}</td>
                        <td className="px-4 text-xs text-slate-600 tabular-nums">
                          <div>{sizeMb} MB</div>
                          <div className="font-mono text-slate-500">{release.sha256.slice(0, 10)}…</div>
                        </td>
                        <td className="px-4 text-right">
                          <div className="flex items-center justify-end gap-2">
                            {canCalibrate && devices.length > 0 && (
                              <button
                                type="button"
                                className="secondary-action text-xs min-w-[9rem]"
                                aria-label={`Push model ${release.version_tag} to stations`}
                                onClick={() => openPushModal(release)}
                              >
                                <Send aria-hidden="true" className="w-3.5 h-3.5" />
                                <span>{isStagedHere ? 'Push / manage' : 'Push update'}</span>
                              </button>
                            )}
                            {canCalibrate && (
                              <button
                                type="button"
                                className="secondary-action text-xs"
                                aria-label={`Edit model ${release.version_tag}`}
                                onClick={() => openEditModelModal(release)}
                              >
                                <Pencil aria-hidden="true" className="w-3.5 h-3.5" />
                              </button>
                            )}
                            {isAdmin && (
                              <button
                                type="button"
                                className="secondary-action text-xs text-red-700 hover:bg-red-50"
                                aria-label={`Delete model ${release.version_tag}`}
                                onClick={() => setDeleteReleaseTarget(release)}
                              >
                                <Trash2 aria-hidden="true" className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
      <ModelTrainingVisuals releases={modelReleases} />
      </>
      )}

      <ConfirmationModal
        isOpen={Boolean(deleteTarget)}
        onClose={() => { if (!isDeleting) setDeleteTarget(null); }}
        onConfirm={() => void confirmDeleteDevice()}
        title={deleteTarget ? `Delete station "${deleteTarget.device_name}"?` : 'Delete station?'}
        description="This permanently removes the registered sorter device record. Stations with existing candling sessions are protected and cannot be deleted."
        confirmText={isDeleting ? 'Deleting…' : 'Delete station'}
        variant="danger"
        isLoading={isDeleting}
      />

      <ConfirmationModal
        isOpen={Boolean(deleteReleaseTarget)}
        onClose={() => { if (!isDeletingRelease) setDeleteReleaseTarget(null); }}
        onConfirm={() => void confirmDeleteRelease()}
        title={deleteReleaseTarget ? `Delete model "${deleteReleaseTarget.version_tag}"?` : 'Delete model?'}
        description="Removes this model release and its stored ONNX binary from the central server. Stations with a pending update referencing it cannot delete it until resolved."
        confirmText={isDeletingRelease ? 'Deleting…' : 'Delete release'}
        variant="danger"
        isLoading={isDeletingRelease}
      />

      <Dialog
        isOpen={isUploadModalOpen}
        onClose={() => { if (!isUploadingModel) { setIsUploadModalOpen(false); setEditingRelease(null); } }}
        title={editingRelease ? `Edit "${editingRelease.version_tag}" metadata` : 'Upload vision model release'}
        description={
          editingRelease
            ? 'Edit version tag, metrics, results.csv training logs, release notes, or Drive/notebook links. Validated ONNX weights stay immutable.'
            : 'Upload a two-class YOLOv8 ONNX model or .pt weights file (0=Fertile, 1=Infertile). Optionally attach Ultralytics results.csv or enter training metrics.'
        }
      >
        <form onSubmit={event => void handleUploadModelSubmit(event)} className="space-y-4">
          {uploadError && (
            <p role="alert" className="p-3 bg-red-50 border border-red-200 rounded-lg text-red-800 text-sm">
              {uploadError}
            </p>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="model-version-tag" className="block text-sm font-medium mb-1">Version tag</label>
              <input
                id="model-version-tag"
                type="text"
                required
                maxLength={64}
                placeholder="e.g. yolov8n-v3.2-day10"
                value={uploadVersionTag}
                onChange={e => setUploadVersionTag(e.target.value)}
                className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm"
              />
            </div>
            {editingRelease ? (
              <div>
                <span className="block text-sm font-medium mb-1">Validated binary (locked)</span>
                <div className="px-3 py-2 bg-slate-50 border border-border rounded-lg text-xs text-slate-600 tabular-nums">
                  <div className="font-medium text-foreground truncate">{editingRelease.original_filename}</div>
                  <div>{editingRelease.precision} · {editingRelease.input_shape} · {editingRelease.sha256.slice(0, 10)}…</div>
                </div>
              </div>
            ) : (
              <div>
                <label htmlFor="model-binary-file" className="block text-sm font-medium mb-1">Model file (.onnx or .pt)</label>
                <input
                  id="model-binary-file"
                  type="file"
                  accept=".onnx,.pt"
                  required
                  onChange={e => setUploadFile(e.target.files?.[0] ?? null)}
                  className="w-full px-2 py-2 bg-card border border-input rounded-lg text-xs"
                />
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="model-results-csv" className="block text-sm font-medium mb-1">
                {editingRelease ? 'Replace Ultralytics results.csv (optional)' : 'Ultralytics results.csv (optional)'}
              </label>
              <input
                id="model-results-csv"
                type="file"
                accept=".csv"
                onChange={e => setResultsCsvFile(e.target.files?.[0] ?? null)}
                className="w-full px-2 py-2 bg-card border border-input rounded-lg text-xs"
              />
            </div>
            <div>
              <label htmlFor="model-dataset-summary" className="block text-sm font-medium mb-1">Dataset summary (optional)</label>
              <input
                id="model-dataset-summary"
                type="text"
                maxLength={255}
                placeholder="e.g. 1,800 Itik Pinas Day 10 images"
                value={uploadDatasetSummary}
                onChange={e => setUploadDatasetSummary(e.target.value)}
                className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <div>
              <label htmlFor="model-map50" className="block text-xs font-medium mb-1">mAP@50 (%)</label>
              <input id="model-map50" type="number" step="0.1" min="0" max="100" placeholder="96.4" value={uploadMap50} onChange={e => setUploadMap50(e.target.value)} className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm tabular-nums" />
            </div>
            <div>
              <label htmlFor="model-map5095" className="block text-xs font-medium mb-1">mAP@50-95 (%)</label>
              <input id="model-map5095" type="number" step="0.1" min="0" max="100" placeholder="78.2" value={uploadMap5095} onChange={e => setUploadMap5095(e.target.value)} className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm tabular-nums" />
            </div>
            <div>
              <label htmlFor="model-precision" className="block text-xs font-medium mb-1">Precision (%)</label>
              <input id="model-precision" type="number" step="0.1" min="0" max="100" placeholder="95.0" value={uploadPrecision} onChange={e => setUploadPrecision(e.target.value)} className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm tabular-nums" />
            </div>
            <div>
              <label htmlFor="model-recall" className="block text-xs font-medium mb-1">Recall (%)</label>
              <input id="model-recall" type="number" step="0.1" min="0" max="100" placeholder="94.2" value={uploadRecall} onChange={e => setUploadRecall(e.target.value)} className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm tabular-nums" />
            </div>
            <div>
              <label htmlFor="model-f1" className="block text-xs font-medium mb-1">F1 Score (%)</label>
              <input id="model-f1" type="number" step="0.1" min="0" max="100" placeholder="auto" value={uploadF1} onChange={e => setUploadF1(e.target.value)} className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm tabular-nums" />
            </div>
            <div>
              <label htmlFor="model-epochs" className="block text-xs font-medium mb-1">Epochs</label>
              <input id="model-epochs" type="number" min="1" max="5000" placeholder="100" value={uploadEpochs} onChange={e => setUploadEpochs(e.target.value)} className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm tabular-nums" />
            </div>
          </div>

          <div>
            <label htmlFor="model-notes" className="block text-sm font-medium mb-1">Release notes (optional)</label>
            <input
              id="model-notes"
              type="text"
              maxLength={400}
              placeholder="e.g. Improved darkroom vein separation on IP-Itim eggs"
              value={uploadNotes}
              onChange={e => setUploadNotes(e.target.value)}
              className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="model-artifacts-url" className="block text-sm font-medium mb-1">Google Drive weights &amp; results URL (optional)</label>
              <input
                id="model-artifacts-url"
                type="url"
                maxLength={512}
                placeholder="https://drive.google.com/..."
                value={uploadArtifactsUrl}
                onChange={e => setUploadArtifactsUrl(e.target.value)}
                className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm"
              />
            </div>
            <div>
              <label htmlFor="model-notebook-url" className="block text-sm font-medium mb-1">Colab / training notebook URL (optional)</label>
              <input
                id="model-notebook-url"
                type="url"
                maxLength={512}
                placeholder="https://colab.research.google.com/..."
                value={uploadNotebookUrl}
                onChange={e => setUploadNotebookUrl(e.target.value)}
                className="w-full px-3 py-2 bg-card border border-input rounded-lg text-sm"
              />
            </div>
          </div>

          <div className="page-actions justify-end pt-2">
            <button
              type="button"
              className="secondary-action"
              disabled={isUploadingModel}
              onClick={() => { setIsUploadModalOpen(false); setEditingRelease(null); }}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="primary-action"
              disabled={isUploadingModel || !uploadVersionTag.trim() || (!editingRelease && !uploadFile)}
            >
              {editingRelease ? <Save aria-hidden="true" /> : <Upload aria-hidden="true" />}
              <span>
                {isUploadingModel
                  ? editingRelease
                    ? 'Saving…'
                    : 'Validating & uploading…'
                  : editingRelease
                    ? 'Save changes'
                    : 'Validate & upload'}
              </span>
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        isOpen={Boolean(pushTargetRelease)}
        onClose={() => { if (!isPushingBatch) setPushTargetRelease(null); }}
        title={pushTargetRelease ? `Push "${pushTargetRelease.version_tag}" to stations` : 'Push model update'}
        description="Select one or more registered edge stations to stage this model release for operator approval."
      >
        <form onSubmit={event => void handleConfirmPushToDevices(event)} className="space-y-4">
          {pushError && (
            <p role="alert" className="p-3 bg-red-50 border border-red-200 rounded-lg text-red-800 text-sm">
              {pushError}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-600 tabular-nums">
              {pushSelectedDeviceIds.length} of {devices.length} selected
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="text-link min-h-11 px-1"
                onClick={() => setPushSelectedDeviceIds(devices.map(d => d.device_id))}
              >
                Select all
              </button>
              <button
                type="button"
                className="text-link min-h-11 px-1"
                onClick={() => setPushSelectedDeviceIds(
                  devices.filter(d => isOnline(deviceAvailability(d, now, timeoutSeconds))).map(d => d.device_id)
                )}
              >
                Select online
              </button>
            </div>
          </div>

          <ul className="divide-y divide-border border border-border rounded-lg max-h-64 overflow-y-auto">
            {devices.map(station => {
              const checked = pushSelectedDeviceIds.includes(station.device_id);
              const availability = deviceAvailability(station, now, timeoutSeconds);
              const activeModel = station.telemetry?.ai_model?.model_version || station.model_version || 'Default';
              return (
                <li key={station.device_id}>
                  <label className="flex items-start gap-3 px-3.5 py-2.5 cursor-pointer hover:bg-slate-50/80">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => togglePushStation(station.device_id)}
                      className="mt-1 shrink-0"
                    />
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-sm text-foreground">{station.device_name}</span>
                        <Badge type="device" value={availability} />
                      </div>
                      <p className="text-xs text-slate-600">
                        {station.device_id} · Running: <strong className="text-foreground">{activeModel}</strong>
                      </p>
                      {station.model_sync && (
                        <div>{modelSyncBadge(station.model_sync)}</div>
                      )}
                    </div>
                  </label>
                </li>
              );
            })}
          </ul>

          <div className="page-actions justify-end pt-2">
            <button type="button" className="secondary-action" disabled={isPushingBatch} onClick={() => setPushTargetRelease(null)}>
              Cancel
            </button>
            <button
              type="submit"
              className="primary-action"
              disabled={isPushingBatch || pushSelectedDeviceIds.length === 0}
            >
              <Send aria-hidden="true" />
              <span>
                {isPushingBatch
                  ? 'Pushing…'
                  : `Push to ${pushSelectedDeviceIds.length} station${pushSelectedDeviceIds.length === 1 ? '' : 's'}`}
              </span>
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
