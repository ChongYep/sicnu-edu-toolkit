import { invoke } from "@tauri-apps/api/core";
import type {
  CasLoginOutcome,
  Course,
  ExtraCourse,
  InitialExporterData,
  LoginSuccessInfo,
  MfaSendResult,
  WidgetPrefs,
  WidgetSnapshotDto,
} from "./types";

export const api = {
  getWidgetState: () => invoke<WidgetSnapshotDto>("get_widget_state"),
  syncSchedule: () => invoke<WidgetSnapshotDto>("sync_schedule"),
  startScheduleLogin: () => invoke<WidgetSnapshotDto>("start_schedule_login"),
  saveManualCookie: (cookie: string) =>
    invoke<WidgetSnapshotDto>("save_manual_cookie", { cookie }),
  selectSemester: (semesterId: number) =>
    invoke<WidgetSnapshotDto>("select_semester", { semesterId }),
  toggleCancelCourse: (dayIso: string, course: Course) =>
    invoke<WidgetSnapshotDto>("toggle_cancel_course", { dayIso, course }),
  addExtraCourse: (dayIso: string, extra: ExtraCourse) =>
    invoke<WidgetSnapshotDto>("add_extra_course", { dayIso, extra }),
  removeExtraCourse: (dayIso: string, index: number) =>
    invoke<WidgetSnapshotDto>("remove_extra_course", { dayIso, index }),
  updateWidgetPrefs: (prefs: WidgetPrefs, autostartEnable?: boolean) =>
    invoke<WidgetSnapshotDto>("update_widget_prefs", {
      prefs,
      autostartEnable: autostartEnable ?? null,
    }),
  openExporterWindow: () => invoke<void>("open_exporter_window"),
  quitApp: () => invoke<void>("quit_app"),

  getExporterInit: () => invoke<InitialExporterData>("get_exporter_init"),
  casLoginPassword: (
    username: string,
    password: string,
    captcha: string,
    remember: boolean
  ) =>
    invoke<CasLoginOutcome>("cas_login_password", {
      username,
      password,
      captcha,
      remember,
    }),
  casRefreshCaptcha: () => invoke<string | null>("cas_refresh_captcha"),
  casMfaSendCode: (reAuthType: string) =>
    invoke<MfaSendResult>("cas_mfa_send_code", { reAuthType }),
  casMfaSubmitCode: (
    reAuthType: string,
    code: string,
    trustDevice: boolean,
    username: string,
    password: string,
    remember: boolean
  ) =>
    invoke<LoginSuccessInfo>("cas_mfa_submit_code", {
      reAuthType,
      code,
      trustDevice,
      username,
      password,
      remember,
    }),
  casBrowserLogin: (
    usernameHint: string,
    passwordHint: string,
    remember: boolean
  ) =>
    invoke<LoginSuccessInfo>("cas_browser_login", {
      usernameHint,
      passwordHint,
      remember,
    }),
  casLogout: () => invoke<void>("cas_logout"),
  exportReportPdf: (params: {
    reportId: string;
    term: string;
    outputPdf: string;
    landscape: boolean;
    watermark: boolean;
    printBg: boolean;
    autoOpen: boolean;
  }) => invoke<string>("export_report_pdf", params),
  openPathInShell: (path: string) => invoke<void>("open_path_in_shell", { path }),
  pickExportFolder: (initial: string) =>
    invoke<string | null>("pick_export_folder", { initial }),
};
