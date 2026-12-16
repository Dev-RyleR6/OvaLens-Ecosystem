import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Camera, Radio, RefreshCw, RotateCcw, Save, Trash2 } from 'lucide-react';
import { apiClient } from '../api/client';
import { Badge } from '../components/Badge';
import { ConfirmationModal } from '../components/ui/ConfirmationModal';
import { DataUnavailableState } from '../components/ui/DataUnavailableState';
import { EmptyState } from '../components/ui/EmptyState';
import { useAuth } from '../context/AuthContext';
import { usePreferences } from '../hooks/usePreferences';
import { deviceAvailability } from '../lib/deviceStatus';
import type { CalibrationSyncState, Device, EdgeCalibrationPatch } from '../types';
import './DevicesPage.css';

type Availability = ReturnType<typeof deviceAvailability>;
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
  const snapshotUrls = useRef(new Map<string, string>());
  const mounted = useRef(false);

  const fetchDevices = useCallback(async (background = false) => {
    if (!background) setIsRefreshing(true);
    try {
      const [list, settings] = await Promise.all([
        apiClient.getDevices(),
        apiClient.getSettings().catch(() => null),
      ]);
      if (settings && Number.isFinite(settings.device_offline_timeout_seconds)) {
        setTimeoutSeconds(settings.device_offline_timeout_seconds);
      }
      setDevices(list);
      setSelectedDeviceId(previous => list.some(device => device.device_id === previous)
        ? previous
        : list[0]?.device_id ?? '');
      setNow(Date.now());
      setIsError(false);
    } catch {
      setIsError(true);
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
          <h1>Device configuration</h1>
          <p className="page-description">Live edge station status, device management, camera inspection, controller telemetry, and conveyor timing records.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="secondary-action" onClick={() => void fetchDevices()} disabled={isRefreshing}>
            <RefreshCw className={isRefreshing ? 'animate-spin' : undefined} aria-hidden="true" />
            {isRefreshing ? 'Refreshing…' : 'Refresh stations'}
          </button>
        </div>
      </header>
      {isError && device && <p role="alert" className="feedback-warning">Could not refresh stations. Showing the last loaded records.</p>}
      {deleteFeedback && (
        <p role={deleteFeedback.tone === 'danger' ? 'alert' : 'status'} className="sorter-feedback" data-tone={deleteFeedback.tone}>
          {deleteFeedback.text}
        </p>
      )}
      {renderStation()}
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
    </div>
  );
}
