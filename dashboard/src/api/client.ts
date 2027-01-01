import type { ScanPage, ScanSearchParams } from '../types';
import axios from 'axios';
import {
  Batch,
  BatchSummary,
  BatchInventory,
  EggScan,
  Device,
  AnalyticsOverview,
  EconomicYield,
  CandlingSession,
  BatchStage,
  User,
  UserRole,
  AuditLog,
  FertilityClass,
  LoginCredentials,
  AuthResponse,
  BatchForecastResponse,
  NotificationFeedResponse,
  EdgeCalibrationPatch,
  HatcherySettings,
  ModelRelease,
  BreedItem,
} from '../types';

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 8000,
});

// Auto-attach JWT Bearer Token from localStorage
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('ovalens_auth_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Auto-handle 401 Unauthorized / Token Expiration
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && error.response.status === 401) {
      localStorage.removeItem('ovalens_auth_token');
      localStorage.removeItem('ovalens_user');
      if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

export const apiClient = {
  // Authentication & Security
  login: async (credentials: LoginCredentials): Promise<AuthResponse> => {
    const res = await api.post<AuthResponse>('/auth/login', credentials);
    if (res.data?.access_token) {
      localStorage.setItem('ovalens_auth_token', res.data.access_token);
      localStorage.setItem('ovalens_user', JSON.stringify(res.data.user));
    }
    return res.data;
  },

  getMe: async (): Promise<User> => {
    const res = await api.get<User>('/auth/me');
    return res.data;
  },

  logout: async () => {
    const token = localStorage.getItem('ovalens_auth_token');
    if (token) {
      try {
        await api.post('/auth/logout', undefined, {
          headers: { Authorization: `Bearer ${token}` },
          timeout: 3000,
        });
      } catch {
        // Proceed with local token cleanup even if the session was already expired or offline.
      }
    }
    localStorage.removeItem('ovalens_auth_token');
    localStorage.removeItem('ovalens_user');
  },

  checkHealth: async (): Promise<boolean> => {
    try {
      const res = await api.get('/health');
      return res.data?.status === 'healthy';
    } catch {
      return false;
    }
  },

  // Analytics
  getOverview: async (): Promise<AnalyticsOverview> => {
    const res = await api.get<AnalyticsOverview>('/analytics/overview');
    return res.data;
  },

  getEconomicYield: async (params?: { batch_id?: string; breed?: string; status?: string }): Promise<EconomicYield> => {
    const res = await api.get<EconomicYield>('/analytics/economic-yield', { params });
    return res.data;
  },

  // Batches
  getAllBatches: async (): Promise<BatchSummary[]> => {
    const batches: BatchSummary[] = [];
    for (let offset = 0; ; offset += 200) {
      const res = await api.get<BatchSummary[]>('/batches', { params: { limit: 200, offset } });
      batches.push(...res.data);
      if (res.data.length < 200) return batches;
    }
  },

  getBatches: async (): Promise<BatchSummary[]> => {
    const res = await api.get<BatchSummary[]>('/batches');
    return res.data;
  },

  createBatch: async (data: Partial<Batch>): Promise<Batch> => {
    const res = await api.post<Batch>('/batches', data);
    return res.data;
  },

  advanceBatchStage: async (batchId: string, nextStage: BatchStage): Promise<BatchSummary> => {
    const res = await api.post<BatchSummary>(`/batches/${batchId}/advance-stage`, { stage: nextStage });
    return res.data;
  },

  getBatchAnalytics: async (batchId: string): Promise<any> => {
    const res = await api.get(`/batches/${batchId}/analytics`);
    return res.data;
  },

  getBatchForecast: async (batchId: string): Promise<BatchForecastResponse> => {
    const res = await api.get<BatchForecastResponse>(`/batches/${batchId}/forecast`);
    return res.data;
  },

  finalizeBatchHatch: async (batchId: string, payload: { hatched_count: number; unhatched_count?: number; notes?: string }): Promise<BatchSummary> => {
    const res = await api.post<BatchSummary>(`/batches/${batchId}/finalize-hatch`, payload);
    return res.data;
  },

  checkBatchMilestones: async (): Promise<any> => {
    const res = await api.post('/batches/check-milestones');
    return res.data;
  },

  deleteBatch: async (batchId: string): Promise<void> => {
    await api.delete(`/batches/${batchId}`);
  },

  getBatchInventory: async (batchId: string): Promise<BatchInventory> => {
    const res = await api.get<BatchInventory>(`/batches/${batchId}/inventory`);
    return res.data;
  },

  recheckBatch: async (
    batchId: string,
    payload: { action: 'REQUEST' | 'RESOLVE'; reason?: string }
  ): Promise<Batch> => {
    const res = await api.post<Batch>(`/batches/${batchId}/recheck`, payload);
    return res.data;
  },

  // Sessions
  getSessions: async (batchId?: string): Promise<CandlingSession[]> => {
    const sessions: CandlingSession[] = [];
    for (let offset = 0; ; offset += 200) {
      const res = await api.get<CandlingSession[]>('/sessions', { params: { batch_id: batchId, limit: 200, offset } });
      sessions.push(...res.data);
      if (res.data.length < 200) return sessions;
    }
  },

  // Scans
  searchScans: async (params: ScanSearchParams, signal?: AbortSignal): Promise<ScanPage> => {
    const res = await api.get<ScanPage>('/scans/search', { params, signal });
    return res.data;
  },

  overrideScanClassification: async (scanId: string, newClass: FertilityClass, reason?: string): Promise<EggScan> => {
    const res = await api.patch<EggScan>(`/scans/${scanId}/override`, { final_class: newClass, reason });
    return res.data;
  },

  // Devices
  getDevices: async (): Promise<Device[]> => {
    const res = await api.get<Device[]>('/devices');
    return res.data;
  },

  getDeviceLive: async (deviceId: string): Promise<{ device_id: string; is_live: boolean; edge_url: string; device: Device; telemetry: any }> => {
    const res = await api.get<{ device_id: string; is_live: boolean; edge_url: string; device: Device; telemetry: any }>(`/devices/${deviceId}/live`);
    return res.data;
  },

  getDeviceCameraSnapshot: async (deviceId: string): Promise<string | null> => {
    try {
      const res = await api.get(`/devices/${deviceId}/preview`, { responseType: 'blob' });
      return URL.createObjectURL(res.data);
    } catch {
      return null;
    }
  },

  updateDeviceCalibration: async (
    deviceId: string,
    data: Partial<Device> & { edge_calibration?: EdgeCalibrationPatch; stage_for_edge?: boolean }
  ): Promise<Device> => {
    const res = await api.patch<Device>(`/devices/${deviceId}`, data);
    return res.data;
  },

  deleteDevice: async (deviceId: string): Promise<void> => {
    await api.delete(`/devices/${deviceId}`);
  },

  // Vision Model Releases & Edge Push
  getModelReleases: async (): Promise<ModelRelease[]> => {
    const res = await api.get<ModelRelease[]>('/models');
    return res.data;
  },

  uploadModelRelease: async (formData: FormData): Promise<ModelRelease> => {
    const res = await api.post<ModelRelease>('/models/upload', formData, {
      timeout: 120000,
    });
    return res.data;
  },

  updateModelRelease: async (releaseId: string, formData: FormData): Promise<ModelRelease> => {
    const res = await api.patch<ModelRelease>(`/models/${encodeURIComponent(releaseId)}`, formData, {
      timeout: 120000,
    });
    return res.data;
  },

  pushModelToDevice: async (releaseId: string, deviceId: string): Promise<Device> => {
    const res = await api.post<Device>(`/models/${encodeURIComponent(releaseId)}/push/${encodeURIComponent(deviceId)}`);
    return res.data;
  },

  deleteModelRelease: async (releaseId: string): Promise<void> => {
    await api.delete(`/models/${encodeURIComponent(releaseId)}`);
  },

  // User Management
  getUsers: async (): Promise<User[]> => {
    const res = await api.get<User[]>('/users');
    return res.data;
  },

  createUser: async (user: Partial<User> & { password?: string }): Promise<User> => {
    const res = await api.post<User>('/users', user);
    return res.data;
  },

  updateUser: async (
    userId: string,
    data: { full_name?: string; email?: string; role?: UserRole; password?: string }
  ): Promise<User> => {
    const res = await api.patch<User>(`/users/${userId}`, data);
    return res.data;
  },

  toggleUserStatus: async (userId: string): Promise<User> => {
    const res = await api.patch<User>(`/users/${userId}/status`);
    return res.data;
  },

  // Audit Logs
  getAuditLogs: async (params?: { action?: string; entity_type?: string; limit?: number }): Promise<AuditLog[]> => {
    const res = await api.get<AuditLog[]>('/audit-logs', { params });
    return res.data;
  },

  // Operational Notifications
  getNotifications: async (): Promise<NotificationFeedResponse> => {
    const res = await api.get<NotificationFeedResponse>('/notifications');
    return res.data;
  },

  markNotificationRead: async (notificationId: string): Promise<{ marked_count: number }> => {
    const res = await api.post<{ marked_count: number }>('/notifications/read', {
      notification_id: notificationId,
    });
    return res.data;
  },

  markAllNotificationsRead: async (): Promise<{ marked_count: number }> => {
    const res = await api.post<{ marked_count: number }>('/notifications/read-all');
    return res.data;
  },

  resolveAdaptNotification: async (alertId: string): Promise<void> => {
    await api.post(`/notifications/adapt/${encodeURIComponent(alertId)}/resolve`);
  },

  // User Profile & Account Management
  updateMyProfile: async (fullName: string): Promise<User> => {
    const res = await api.patch<User>('/users/me/profile', { full_name: fullName });
    return res.data;
  },

  changeMyPassword: async (currentPassword: string, newPassword: string): Promise<{ status: string; message: string }> => {
    const res = await api.patch<{ status: string; message: string }>('/users/me/password', {
      current_password: currentPassword,
      new_password: newPassword,
    });
    return res.data;
  },

  // Hatchery Settings & Backups
  getBreeds: async (): Promise<BreedItem[]> => {
    const res = await api.get<BreedItem[]>('/breeds');
    return res.data;
  },

  createBreed: async (payload: { breed_code: string; display_name: string }): Promise<BreedItem> => {
    const res = await api.post<BreedItem>('/breeds', payload);
    return res.data;
  },

  deleteBreed: async (breedCode: string): Promise<void> => {
    await api.delete(`/breeds/${encodeURIComponent(breedCode)}`);
  },

  getSettings: async (): Promise<HatcherySettings> => {
    const res = await api.get<HatcherySettings>('/settings');
    return res.data;
  },

  updateSettings: async (settings: Partial<HatcherySettings>): Promise<HatcherySettings> => {
    const res = await api.put<HatcherySettings>('/settings', settings);
    return res.data;
  },

  getBackups: async (): Promise<any> => {
    const res = await api.get('/settings/backups');
    return res.data;
  },

  createBackup: async (): Promise<any> => {
    const res = await api.post('/settings/backups/create');
    return res.data;
  },

  downloadBackup: async (filename: string): Promise<Blob> => {
    const res = await api.get<Blob>(`/settings/backups/${encodeURIComponent(filename)}/download`, { responseType: 'blob' });
    return res.data;
  },

  restoreBackup: async (filename: string): Promise<{ status: string; version?: string; restored_counts: Record<string, number> }> => {
    const res = await api.post(`/settings/backups/${encodeURIComponent(filename)}/restore`);
    return res.data;
  },

  // Reports
  downloadBatchCSV: async (batchId: string): Promise<Blob> => {
    const res = await api.get<Blob>(`/reports/batch/${encodeURIComponent(batchId)}/csv`, { responseType: 'blob' });
    return res.data;
  },
};

export default apiClient;
