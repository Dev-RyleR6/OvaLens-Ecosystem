export type DuckBreed = 'KAYUMANGGI' | 'ITIM' | 'KHAKI' | (string & {});

export interface BreedItem {
  breed_code: string;
  display_name: string;
  is_active: boolean;
  created_at?: string;
}
export type BatchStage = 'SETTING' | 'DAY_10' | 'HATCHED' | 'COMPLETED';
export type BatchStatus = 'INCUBATING' | 'CANDLING_DUE' | 'COMPLETED' | 'ARCHIVED';
export type FertilityClass = 'FERTILE' | 'INFERTILE';
export type RoutingAction = 'ACCEPT' | 'REJECT' | 'MANUAL_REVIEW';
export type DeviceStatus = 'ONLINE' | 'OFFLINE' | 'SCANNING' | 'ERROR';
export type UserRole = 'ADMIN' | 'MANAGER' | 'OPERATOR';

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface User {
  user_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  must_change_password?: boolean;
  created_at: string;
}

export interface Batch {
  batch_id: string;
  batch_code: string;
  breed: DuckBreed;
  incubator_id: string;
  initial_egg_count: number;
  set_date: string;
  target_hatch_date: string;
  current_stage: BatchStage;
  status: BatchStatus;
  hatched_count: number;
  unhatched_count: number;
  notes?: string;
  recheck_requested?: boolean;
  recheck_reason?: string | null;
  recheck_requested_by?: string | null;
  recheck_requested_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface BatchInventory {
  batch_id: string;
  batch_code: string;
  breed: DuckBreed;
  incubator_id: string;
  current_stage: BatchStage;
  status: BatchStatus;
  initial_egg_count: number;
  total_scanned: number;
  fertile_count: number;
  infertile_count: number;
  manual_review_count: number;
  overridden_count: number;
  photos_recorded_count: number;
  proof_coverage_pct: number;
  unscanned_or_variance: number;
  repeat_scan_excess: number;
  penoy_salvaged_count: number;
  fertile_retained_count: number;
  hatched_count: number;
  unhatched_count: number;
  hatch_unaccounted_variance: number;
  session_count: number;
  recheck_requested: boolean;
  recheck_reason?: string | null;
  recheck_requested_by?: string | null;
  recheck_requested_at?: string | null;
}

export interface HatcherySettings {
  setting_id?: string;
  facility_name: string;
  institution: string;
  penoy_unit_price_php: number;
  penoy_unit_price?: number;
  duckling_unit_price_php: number;
  duckling_unit_price?: number;
  electricity_kwh_rate_php: number;
  kwh_rate_php?: number;
  kwh_saved_per_culled_egg: number;
  confidence_threshold: number;
  conveyor_speed_cm_s: number;
  conveyor_distance_cm: number;
  device_offline_timeout_seconds: number;
  low_fertility_alert_threshold: number;
  high_review_rate_alert_threshold: number;
  overdue_grace_days: number;
  updated_at?: string;
}

export interface BatchSummary extends Batch {
  total_scanned: number;
  fertile_count: number;
  infertile_count: number;
  manual_review_count?: number;
  fertility_rate: number;
  hatchability_rate: number;
  total_scan_duration_seconds?: number | null;
  elapsed_days?: number;
  milestone_alert?: string;
  candling_status?: 'NOT_CANDLED' | 'PARTIAL' | 'COMPLETED';
}

export interface SessionSummaryItem {
  operator_id?: string | null;
  session_id: string;
  stage: string;
  set_number?: number;
  operator_name: string;
  started_at: string;
  ended_at?: string | null;
  duration_seconds: number | null;
  eggs_per_minute: number | null;
  total_scanned: number;
  fertile_count: number;
  infertile_count: number;
  manual_review_count?: number;
  fertility_rate: number;
  avg_inference_ms: number;
}

export interface BatchAnalyticsResponse {
  batch_id: string;
  batch_code: string;
  breed: DuckBreed;
  incubator_id: string;
  initial_egg_count: number;
  set_date: string;
  target_hatch_date: string;
  current_stage: BatchStage;
  status: BatchStatus;
  elapsed_days: number;
  total_scanned_day_10: number;
  fertile_day_10: number;
  infertile_penoy_day_10: number;
  manual_review_day_10?: number;
  day_10_fertility_rate: number;
  penoy_salvage_value_php: number;
  electricity_saved_php: number;
  projected_duckling_revenue_php: number;
  hatched_count: number;
  unhatched_count: number;
  actual_hatchability_rate: number;
  total_scan_duration_seconds?: number | null;
  sessions: SessionSummaryItem[];
}

export interface FinalizeHatchPayload {
  hatched_count: number;
  unhatched_count?: number;
  notes?: string;
}

export interface Day10OutcomeItem {
  stage_name: string;
  day_marker: number;
  infertile_count: number;
  cull_rate_percentage: number;
  description: string;
}

export interface BreedDay10Outcome {
  breed: string;
  initial_eggs: number;
  day_10_infertile_penoy: number;
  hatched_ducklings: number;
  day_10_cull_rate: number;
  final_hatchability_rate: number;
}

export interface MortalityProgressionResponse {
  day_10_outcome: Day10OutcomeItem;
  breed_breakdown: BreedDay10Outcome[];
}

export interface MilestoneCheckResponse {
  evaluated_batches: number;
  updated_batches: number;
  alerts: Array<{
    batch_id: string;
    batch_code: string;
    elapsed_days: number;
    alert: string;
  }>;
}

export interface BatchForecastResponse {
  batch_id: string;
  batch_code: string;
  breed: DuckBreed;
  initial_egg_count: number;
  elapsed_days: number;
  current_stage: BatchStage;
  status: BatchStatus;
  detected_fertility_rate: number;
  breed_baseline_fertility: number;
  expected_embryo_viability_rate: number;
  predicted_hatched_count: number;
  predicted_hatchability_rate: number;
  predicted_unhatched_count: number;
  penoy_realized_revenue_php: number;
  projected_duckling_revenue_php: number;
  projected_total_revenue_php: number;
  anomaly_status: 'OPTIMAL' | 'WARNING' | 'CRITICAL';
  confidence_level: 'HIGH' | 'MEDIUM' | 'LOW';
  advisory_notes: string[];
}

export interface CandlingSession {
  operator_id?: string | null;
  session_id: string;
  batch_id: string;
  device_id: string;
  stage: 'DAY_10';
  set_number?: number;
  operator_name: string;
  started_at: string;
  ended_at?: string | null;
  duration_seconds: number | null;
  eggs_per_minute: number | null;
  total_scanned: number;
  fertile_count: number;
  infertile_count: number;
  manual_review_count?: number;
  avg_inference_ms: number;
  created_at: string;
}

export interface EggScan {
  scan_id: string;
  session_id: string;
  batch_id: string;
  set_number?: number;
  sequence_number: number;
  final_class: FertilityClass;
  confidence: number;
  inference_ms: number;
  routing_action: RoutingAction;
  cradle_index?: number;
  aspect_ratio?: number;
  vascular_index?: number;
  is_overridden?: boolean;
  override_reason?: string;
  overridden_at?: string;
  thumbnail_url?: string;
  image_url?: string;
  detections: Array<{
    bbox: number[];
    confidence: number;
    class: string;
  }>;
  scanned_at: string;
}

export interface ScanPage {
  items: EggScan[];
  total: number;
  limit: number;
  offset: number;
}

export interface ScanSearchParams {
  batch_id?: string;
  final_class?: FertilityClass;
  confidence?: 'ALL' | 'HIGH' | 'MID' | 'LOW' | 'REVIEW';
  q?: string;
  sort?: 'sequence_number' | 'confidence' | 'inference_ms' | 'scanned_at';
  order?: 'asc' | 'desc';
  limit?: number;
  offset?: number;
}

export interface DeviceTelemetry {
  hostname?: string;
  ip_address?: string;
  edge_url?: string;
  hardware_platform?: string;
  os_version?: string;
  python_version?: string;
  status?: string;
  uptime_seconds?: number;
  camera?: {
    index: number;
    identity: string;
    resolution: string;
    fps: number;
    is_mock: boolean;
    status: string;
  };
  ai_model?: {
    engine_type: string;
    model_version: string;
    confidence_threshold: number;
    sort_confidence: number;
    iou_threshold: number;
    warmup_complete?: boolean;
  };
  iot_rig?: {
    rig_profile: string;
    conveyor_port: string;
    servo_port: string;
    light_port: string;
    is_connected: boolean;
    ports_status?: Record<string, string>;
    holder_steps?: number;
    sorter_steps?: number;
    gate_clearance_steps?: number;
    stepper_speed_us?: number;
    settle_ms?: number;
    hold_ms?: number;
    passage_ms?: number;
    fertile_angle?: number;
    infertile_angle?: number;
    neutral_angle?: number;
    silent_idle_enabled?: boolean;
    board_state?: {
      fault?: string;
      busy?: string;
      sensor?: string;
      light?: string;
      position?: string;
      reference_valid?: string;
    };
  };
  storage?: {
    unsynced_scans: number;
    mode: string;
  };
  active_batch_code?: string;
  active_operator?: string;
  timestamp?: number;
}

export interface EdgeCalibrationPatch {
  holder_steps?: number;
  sorter_steps?: number;
  gate_clearance_steps?: number;
  speed_us?: number;
  settle_ms?: number;
  hold_ms?: number;
  passage_ms?: number;
  neutral_angle?: number;
  fertile_angle?: number;
  infertile_angle?: number;
  reject_lead_ms?: number;
  reject_sweep_ms?: number;
  sort_confidence?: number;
}

export interface CalibrationSyncState {
  revision: number;
  status: 'PENDING' | 'ACCEPTED' | 'DECLINED';
  requested: Record<string, any>;
  requested_by?: string | null;
  requested_at?: string | null;
  responded_by?: string | null;
  responded_at?: string | null;
  response_reason?: string | null;
  applied_calibration?: Record<string, any> | null;
}

export interface ModelTrainingPoint {
  epoch: number;
  map50?: number;
  map50_95?: number;
  precision?: number;
  recall?: number;
  train_box_loss?: number;
  val_box_loss?: number;
  train_cls_loss?: number;
  val_cls_loss?: number;
}

export interface ModelMetrics {
  map50?: number;
  map50_95?: number;
  precision?: number;
  recall?: number;
  f1?: number;
  epochs?: number;
  dataset_summary?: string;
  benchmark_ms?: number;
  training_history?: ModelTrainingPoint[];
}

export interface ModelRelease {
  release_id: string;
  version_tag: string;
  original_filename: string;
  stored_filename: string;
  source_format: 'ONNX' | 'PT_EXPORTED' | string;
  sha256: string;
  file_size_bytes: number;
  input_shape: string;
  precision: string;
  class_names: Record<string, string>;
  metrics: ModelMetrics;
  notes?: string | null;
  artifacts_url?: string | null;
  notebook_url?: string | null;
  uploaded_by?: string | null;
  created_at: string;
}

export interface ModelSyncState {
  revision: number;
  status: 'PENDING' | 'ACCEPTED' | 'DECLINED';
  release_id: string;
  version_tag: string;
  original_filename?: string;
  source_format?: string;
  sha256?: string;
  file_size_bytes?: number;
  precision?: string;
  input_shape?: string;
  metrics?: ModelMetrics;
  notes?: string | null;
  download_path?: string;
  requested_by?: string | null;
  requested_at?: string | null;
  responded_by?: string | null;
  responded_at?: string | null;
  response_reason?: string | null;
}

export interface Device {
  device_id: string;
  device_name: string;
  ip_address?: string;
  hardware_platform: string;
  model_version: string;
  status: DeviceStatus;
  last_heartbeat?: string;
  conveyor_speed_cm_s: number;
  conveyor_dist_cm: number;
  servo_pulse_ms: number;
  edge_url?: string;
  telemetry?: DeviceTelemetry;
  calibration_sync?: CalibrationSyncState | null;
  model_sync?: ModelSyncState | null;
  created_at: string;
}

export interface AnalyticsOverview {
  total_eggs_scanned: number;
  total_fertile: number;
  total_infertile: number;
  overall_fertility_rate: number;
  active_batches_count: number;
  day_10_cull_rate: number;
  total_hatched_ducklings: number;
  overall_hatchability_rate: number;
  average_inference_latency_ms: number;
}

export interface EconomicYield {
  penoy_culled_day_10: number;
  penoy_unit_price_php?: number;
  salvage_revenue_php?: number;
  estimated_penoy_salvage_value_php?: number;
  incubator_energy_saved_kwh?: number;
  energy_savings_php?: number;
  electricity_saved_estimated_php?: number;
  total_economic_benefit_php?: number;
  duckling_sales_projected_php?: number;
  projected_duckling_revenue_php?: number;
}

export interface AuditLog {
  log_id: number;
  user_id?: string;
  operator_name?: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, any>;
  ip_address?: string;
  severity: 'INFO' | 'WARNING' | 'SECURITY';
  created_at: string;
}

export type NotificationCategory =
  | 'MILESTONE'
  | 'REVIEW'
  | 'DEVICE'
  | 'DEFECT'
  | 'ACCOUNTABILITY'
  | 'ADAPT';
export type NotificationSeverity = 'info' | 'warning' | 'error';

export interface NotificationItem {
  notification_id: string;
  category: NotificationCategory;
  severity: NotificationSeverity;
  title: string;
  message: string;
  href: string;
  entity_id?: string | null;
  created_at: string;
  is_read: boolean;
}

export interface NotificationFeedResponse {
  items: NotificationItem[];
  unread_count: number;
  total_count: number;
  generated_at: string;
}
