export interface SemesterInfo {
  id: number;
  name: string;
  start: string;
  end: string;
  total_weeks: number;
}

export interface StudentProfile {
  name: string;
  id: string;
  major: string;
  class: string;
  department: string;
  grade: string;
}

export interface Period {
  no: number;
  start: number;
  end: number;
  name: string;
  part: string;
}

export interface Course {
  lesson_id: number | null;
  name: string;
  teacher: string;
  room: string;
  building: string;
  campus: string;
  day: number;
  start_period: number;
  end_period: number;
  start: number;
  end: number;
  weeks: number[];
  weeks_text: string;
  credits: number | null;
  type: string;
  color: string;
  extra: boolean;
  extra_idx: number | null;
}

export interface ScheduleData {
  meta: {
    student: StudentProfile;
    semester: SemesterInfo;
    synced_at: string;
    source: string;
  };
  periods: Period[];
  courses: Course[];
}

export interface ExtraCourse {
  name: string;
  room: string;
  start: string;
  end: string;
  teacher: string;
}

export interface DayOverride {
  cancelled: string[];
  extra: ExtraCourse[];
}

export type OverridesMap = Record<string, DayOverride>;

export interface WidgetPrefs {
  view: "today" | "week" | string;
  opacity: number;
  topmost: boolean;
  theme: "light" | "pastel" | "dark" | string;
}

export interface WidgetSnapshotDto {
  config: {
    semester: SemesterInfo;
    sync_interval_sec: number;
  };
  prefs: WidgetPrefs;
  schedule: ScheduleData | null;
  overrides: OverridesMap;
  semesters: SemesterInfo[];
  status: string;
  error: string;
  busy: boolean;
  login_open: boolean;
  last_sync: string;
  autostart: boolean;
  edge_ready: boolean;
}

export interface ReportItem {
  id: string;
  group: string;
  name: string;
  desc: string;
  path: string;
  uses_term: boolean;
  landscape: boolean;
  watermark: boolean;
}

export interface TermOption {
  value: string;
  label: string;
}

export interface LoginSuccessInfo {
  username: string;
  name: string;
  terms: TermOption[];
  default_term: string;
}

export interface MfaMethod {
  id: string;
  label: string;
}

export type CasLoginOutcome =
  | { status: "ok"; info: LoginSuccessInfo }
  | {
      status: "captcha";
      message: string;
      image_base64: string | null;
      slider: boolean;
    }
  | {
      status: "mfa";
      message: string;
      methods: MfaMethod[];
      current_type: string;
      student_name: string;
    };

export interface InitialExporterData {
  username: string;
  password: string;
  default_out_dir: string;
  catalog: ReportItem[];
}

export interface MfaSendResult {
  message: string;
  countdown_sec: number;
}
