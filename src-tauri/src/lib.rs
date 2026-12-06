//! Unified Tauri v2 backend exposing SICNU schedule widget + CAS/PDF exporter commands & system tray.

pub mod autostart;
pub mod cas_pdf;
pub mod cdp;
pub mod dpapi;
pub mod jwcxk;
pub mod pdf_render;
pub mod schedule;
pub mod storage;

use crate::cas_pdf::{
    CasLoginOutcome, LoginSuccessInfo, ReportItem, SicnuPdfClient, REPORT_CATALOG,
};
use crate::jwcxk::FetchError;
use crate::schedule::{
    parse_snapshot, segment_key, semester_weeks, Course, ExtraCourse, OverridesMap, ScheduleData,
    SemesterInfo,
};
use chrono::Local;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::Arc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, PhysicalSize, WindowEvent};
use tokio::sync::Mutex;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WidgetConfig {
    pub semester: SemesterInfo,
    #[serde(default = "default_sync_interval")]
    pub sync_interval_sec: u64,
}

fn default_sync_interval() -> u64 {
    300
}

impl Default for WidgetConfig {
    fn default() -> Self {
        Self {
            semester: SemesterInfo::default(),
            sync_interval_sec: 300,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WidgetPrefs {
    #[serde(default = "default_view")]
    pub view: String,
    #[serde(default = "default_opacity")]
    pub opacity: f64,
    #[serde(default = "default_true")]
    pub topmost: bool,
    #[serde(default = "default_theme")]
    pub theme: String,
}

fn default_view() -> String {
    "today".to_string()
}
fn default_opacity() -> f64 {
    1.0
}
fn default_true() -> bool {
    true
}
fn default_theme() -> String {
    "light".to_string()
}

impl Default for WidgetPrefs {
    fn default() -> Self {
        Self {
            view: default_view(),
            opacity: default_opacity(),
            topmost: true,
            theme: default_theme(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SessionFile {
    #[serde(default)]
    pub cookie: String,
    #[serde(default)]
    pub saved_at: String,
    #[serde(default)]
    pub via: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct LoginCooldown {
    #[serde(default)]
    pub recover_until: u64,
}

#[derive(Debug, Clone, Serialize)]
pub struct WidgetSnapshotDto {
    pub config: WidgetConfig,
    pub prefs: WidgetPrefs,
    pub schedule: Option<ScheduleData>,
    pub overrides: OverridesMap,
    pub semesters: Vec<SemesterInfo>,
    pub status: String,
    pub error: String,
    pub busy: bool,
    pub login_open: bool,
    pub last_sync: String,
    pub autostart: bool,
    pub edge_ready: bool,
}

pub struct WidgetRuntime {
    pub config: WidgetConfig,
    pub prefs: WidgetPrefs,
    pub schedule: Option<ScheduleData>,
    pub overrides: OverridesMap,
    pub semesters: Vec<SemesterInfo>,
    pub session: SessionFile,
    pub status: String,
    pub error: String,
    pub busy: bool,
    pub login_open: bool,
    pub last_sync: String,
    pub recover_until: u64,
}

impl WidgetRuntime {
    fn load() -> Self {
        let dir = storage::app_data_dir();
        let config: WidgetConfig = storage::load_json(&dir.join("config.json")).unwrap_or_default();
        let prefs: WidgetPrefs = storage::load_json(&dir.join("state.json")).unwrap_or_default();
        let mut schedule: Option<ScheduleData> = storage::load_json(&dir.join("schedule.json"));
        if let Some(s) = schedule.as_mut() {
            schedule::assign_course_colors(&mut s.courses);
        }
        let overrides: OverridesMap =
            storage::load_json(&dir.join("overrides.json")).unwrap_or_default();
        let semesters: Vec<SemesterInfo> =
            storage::load_json(&dir.join("semesters.json")).unwrap_or_default();
        let session: SessionFile =
            storage::load_json(&dir.join("session.json")).unwrap_or_default();
        let cooldown: LoginCooldown =
            storage::load_json(&dir.join("login_state.json")).unwrap_or_default();
        let last_sync = schedule
            .as_ref()
            .map(|s| s.meta.synced_at.clone())
            .unwrap_or_default();
        let now = epoch_secs();
        let (status, error) = if cooldown.recover_until > now {
            (
                "expired".to_string(),
                "登录已失效，请右键「登录（小窗内）」".to_string(),
            )
        } else if schedule.is_some() {
            ("ok".to_string(), String::new())
        } else {
            ("never".to_string(), String::new())
        };
        Self {
            config,
            prefs,
            schedule,
            overrides,
            semesters,
            session,
            status,
            error,
            busy: false,
            login_open: false,
            last_sync,
            recover_until: cooldown.recover_until,
        }
    }

    fn dto(&self) -> WidgetSnapshotDto {
        WidgetSnapshotDto {
            config: self.config.clone(),
            prefs: self.prefs.clone(),
            schedule: self.schedule.clone(),
            overrides: self.overrides.clone(),
            semesters: self.semesters.clone(),
            status: self.status.clone(),
            error: self.error.clone(),
            busy: self.busy,
            login_open: self.login_open,
            last_sync: self.last_sync.clone(),
            autostart: autostart::is_enabled(),
            edge_ready: storage::edge_schedule_profile_dir().join("Default").is_dir(),
        }
    }
}

pub struct AppState {
    pub widget: Arc<Mutex<WidgetRuntime>>,
    pub pdf: Arc<Mutex<SicnuPdfClient>>,
    pub sync_guard: Arc<Mutex<()>>,
}

fn epoch_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn emit_widget(app: &AppHandle, dto: &WidgetSnapshotDto) {
    let _ = app.emit("widget-updated", dto);
}

fn extract_session_val(cookie: &str) -> String {
    cookie
        .split(';')
        .map(str::trim)
        .find_map(|p| p.strip_prefix("SESSION=").map(str::to_string))
        .unwrap_or_default()
}

fn save_session_file(cookie: &str, via: &str) -> SessionFile {
    let dir = storage::app_data_dir();
    let sf = SessionFile {
        cookie: cookie.to_string(),
        saved_at: Local::now().format("%Y-%m-%dT%H:%M:%S").to_string(),
        via: via.to_string(),
    };
    let _ = storage::save_json(&dir.join("session.json"), &sf);
    let _ = storage::save_json(
        &dir.join("login_state.json"),
        &LoginCooldown { recover_until: 0 },
    );
    sf
}

async fn perform_sync(app: AppHandle, widget: Arc<Mutex<WidgetRuntime>>, guard: Arc<Mutex<()>>) {
    let Ok(_lock) = guard.try_lock() else {
        return;
    };

    let (mut cookie, sem, known_dead, recover_until, login_open) = {
        let mut w = widget.lock().await;
        if w.login_open {
            return;
        }
        w.busy = true;
        let dto = w.dto();
        emit_widget(&app, &dto);
        (
            w.session.cookie.trim().to_string(),
            w.config.semester.clone(),
            w.status == "expired",
            w.recover_until,
            w.login_open,
        )
    };
    if login_open {
        return;
    }

    let profile = storage::edge_schedule_profile_dir();
    let mut via = "cookie";
    let mut new_recover_until = recover_until;

    if cookie.is_empty() && !known_dead && epoch_secs() >= recover_until {
        let old_val = extract_session_val(&cookie);
        if let Some(h) = jwcxk::capture_headless(&profile, sem.id, &old_val).await {
            cookie = h;
            via = "headless";
            let sf = save_session_file(&cookie, via);
            let mut w = widget.lock().await;
            w.session = sf;
            w.recover_until = 0;
        } else if profile.join("Default").is_dir() {
            new_recover_until = epoch_secs() + 300;
            let _ = storage::save_json(
                &storage::app_data_dir().join("login_state.json"),
                &LoginCooldown {
                    recover_until: new_recover_until,
                },
            );
        }
    }

    let outcome: Result<(serde_json::Value, SemesterInfo, &str, String), FetchError> = async {
        if cookie.is_empty() {
            return Err(FetchError::SessionExpired(
                "登录已失效，请右键或点击设置登录".to_string(),
            ));
        }

        let try_fetch = |ck: &str, s: &SemesterInfo| {
            let ck_s = ck.to_string();
            let s_c = s.clone();
            async move {
                match jwcxk::fetch_snapshot(&ck_s, s_c.id).await {
                    Ok(snap) => Ok((snap, s_c)),
                    Err(FetchError::SessionExpired(_)) => {
                        if let Some(found) = jwcxk::discover_semester(&ck_s).await {
                            if found.id != s_c.id {
                                let snap = jwcxk::fetch_snapshot(&ck_s, found.id).await?;
                                return Ok((snap, found));
                            }
                        }
                        Err(FetchError::SessionExpired("会话已过期".to_string()))
                    }
                    Err(e) => Err(e),
                }
            }
        };

        match try_fetch(&cookie, &sem).await {
            Ok((snap, found_sem)) => Ok((snap, found_sem, via, cookie)),
            Err(FetchError::SessionExpired(_)) if !known_dead && epoch_secs() >= new_recover_until => {
                let old_val = extract_session_val(&cookie);
                if let Some(fresh) = jwcxk::capture_headless(&profile, sem.id, &old_val).await {
                    let sf = save_session_file(&fresh, "headless");
                    {
                        let mut w = widget.lock().await;
                        w.session = sf;
                        w.recover_until = 0;
                    }
                    let (snap, found_sem) = try_fetch(&fresh, &sem).await?;
                    Ok((snap, found_sem, "headless", fresh))
                } else {
                    new_recover_until = epoch_secs() + 300;
                    let _ = storage::save_json(
                        &storage::app_data_dir().join("login_state.json"),
                        &LoginCooldown {
                            recover_until: new_recover_until,
                        },
                    );
                    Err(FetchError::SessionExpired("登录已失效，请重新登录".to_string()))
                }
            }
            Err(e) => Err(e),
        }
    }
    .await;

    match outcome {
        Ok((snap, found_sem, used_via, active_cookie)) => {
            let mut sem_merged = found_sem;
            if !sem_merged.start.is_empty() && !sem_merged.end.is_empty() {
                sem_merged.total_weeks = semester_weeks(&sem_merged.start, &sem_merged.end);
            }
            let fetched_sems = jwcxk::fetch_semesters(&active_cookie).await.ok();
            let parsed_res = parse_snapshot(&snap, Some(&sem_merged));
            let dir = storage::app_data_dir();

            let mut w = widget.lock().await;
            w.busy = false;
            match parsed_res {
                Ok(mut parsed) => {
                    parsed.meta.source = used_via.to_string();
                    w.last_sync = parsed.meta.synced_at.clone();
                    w.config.semester = sem_merged;
                    w.schedule = Some(parsed.clone());
                    w.status = "ok".to_string();
                    w.error.clear();
                    if let Some(sems) = fetched_sems {
                        if !sems.is_empty() {
                            w.semesters = sems.clone();
                            let _ = storage::save_json(&dir.join("semesters.json"), &sems);
                        }
                    }
                    let _ = storage::save_json(&dir.join("schedule.json"), &parsed);
                    let _ = storage::save_json(&dir.join("config.json"), &w.config);
                }
                Err(e) => {
                    w.status = "error".to_string();
                    w.error = e;
                }
            }
            let dto = w.dto();
            emit_widget(&app, &dto);
        }
        Err(err) => {
            let mut w = widget.lock().await;
            w.busy = false;
            w.recover_until = new_recover_until;
            match err {
                FetchError::SessionExpired(msg) => {
                    w.status = "expired".to_string();
                    w.error = msg;
                }
                FetchError::Sync(msg) => {
                    w.status = "error".to_string();
                    w.error = msg;
                }
            }
            let dto = w.dto();
            emit_widget(&app, &dto);
        }
    }
}

// ------------------------------------------------------------ Widget Tauri Commands

#[tauri::command]
async fn get_widget_state(state: tauri::State<'_, AppState>) -> Result<WidgetSnapshotDto, String> {
    let w = state.widget.lock().await;
    Ok(w.dto())
}

#[tauri::command]
async fn sync_schedule(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
) -> Result<WidgetSnapshotDto, String> {
    let w_arc = Arc::clone(&state.widget);
    let g_arc = Arc::clone(&state.sync_guard);
    perform_sync(app, w_arc, g_arc).await;
    let w = state.widget.lock().await;
    Ok(w.dto())
}

#[tauri::command]
async fn start_schedule_login(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
) -> Result<WidgetSnapshotDto, String> {
    let (sem_id, old_val) = {
        let mut w = state.widget.lock().await;
        if w.login_open {
            return Ok(w.dto());
        }
        w.login_open = true;
        w.status = "login".to_string();
        let dto = w.dto();
        emit_widget(&app, &dto);
        (w.config.semester.id, extract_session_val(&w.session.cookie))
    };

    let profile = storage::edge_schedule_profile_dir();
    let res = jwcxk::interactive_schedule_login(&profile, sem_id, &old_val).await;

    {
        let mut w = state.widget.lock().await;
        w.login_open = false;
        match res {
            Ok(header) => {
                w.session = save_session_file(&header, "browser");
                w.recover_until = 0;
                w.status = "ok".to_string();
                w.error.clear();
            }
            Err(e) => {
                if !e.contains("已关闭") || w.session.cookie.is_empty() {
                    w.status = "error".to_string();
                    w.error = e;
                } else {
                    w.status = if w.schedule.is_some() { "ok" } else { "never" }.to_string();
                }
            }
        }
        let dto = w.dto();
        emit_widget(&app, &dto);
    }

    let w_arc = Arc::clone(&state.widget);
    let g_arc = Arc::clone(&state.sync_guard);
    perform_sync(app, w_arc, g_arc).await;
    let w = state.widget.lock().await;
    Ok(w.dto())
}

#[tauri::command]
async fn save_manual_cookie(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
    cookie: String,
) -> Result<WidgetSnapshotDto, String> {
    let mut cleaned = cookie.trim().to_string();
    if let Some((k, v)) = cleaned.split_once(':') {
        if k.trim().eq_ignore_ascii_case("cookie") {
            cleaned = v.trim().to_string();
        }
    }
    cleaned = cleaned.split_whitespace().collect::<Vec<_>>().join(" ");
    if cleaned.is_empty() {
        return Err("Cookie 不能为空".to_string());
    }
    {
        let mut w = state.widget.lock().await;
        w.session = save_session_file(&cleaned, "manual");
        w.recover_until = 0;
        w.status = "ok".to_string();
        w.error.clear();
        let dto = w.dto();
        emit_widget(&app, &dto);
    }
    let w_arc = Arc::clone(&state.widget);
    let g_arc = Arc::clone(&state.sync_guard);
    perform_sync(app, w_arc, g_arc).await;
    let w = state.widget.lock().await;
    Ok(w.dto())
}

#[tauri::command]
async fn select_semester(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
    semester_id: i64,
) -> Result<WidgetSnapshotDto, String> {
    {
        let mut w = state.widget.lock().await;
        let found = w
            .semesters
            .iter()
            .find(|s| s.id == semester_id)
            .cloned()
            .ok_or_else(|| "未找到该学期".to_string())?;
        let mut sem = found;
        sem.total_weeks = semester_weeks(&sem.start, &sem.end);
        w.config.semester = sem;
        let _ = storage::save_json(&storage::app_data_dir().join("config.json"), &w.config);
        let dto = w.dto();
        emit_widget(&app, &dto);
    }
    let w_arc = Arc::clone(&state.widget);
    let g_arc = Arc::clone(&state.sync_guard);
    perform_sync(app, w_arc, g_arc).await;
    let w = state.widget.lock().await;
    Ok(w.dto())
}

#[tauri::command]
async fn toggle_cancel_course(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
    day_iso: String,
    course: Course,
) -> Result<WidgetSnapshotDto, String> {
    let mut w = state.widget.lock().await;
    let seg = segment_key(&course);
    let entry = w.overrides.entry(day_iso.clone()).or_default();
    if let Some(pos) = entry.cancelled.iter().position(|x| x == &seg) {
        entry.cancelled.remove(pos);
    } else {
        entry.cancelled.push(seg);
    }
    if entry.cancelled.is_empty() && entry.extra.is_empty() {
        w.overrides.remove(&day_iso);
    }
    let _ = storage::save_json(&storage::app_data_dir().join("overrides.json"), &w.overrides);
    let dto = w.dto();
    emit_widget(&app, &dto);
    Ok(dto)
}

#[tauri::command]
async fn add_extra_course(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
    day_iso: String,
    extra: ExtraCourse,
) -> Result<WidgetSnapshotDto, String> {
    let mut w = state.widget.lock().await;
    let entry = w.overrides.entry(day_iso).or_default();
    entry.extra.push(extra);
    let _ = storage::save_json(&storage::app_data_dir().join("overrides.json"), &w.overrides);
    let dto = w.dto();
    emit_widget(&app, &dto);
    Ok(dto)
}

#[tauri::command]
async fn remove_extra_course(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
    day_iso: String,
    index: usize,
) -> Result<WidgetSnapshotDto, String> {
    let mut w = state.widget.lock().await;
    if let Some(entry) = w.overrides.get_mut(&day_iso) {
        if index < entry.extra.len() {
            entry.extra.remove(index);
        }
        if entry.cancelled.is_empty() && entry.extra.is_empty() {
            w.overrides.remove(&day_iso);
        }
    }
    let _ = storage::save_json(&storage::app_data_dir().join("overrides.json"), &w.overrides);
    let dto = w.dto();
    emit_widget(&app, &dto);
    Ok(dto)
}

#[tauri::command]
async fn update_widget_prefs(
    app: AppHandle,
    state: tauri::State<'_, AppState>,
    prefs: WidgetPrefs,
    autostart_enable: Option<bool>,
) -> Result<WidgetSnapshotDto, String> {
    if let Some(enable) = autostart_enable {
        autostart::set_enabled(enable)?;
    }
    if let Some(win) = app.get_webview_window("widget") {
        let _ = win.set_always_on_top(prefs.topmost);
        let size = if prefs.view == "week" {
            PhysicalSize::new(780, 650)
        } else {
            PhysicalSize::new(396, 648)
        };
        let _ = win.set_size(tauri::Size::Physical(size));
    }
    let mut w = state.widget.lock().await;
    w.prefs = prefs;
    let _ = storage::save_json(&storage::app_data_dir().join("state.json"), &w.prefs);
    let dto = w.dto();
    emit_widget(&app, &dto);
    Ok(dto)
}

#[tauri::command]
async fn open_exporter_window(app: AppHandle) -> Result<(), String> {
    if let Some(win) = app.get_webview_window("exporter") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_focus();
    }
    Ok(())
}

#[tauri::command]
async fn quit_app(app: AppHandle) {
    app.exit(0);
}

// ------------------------------------------------------------ PDF Exporter Tauri Commands

#[derive(Debug, Serialize)]
pub struct InitialExporterData {
    pub username: String,
    pub password: String,
    pub default_out_dir: String,
    pub catalog: Vec<ReportItem>,
}

#[tauri::command]
async fn get_exporter_init() -> InitialExporterData {
    let (username, password) = cas_pdf::load_credentials();
    InitialExporterData {
        username,
        password,
        default_out_dir: storage::default_export_dir().to_string_lossy().to_string(),
        catalog: REPORT_CATALOG.to_vec(),
    }
}

#[tauri::command]
async fn cas_login_password(
    state: tauri::State<'_, AppState>,
    username: String,
    password: String,
    captcha: String,
    remember: bool,
) -> Result<CasLoginOutcome, String> {
    let outcome = {
        let mut cli = state.pdf.lock().await;
        cli.login_with_password(&username, &password, &captcha).await?
    };
    if matches!(outcome, CasLoginOutcome::Ok { .. }) {
        if remember && !username.trim().is_empty() && !password.is_empty() {
            let _ = cas_pdf::save_credentials(username.trim(), &password);
        } else if !remember {
            cas_pdf::clear_credentials();
        }
    }
    Ok(outcome)
}

#[tauri::command]
async fn cas_refresh_captcha(state: tauri::State<'_, AppState>) -> Result<Option<String>, String> {
    let cli = state.pdf.lock().await;
    Ok(cli.fetch_captcha_image_b64().await)
}

#[derive(Debug, Serialize)]
pub struct MfaSendResult {
    pub message: String,
    pub countdown_sec: u64,
}

#[tauri::command]
async fn cas_mfa_send_code(
    state: tauri::State<'_, AppState>,
    re_auth_type: String,
) -> Result<MfaSendResult, String> {
    let mut cli = state.pdf.lock().await;
    let (message, countdown_sec) = cli.mfa_send_code(&re_auth_type).await?;
    Ok(MfaSendResult {
        message,
        countdown_sec,
    })
}

#[tauri::command]
async fn cas_mfa_submit_code(
    state: tauri::State<'_, AppState>,
    re_auth_type: String,
    code: String,
    trust_device: bool,
    username: String,
    password: String,
    remember: bool,
) -> Result<LoginSuccessInfo, String> {
    let info = {
        let mut cli = state.pdf.lock().await;
        cli.mfa_submit_code(&re_auth_type, &code, trust_device)
            .await?
    };
    if remember && !username.trim().is_empty() && !password.is_empty() {
        let _ = cas_pdf::save_credentials(username.trim(), &password);
    } else if !remember {
        cas_pdf::clear_credentials();
    }
    Ok(info)
}

#[tauri::command]
async fn cas_browser_login(
    state: tauri::State<'_, AppState>,
    username_hint: String,
    password_hint: String,
    remember: bool,
) -> Result<LoginSuccessInfo, String> {
    let (cookies, landed_url) = cas_pdf::interactive_browser_login().await?;
    let info = {
        let mut cli = state.pdf.lock().await;
        cli.inject_cookies(cookies, &username_hint, &landed_url).await?
    };
    if remember && !info.username.is_empty() && !password_hint.is_empty() {
        let _ = cas_pdf::save_credentials(&info.username, &password_hint);
    }
    Ok(info)
}

#[tauri::command]
async fn cas_logout(state: tauri::State<'_, AppState>) -> Result<(), String> {
    let mut cli = state.pdf.lock().await;
    cli.reset();
    Ok(())
}

#[tauri::command]
async fn export_report_pdf(
    state: tauri::State<'_, AppState>,
    report_id: String,
    term: String,
    output_pdf: String,
    landscape: bool,
    watermark: bool,
    print_bg: bool,
    auto_open: bool,
) -> Result<String, String> {
    let item = REPORT_CATALOG
        .iter()
        .find(|r| r.id == report_id)
        .cloned()
        .ok_or_else(|| "未知报表类型".to_string())?;

    let clean_html = {
        let mut cli = state.pdf.lock().await;
        let (page_url, raw_html) = cli.fetch_report_html(&item, &term).await?;
        let low = page_url.to_lowercase();
        if low.contains("authserver/login") || low.contains("caslogin.aspx") {
            return Err("教务登录会话已超时，请退出后重新登录".to_string());
        }
        if low.contains("error.aspx") {
            return Err(cas_pdf::extract_jwc_error(&page_url, &raw_html));
        }
        pdf_render::prepare_printable_html(&cli, &page_url, &raw_html, watermark, landscape).await
    };

    let pdf_path =
        pdf_render::render_html_to_pdf(clean_html, &PathBuf::from(&output_pdf), landscape, print_bg)
            .await?;

    if auto_open {
        let _ = open_path_in_shell(pdf_path.clone()).await;
    }
    Ok(pdf_path)
}

#[tauri::command]
async fn open_path_in_shell(path: String) -> Result<(), String> {
    if PathBuf::from(&path).is_dir() || !path.to_lowercase().ends_with(".pdf") {
        let _ = std::fs::create_dir_all(&path);
    }
    #[cfg(windows)]
    {
        let mut cmd = std::process::Command::new("cmd");
        cmd.args(["/C", "start", "", &path]);
        cmd.creation_flags(0x08000000);
        cmd.spawn().map_err(|e| format!("打开失败：{e}"))?;
    }
    Ok(())
}

#[tauri::command]
async fn pick_export_folder(initial: String) -> Result<Option<String>, String> {
    tokio::task::spawn_blocking(move || {
        #[cfg(windows)]
        {
            let esc = initial.replace('\'', "''");
            let ps = format!(
                "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description='选择 PDF 保存目录'; $d.SelectedPath='{esc}'; if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {{ Write-Output $d.SelectedPath }}"
            );
            let mut cmd = std::process::Command::new("powershell");
            cmd.args(["-STA", "-NoProfile", "-NonInteractive", "-Command", &ps]);
            cmd.creation_flags(0x08000000);
            let out = cmd.output().map_err(|e| format!("打开目录选择器失败：{e}"))?;
            let chosen = String::from_utf8_lossy(&out.stdout).trim().to_string();
            if chosen.is_empty() {
                Ok(None)
            } else {
                Ok(Some(chosen))
            }
        }
        #[cfg(not(windows))]
        Ok(Some(initial))
    })
    .await
    .map_err(|e| e.to_string())?
}

// ------------------------------------------------------------ App Bootstrap

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[cfg(windows)]
    {
        use windows_sys::Win32::Foundation::{GetLastError, ERROR_ALREADY_EXISTS};
        use windows_sys::Win32::System::Threading::CreateMutexW;
        let name: Vec<u16> = "Local\\SicnuEduToolkitV2Mutex\0"
            .encode_utf16()
            .collect();
        unsafe {
            let h = CreateMutexW(std::ptr::null(), 0, name.as_ptr());
            if h == std::ptr::null_mut() || GetLastError() == ERROR_ALREADY_EXISTS {
                return;
            }
        }
    }

    let widget_rt = Arc::new(Mutex::new(WidgetRuntime::load()));
    let pdf_client = Arc::new(Mutex::new(SicnuPdfClient::new()));
    let sync_guard = Arc::new(Mutex::new(()));

    tauri::Builder::default()
        .manage(AppState {
            widget: Arc::clone(&widget_rt),
            pdf: pdf_client,
            sync_guard: Arc::clone(&sync_guard),
        })
        .invoke_handler(tauri::generate_handler![
            get_widget_state,
            sync_schedule,
            start_schedule_login,
            save_manual_cookie,
            select_semester,
            toggle_cancel_course,
            add_extra_course,
            remove_extra_course,
            update_widget_prefs,
            open_exporter_window,
            quit_app,
            get_exporter_init,
            cas_login_password,
            cas_refresh_captcha,
            cas_mfa_send_code,
            cas_mfa_submit_code,
            cas_browser_login,
            cas_logout,
            export_report_pdf,
            open_path_in_shell,
            pick_export_folder,
        ])
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .setup(move |app| {
            // Apply initial widget geometry / always-on-top preferences
            let handle = app.handle().clone();
            let w_setup = Arc::clone(&widget_rt);
            let g_setup = Arc::clone(&sync_guard);

            if let Ok(rt) = w_setup.try_lock() {
                if let Some(win) = app.get_webview_window("widget") {
                    let _ = win.set_always_on_top(rt.prefs.topmost);
                    let size = if rt.prefs.view == "week" {
                        PhysicalSize::new(780, 650)
                    } else {
                        PhysicalSize::new(396, 648)
                    };
                    let _ = win.set_size(tauri::Size::Physical(size));
                }
            }

            // Build System Tray
            let m_show = MenuItem::with_id(app, "show_widget", "显示课表小窗", true, None::<&str>)?;
            let m_pdf = MenuItem::with_id(app, "open_exporter", "打开教务 PDF 导出", true, None::<&str>)?;
            let m_sync = MenuItem::with_id(app, "sync_now", "立即同步课表", true, None::<&str>)?;
            let m_quit = MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&m_show, &m_pdf, &m_sync, &m_quit])?;

            if let Some(icon) = app.default_window_icon().cloned() {
                let _tray = TrayIconBuilder::with_id("main-tray")
                    .icon(icon)
                    .tooltip("川师教务工具箱")
                    .menu(&menu)
                    .show_menu_on_left_click(false)
                    .on_tray_icon_event(|tray, event| {
                        if let TrayIconEvent::Click {
                            button: MouseButton::Left,
                            button_state: MouseButtonState::Up,
                            ..
                        } = event
                        {
                            let app = tray.app_handle();
                            if let Some(win) = app.get_webview_window("widget") {
                                if win.is_visible().unwrap_or(false) {
                                    let _ = win.hide();
                                } else {
                                    let _ = win.unminimize();
                                    let _ = win.show();
                                    let _ = win.set_focus();
                                }
                            }
                        }
                    })
                    .on_menu_event(|app, event| match event.id.as_ref() {
                        "show_widget" => {
                            if let Some(win) = app.get_webview_window("widget") {
                                let _ = win.unminimize();
                                let _ = win.show();
                                let _ = win.set_focus();
                            }
                        }
                        "open_exporter" => {
                            if let Some(win) = app.get_webview_window("exporter") {
                                let _ = win.unminimize();
                                let _ = win.show();
                                let _ = win.set_focus();
                            }
                        }
                        "sync_now" => {
                            let state = app.state::<AppState>();
                            let w_c = Arc::clone(&state.widget);
                            let g_c = Arc::clone(&state.sync_guard);
                            let app_c = app.clone();
                            tauri::async_runtime::spawn(async move {
                                perform_sync(app_c, w_c, g_c).await;
                            });
                        }
                        "quit" => {
                            app.exit(0);
                        }
                        _ => {}
                    })
                    .build(app)?;
            }

            // Initial background sync + 5-minute polling loop
            tauri::async_runtime::spawn(async move {
                let should_initial = {
                    let rt = w_setup.lock().await;
                    !rt.session.cookie.is_empty()
                        || storage::edge_schedule_profile_dir().join("Default").is_dir()
                };
                if should_initial {
                    perform_sync(handle.clone(), Arc::clone(&w_setup), Arc::clone(&g_setup)).await;
                }
                let interval = {
                    let rt = w_setup.lock().await;
                    rt.config.sync_interval_sec.max(60)
                };
                let mut ticker = tokio::time::interval(Duration::from_secs(interval));
                ticker.tick().await;
                loop {
                    ticker.tick().await;
                    let has_cookie = !w_setup.lock().await.session.cookie.is_empty();
                    if has_cookie {
                        perform_sync(handle.clone(), Arc::clone(&w_setup), Arc::clone(&g_setup)).await;
                    }
                }
            });

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
