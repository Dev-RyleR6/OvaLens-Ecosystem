import type { Device } from '../types';

/** A stored ONLINE flag alone does not establish a live hardware connection. */
export function deviceAvailability(device: Device, now = Date.now(), timeoutSeconds = 90) {
  const heartbeat = device.last_heartbeat ? Date.parse(device.last_heartbeat) : NaN;
  if (!Number.isFinite(heartbeat)) return 'UNKNOWN';
  const timeoutMs = Math.max(15, timeoutSeconds) * 1000;
  if (now - heartbeat > timeoutMs || heartbeat > now + 5_000) return 'STALE';
  return device.status;
}
