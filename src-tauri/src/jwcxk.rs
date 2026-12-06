//! Direct HTTP/CDP client for SICNU schedule portal (`jwcxk.sicnu.edu.cn`).

use crate::cdp;
use crate::schedule::{semester_weeks, SemesterInfo};
use chrono::Local;
use regex::Regex;
use serde_json::Value;
use std::collections::HashSet;
use std::path::Path;
use std::time::{Duration, Instant};

pub const HOST: &str = "https://jwcxk.sicnu.edu.cn";
pub const BASE: &str = "https://jwcxk.sicnu.edu.cn/student";
pub const SSO_URL: &str = "https://jwcxk.sicnu.edu.cn/student/sso/login";
pub const COURSE_TABLE_URL: &str = "https://jwcxk.sicnu.edu.cn/student/for-std/course-table";
pub const UA: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36 Edg/136.0.0.0";

#[derive(Debug)]
pub enum FetchError {
    SessionExpired(String),
    Sync(String),
}

impl std::fmt::Display for FetchError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            FetchError::SessionExpired(s) => write!(f, "{s}"),
            FetchError::Sync(s) => write!(f, "{s}"),
        }
    }
}

fn build_client() -> Result<reqwest::Client, FetchError> {
    reqwest::Client::builder()
        .timeout(Duration::from_secs(20))
        .build()
        .map_err(|e| FetchError::Sync(e.to_string()))
}

async fn get_text(url: &str, cookie: &str) -> Result<(String, String), FetchError> {
    let client = build_client()?;
    let resp = client
        .get(url)
        .header("User-Agent", UA)
        .header("Accept", "application/json, text/javascript, */*; q=0.01")
        .header("Accept-Language", "zh-CN,zh;q=0.9")
        .header("Cookie", cookie)
        .header("Referer", COURSE_TABLE_URL)
        .header("X-Requested-With", "XMLHttpRequest")
        .send()
        .await
        .map_err(|e| FetchError::Sync(format!("网络连接失败：{e}")))?;

    let status = resp.status().as_u16();
    if status == 401 || status == 403 {
        return Err(FetchError::SessionExpired(format!("HTTP {status}")));
    }
    if status >= 400 {
        return Err(FetchError::Sync(format!("HTTP {status}")));
    }
    let ctype = resp
        .headers()
        .get("content-type")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_lowercase();
    let text = resp
        .text()
        .await
        .map_err(|e| FetchError::Sync(format!("读取响应失败：{e}")))?;
    Ok((ctype, text))
}

pub async fn fetch_snapshot(cookie: &str, semester_id: i64) -> Result<Value, FetchError> {
    let url = format!("{BASE}/for-std/course-table/semester/{semester_id}/print-data");
    let (ctype, text) = get_text(&url, cookie).await?;
    if !ctype.contains("json") || !text.trim_start().starts_with('{') {
        return Err(FetchError::SessionExpired("返回了登录页".to_string()));
    }
    let data: Value =
        serde_json::from_str(&text).map_err(|_| FetchError::Sync("返回内容不是合法 JSON".to_string()))?;
    let has_tables = data
        .get("studentTableVms")
        .and_then(|v| v.as_array())
        .map(|a| !a.is_empty())
        .unwrap_or(false);
    if !has_tables {
        return Err(FetchError::SessionExpired("接口未返回课表".to_string()));
    }
    Ok(data)
}

pub async fn fetch_semesters(cookie: &str) -> Result<Vec<SemesterInfo>, FetchError> {
    let (_ctype, html) = get_text(COURSE_TABLE_URL, cookie).await?;
    let re = Regex::new(r"(?s)var\s+semesters\s*=\s*JSON\.parse\(\s*'(.*?)'\s*\)\s*;").unwrap();
    let Some(caps) = re.captures(&html) else {
        return Err(FetchError::Sync("没有解析到学期列表".to_string()));
    };
    let raw = caps[1].replace("\\\"", "\"").replace("\\\\", "\\");
    let arr: Vec<Value> =
        serde_json::from_str(&raw).map_err(|_| FetchError::Sync("学期列表解析失败".to_string()))?;
    let out = arr
        .into_iter()
        .filter(|item| item.get("enabled").and_then(|v| v.as_bool()).unwrap_or(true))
        .map(|item| {
            let start = item
                .get("startDate")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let end = item
                .get("endDate")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let weeks = semester_weeks(&start, &end);
            SemesterInfo {
                id: item.get("id").and_then(|v| v.as_i64()).unwrap_or(153),
                name: item
                    .get("nameZh")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string(),
                start,
                end,
                total_weeks: weeks,
            }
        })
        .collect();
    Ok(out)
}

pub async fn discover_semester(cookie: &str) -> Option<SemesterInfo> {
    let list = fetch_semesters(cookie).await.ok()?;
    let today = Local::now().format("%Y-%m-%d").to_string();
    list.into_iter().find(|s| {
        !s.start.is_empty() && !s.end.is_empty() && s.start <= today && today <= s.end
    })
}

fn cookies_to_header(cookies: &[Value]) -> String {
    cookies
        .iter()
        .filter_map(|c| {
            let domain = c.get("domain").and_then(|v| v.as_str()).unwrap_or("");
            let name = c.get("name").and_then(|v| v.as_str())?;
            let val = c.get("value").and_then(|v| v.as_str())?;
            if domain.contains("jwcxk.sicnu.edu.cn") {
                Some(format!("{name}={val}"))
            } else {
                None
            }
        })
        .collect::<Vec<_>>()
        .join("; ")
}

fn session_cookie_value(cookies: &[Value]) -> Option<String> {
    cookies.iter().find_map(|c| {
        let domain = c.get("domain").and_then(|v| v.as_str()).unwrap_or("");
        let name = c.get("name").and_then(|v| v.as_str()).unwrap_or("");
        let val = c.get("value").and_then(|v| v.as_str()).unwrap_or("");
        if domain.contains("jwcxk.sicnu.edu.cn") && name == "SESSION" && !val.is_empty() {
            Some(val.to_string())
        } else {
            None
        }
    })
}

fn wait_for_cdp_session(
    port: u16,
    timeout: Duration,
    stale_values: &HashSet<String>,
) -> Option<Vec<Value>> {
    let deadline = Instant::now() + timeout;
    let mut failures = 0;
    while Instant::now() < deadline {
        match cdp::cdp_call(
            port,
            "Storage.getCookies",
            serde_json::json!({}),
            Duration::from_secs(4),
        ) {
            Ok(res) => {
                failures = 0;
                if let Some(arr) = res.get("cookies").and_then(|v| v.as_array()) {
                    if let Some(val) = session_cookie_value(arr) {
                        if !stale_values.contains(&val) {
                            return Some(arr.clone());
                        }
                    }
                }
            }
            Err(_) => {
                failures += 1;
                if failures >= 30 {
                    return None;
                }
            }
        }
        std::thread::sleep(Duration::from_millis(900));
    }
    None
}

pub async fn interactive_schedule_login(
    profile_dir: &Path,
    semester_id: i64,
    old_session_val: &str,
) -> Result<String, String> {
    std::fs::create_dir_all(profile_dir).map_err(|e| format!("创建 Edge profile 失败：{e}"))?;
    let port = cdp::find_free_port(9223, 9244).ok_or_else(|| "没有可用本地调试端口".to_string())?;
    let mut child = cdp::spawn_clean_edge_window(profile_dir, port, SSO_URL, false)?;

    let mut stale = HashSet::new();
    if !old_session_val.is_empty() {
        stale.insert(old_session_val.to_string());
    }

    let deadline = Instant::now() + Duration::from_secs(300);
    let result = loop {
        if let Ok(Some(_)) = child.try_wait() {
            break Err("登录窗口已关闭".to_string());
        }
        if Instant::now() >= deadline {
            break Err("等待登录超时".to_string());
        }
        let stale_clone = stale.clone();
        let poll = tokio::task::spawn_blocking(move || {
            wait_for_cdp_session(port, Duration::from_secs(12), &stale_clone)
        })
        .await
        .map_err(|e| e.to_string())?;

        if let Some(cookies) = poll {
            let header = cookies_to_header(&cookies);
            if header.contains("SESSION=") {
                if fetch_snapshot(&header, semester_id).await.is_ok()
                    || discover_semester(&header).await.is_some()
                {
                    break Ok(header);
                }
                if let Some(v) = session_cookie_value(&cookies) {
                    stale.insert(v);
                }
            }
        }
    };

    cdp::shutdown_edge(&mut child, port);
    result
}

pub async fn capture_headless(
    profile_dir: &Path,
    semester_id: i64,
    old_session_val: &str,
) -> Option<String> {
    if !profile_dir.join("Default").is_dir() {
        return None;
    }
    let port = cdp::find_free_port(9233, 9244)?;
    let mut child = cdp::spawn_clean_edge_window(profile_dir, port, SSO_URL, true).ok()?;

    let mut stale = HashSet::new();
    if !old_session_val.is_empty() {
        stale.insert(old_session_val.to_string());
    }
    let cookies = tokio::task::spawn_blocking(move || {
        wait_for_cdp_session(port, Duration::from_secs(22), &stale)
    })
    .await
    .ok()
    .flatten();

    cdp::shutdown_edge(&mut child, port);

    let cookies = cookies?;
    let header = cookies_to_header(&cookies);
    if fetch_snapshot(&header, semester_id).await.is_ok() {
        Some(header)
    } else {
        None
    }
}
