//! SICNU CAS + old portal (`202.115.194.60`) client with AES-128-CBC encryption,
//! inline MFA dynamic codes, persistent device fingerprint, strict verification, and ASP.NET PostBack.

use crate::cdp;
use crate::storage;
use aes::cipher::{block_padding::Pkcs7, BlockEncryptMut, KeyIvInit};
use base64::{engine::general_purpose::STANDARD as B64, Engine as _};
use chrono::DateTime;
use md5::{Digest, Md5};
use rand::Rng;
use regex::Regex;
use reqwest::cookie::CookieStore;
use reqwest::header::HeaderValue;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Arc, RwLock};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use url::Url;

pub const JWC_HOST: &str = "http://202.115.194.60";
pub const CAS_HOST: &str = "https://authserver.sicnu.edu.cn";
pub const CAS_SERVICE: &str = "http://202.115.194.60/CasLogin.aspx";
pub const UA: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36 Edg/136.0.0.0";
const AES_CHARS: &[u8] = b"ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ReportItem {
    pub id: &'static str,
    pub group: &'static str,
    pub name: &'static str,
    pub desc: &'static str,
    pub path: &'static str,
    pub uses_term: bool,
    pub landscape: bool,
    pub watermark: bool,
}

pub static REPORT_CATALOG: [ReportItem; 14] = [
    ReportItem {
        id: "score_term",
        group: "成绩单打印",
        name: "按学期课程成绩表",
        desc: "官方课程考试成绩表（支持选定单学期或全部学期），含验证码与盖章栏",
        path: "ScoreQuery/wp_StudentElectCourseScore_Query_Print.aspx",
        uses_term: true,
        landscape: true,
        watermark: true,
    },
    ReportItem {
        id: "score_all",
        group: "成绩单打印",
        name: "全部学期汇总成绩册",
        desc: "历年全部课程完整成绩汇总表",
        path: "ScoreQuery/wp_StudentElectCourseScore_All_Print.aspx",
        uses_term: false,
        landscape: true,
        watermark: true,
    },
    ReportItem {
        id: "score_usual",
        group: "成绩单打印",
        name: "我的平时成绩",
        desc: "当前或指定学期的平时成绩明细表",
        path: "ScoreQuery/wp_MyUsualScore_Query.aspx",
        uses_term: true,
        landscape: false,
        watermark: false,
    },
    ReportItem {
        id: "score_cert",
        group: "成绩单打印",
        name: "官方成绩证明（中文）",
        desc: "自助打印模块中的正式中文成绩证明",
        path: "SelfPrint/wp_xsscore.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "score_cert_en",
        group: "成绩单打印",
        name: "官方成绩证明（英文版）",
        desc: "自助打印模块中的英文成绩证明",
        path: "SelfPrint/wp_yw.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "gpa_cert",
        group: "成绩单打印",
        name: "绩点算法证明",
        desc: "川师大官方绩点计算说明证明",
        path: "SelfPrint/wp_jd.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "exam_card",
        group: "考试与准考证",
        name: "我的期末准考证",
        desc: "自动内嵌个人照片与考场座位的正式准考证",
        path: "ExamManage/wp_StudentExamCertificate_PrintBySelf.aspx",
        uses_term: true,
        landscape: false,
        watermark: false,
    },
    ReportItem {
        id: "exam_arrange",
        group: "考试与准考证",
        name: "我的考试安排表",
        desc: "包含考试科目、时间、地点与座位的个人排考表",
        path: "ExamManage/wp_StudentExamArrangeResult_PrintBySelf.aspx",
        uses_term: true,
        landscape: true,
        watermark: false,
    },
    ReportItem {
        id: "status_normal",
        group: "学籍与各类证明",
        name: "在读学籍证明（普通版）",
        desc: "在校生在读证明（中文）",
        path: "SelfPrint/wp_zdzm.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "status_en",
        group: "学籍与各类证明",
        name: "在读学籍证明（英文版）",
        desc: "在校生在读证明（英文）",
        path: "SelfPrint/wp_ywzd.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "status_grad",
        group: "学籍与各类证明",
        name: "学籍证明（毕业版）",
        desc: "毕业版学籍证明",
        path: "SelfPrint/wp_byszdzm.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "gpa_en",
        group: "学籍与各类证明",
        name: "绩点证明（英文版）",
        desc: "英文版绩点计算证明",
        path: "SelfPrint/wp_ywjd.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "tuimian",
        group: "学籍与各类证明",
        name: "推免生证明",
        desc: "推免相关证明文件",
        path: "SelfPrint/wp_byzm.aspx",
        uses_term: false,
        landscape: false,
        watermark: true,
    },
    ReportItem {
        id: "books",
        group: "学籍与各类证明",
        name: "领书明细表",
        desc: "个人教材领书明细打印表",
        path: "BookManage/wp_BookStudentReceive_PrintBySelf.aspx",
        uses_term: true,
        landscape: false,
        watermark: false,
    },
];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SavedCredentials {
    pub username: String,
    pub password: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StoredCookie {
    pub name: String,
    pub value: String,
    pub domain: String,
    pub domain_initial_dot: bool,
    pub path: String,
    pub secure: bool,
    pub expires: Option<i64>,
}

#[derive(Debug, Default)]
pub struct InspectableCookieStore {
    inner: RwLock<Vec<StoredCookie>>,
}

fn now_epoch() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

fn parse_http_expires(val: &str) -> Option<i64> {
    let trimmed = val.trim();
    if let Ok(dt) = DateTime::parse_from_rfc2822(trimmed) {
        return Some(dt.timestamp());
    }
    for fmt in [
        "%a, %d-%b-%Y %H:%M:%S GMT",
        "%a, %d %b %Y %H:%M:%S GMT",
        "%a, %d-%b-%y %H:%M:%S GMT",
    ] {
        if let Ok(naive) = chrono::NaiveDateTime::parse_from_str(trimmed, fmt) {
            return Some(naive.and_utc().timestamp());
        }
    }
    None
}

impl InspectableCookieStore {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn clear(&self) {
        if let Ok(mut w) = self.inner.write() {
            w.clear();
        }
    }

    pub fn insert_cookie(&self, c: StoredCookie) {
        if let Ok(mut w) = self.inner.write() {
            w.retain(|x| {
                !(x.name == c.name
                    && x.domain.eq_ignore_ascii_case(&c.domain)
                    && x.path == c.path)
            });
            if let Some(exp) = c.expires {
                if exp <= now_epoch() {
                    return;
                }
            }
            w.push(c);
        }
    }

    pub fn snapshot(&self) -> Vec<StoredCookie> {
        self.inner.read().map(|r| r.clone()).unwrap_or_default()
    }

    pub fn has_domain(&self, needle: &str) -> bool {
        let low = needle.to_lowercase();
        self.inner
            .read()
            .map(|r| r.iter().any(|c| c.domain.to_lowercase().contains(&low)))
            .unwrap_or(false)
    }

    pub fn has_cookie_name(&self, name: &str) -> bool {
        self.inner
            .read()
            .map(|r| r.iter().any(|c| c.name == name))
            .unwrap_or(false)
    }
}

impl CookieStore for InspectableCookieStore {
    fn set_cookies(&self, cookie_headers: &mut dyn Iterator<Item = &HeaderValue>, url: &Url) {
        let req_host = url.host_str().unwrap_or("").to_lowercase();
        let now = now_epoch();

        for hv in cookie_headers {
            let Ok(raw) = hv.to_str() else { continue };
            let mut parts = raw.split(';');
            let Some(nv) = parts.next() else { continue };
            let Some((name_raw, val_raw)) = nv.split_once('=') else {
                continue;
            };
            let name = name_raw.trim().to_string();
            let value = val_raw.trim().to_string();
            if name.is_empty() {
                continue;
            }

            let mut domain = req_host.clone();
            let mut domain_initial_dot = false;
            let mut path = "/".to_string();
            let mut secure = false;
            let mut expires: Option<i64> = None;

            for attr in parts {
                let a = attr.trim();
                if a.eq_ignore_ascii_case("secure") {
                    secure = true;
                } else if let Some((k, v)) = a.split_once('=') {
                    let k_low = k.trim().to_lowercase();
                    let v_tr = v.trim();
                    match k_low.as_str() {
                        "domain" => {
                            let d = v_tr.trim_start_matches('.').to_lowercase();
                            if !d.is_empty() && (req_host == d || req_host.ends_with(&format!(".{d}"))) {
                                domain = v_tr.to_lowercase();
                                domain_initial_dot = true;
                            }
                        }
                        "path" => {
                            if v_tr.starts_with('/') {
                                path = v_tr.to_string();
                            }
                        }
                        "max-age" => {
                            if let Ok(sec) = v_tr.parse::<i64>() {
                                expires = Some(now + sec);
                            }
                        }
                        "expires" => {
                            if expires.is_none() {
                                expires = parse_http_expires(v_tr);
                            }
                        }
                        _ => {}
                    }
                }
            }

            self.insert_cookie(StoredCookie {
                name,
                value,
                domain,
                domain_initial_dot,
                path,
                secure,
                expires,
            });
        }
    }

    fn cookies(&self, url: &Url) -> Option<HeaderValue> {
        let host = url.host_str()?.to_lowercase();
        let path = url.path();
        let is_https = url.scheme() == "https";
        let now = now_epoch();

        let guard = self.inner.read().ok()?;
        let pairs: Vec<String> = guard
            .iter()
            .filter(|c| {
                if let Some(exp) = c.expires {
                    if exp <= now {
                        return false;
                    }
                }
                if c.secure && !is_https {
                    return false;
                }
                let cd = c.domain.trim_start_matches('.').to_lowercase();
                let dom_ok = if c.domain_initial_dot {
                    host == cd || host.ends_with(&format!(".{cd}"))
                } else {
                    host == cd
                };
                if !dom_ok {
                    return false;
                }
                path.starts_with(&c.path)
            })
            .map(|c| format!("{}={}", c.name, c.value))
            .collect();

        if pairs.is_empty() {
            None
        } else {
            HeaderValue::from_str(&pairs.join("; ")).ok()
        }
    }
}

pub fn cas_login_url() -> String {
    format!(
        "{CAS_HOST}/authserver/login?service={}",
        urlencoding::encode(CAS_SERVICE)
    )
}

pub fn trust_cookies_path() -> PathBuf {
    storage::app_data_dir().join("cas_trust.bin")
}

pub fn credentials_path() -> PathBuf {
    storage::app_data_dir().join("credentials.bin")
}

pub fn save_credentials(username: &str, password: &str) -> Result<(), String> {
    storage::save_encrypted_json(
        &credentials_path(),
        &SavedCredentials {
            username: username.to_string(),
            password: password.to_string(),
        },
    )
}

pub fn load_credentials() -> (String, String) {
    storage::load_encrypted_json::<SavedCredentials>(&credentials_path())
        .map(|c| (c.username, c.password))
        .unwrap_or_default()
}

pub fn clear_credentials() {
    storage::remove_if_exists(&credentials_path());
}

pub fn save_trust_cookies(store: &InspectableCookieStore) {
    let now = now_epoch();
    let persistent: Vec<StoredCookie> = store
        .snapshot()
        .into_iter()
        .filter(|c| {
            c.domain.to_lowercase().contains("sicnu.edu.cn")
                && c.expires.map(|e| e > now).unwrap_or(false)
        })
        .collect();
    if persistent.is_empty() {
        return;
    }
    let _ = storage::save_encrypted_json(&trust_cookies_path(), &persistent);
}

pub fn load_trust_cookies(store: &InspectableCookieStore) -> usize {
    let Some(list) = storage::load_encrypted_json::<Vec<StoredCookie>>(&trust_cookies_path()) else {
        return 0;
    };
    let now = now_epoch();
    let mut count = 0;
    for c in list {
        if c.domain.to_lowercase().contains("sicnu.edu.cn")
            && c.expires.map(|e| e > now).unwrap_or(false)
        {
            store.insert_cookie(c);
            count += 1;
        }
    }
    count
}

pub fn device_bfp() -> String {
    let comp = std::env::var("COMPUTERNAME").unwrap_or_default();
    let user = std::env::var("USERNAME").unwrap_or_default();
    let seed = format!("{comp}|{user}|SicnuPdfExporter");
    let mut hasher = Md5::new();
    hasher.update(seed.as_bytes());
    format!("{:X}", hasher.finalize())
}

fn rand_chars(len: usize) -> String {
    let mut rng = rand::thread_rng();
    (0..len)
        .map(|_| AES_CHARS[rng.gen_range(0..AES_CHARS.len())] as char)
        .collect()
}

pub fn encrypt_cas_password(password: &str, salt: &str) -> String {
    let key = salt.trim().as_bytes();
    if key.len() != 16 {
        return password.to_string();
    }
    let iv_str = rand_chars(16);
    let plain = format!("{}{}", rand_chars(64), password);
    let plain_bytes = plain.as_bytes();
    let mut buf = vec![0u8; plain_bytes.len() + 16];
    buf[..plain_bytes.len()].copy_from_slice(plain_bytes);

    type Aes128CbcEnc = cbc::Encryptor<aes::Aes128>;
    let Ok(enc) = Aes128CbcEnc::new_from_slices(key, iv_str.as_bytes()) else {
        return password.to_string();
    };
    let Ok(ct) = enc.encrypt_padded_mut::<Pkcs7>(&mut buf, plain_bytes.len()) else {
        return password.to_string();
    };
    B64.encode(ct)
}

pub fn extract_jwc_error(url_str: &str, html: &str) -> String {
    if let Ok(parsed) = Url::parse(url_str) {
        for (k, v) in parsed.query_pairs() {
            if k.eq_ignore_ascii_case("err") {
                let txt = v.trim();
                if !txt.is_empty() {
                    return txt.to_string();
                }
            }
        }
    }
    if !html.is_empty() {
        for pat in [
            r#"(?is)id="(?:lblErr|lblMsg|lblError|Label1|errMsg)"[^>]*>(.*?)</(?:span|label|div|p)>"#,
            r#"(?is)alert\(\s*['"]([^'"]+)['"]\s*\)"#,
        ] {
            if let Ok(re) = Regex::new(pat) {
                if let Some(caps) = re.captures(html) {
                    let clean = Regex::new(r"<[^>]+>")
                        .unwrap()
                        .replace_all(&caps[1], "")
                        .trim()
                        .to_string();
                    if !clean.is_empty() && clean.chars().count() < 180 {
                        return clean;
                    }
                }
            }
        }
        let no_scripts = Regex::new(r"(?is)<script[\s\S]*?</script>|<style[\s\S]*?</style>")
            .unwrap()
            .replace_all(html, " ");
        let no_tags = Regex::new(r"<[^>]+>").unwrap().replace_all(&no_scripts, " ");
        let mut collapsed = Regex::new(r"\s+")
            .unwrap()
            .replace_all(&no_tags, " ")
            .trim()
            .to_string();
        for prefix in ["系统错误提示", "错误提示"] {
            if collapsed.starts_with(prefix) {
                collapsed = collapsed[prefix.len()..]
                    .trim_start_matches(|c: char| " ：:!-".contains(c))
                    .to_string();
            }
        }
        if !collapsed.is_empty() && collapsed.chars().count() <= 160 && !collapsed.contains("页面出错") {
            return collapsed;
        }
    }
    "教务系统返回错误页（会话失效、多处同时登录或无访问权限）".to_string()
}

pub fn mfa_code_type_name(re_auth_type: &str) -> Option<&'static str> {
    match re_auth_type {
        "3" => Some("reAuthDynamicCodeType"),
        "4" => Some("reAuthWChatDynamicCodeType"),
        "5" => Some("reAuthCpdailyDynamicCodeType"),
        "11" => Some("reAuthEmailDynamicCodeType"),
        "12" => Some("reAuthDingTalkDynamicCodeType"),
        "13" => Some("reAuthWeLinkDynamicCodeType"),
        "15" => Some("reAuthWeChatServiceDynamicCodeType"),
        _ => None,
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TermOption {
    pub value: String,
    pub label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LoginSuccessInfo {
    pub username: String,
    pub name: String,
    pub terms: Vec<TermOption>,
    pub default_term: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MfaMethod {
    pub id: String,
    pub label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "status")]
pub enum CasLoginOutcome {
    #[serde(rename = "ok")]
    Ok { info: LoginSuccessInfo },
    #[serde(rename = "captcha")]
    Captcha {
        message: String,
        image_base64: Option<String>,
        slider: bool,
    },
    #[serde(rename = "mfa")]
    Mfa {
        message: String,
        methods: Vec<MfaMethod>,
        current_type: String,
        student_name: String,
    },
}

#[derive(Debug, Clone, Default)]
struct MfaState {
    url: String,
    re_auth_type: String,
    is_multifactor: String,
    service: String,
    re_auth_user_id: String,
}

pub struct SicnuPdfClient {
    pub store: Arc<InspectableCookieStore>,
    pub client: reqwest::Client,
    pub username: String,
    pub student_name: String,
    pub terms: Vec<TermOption>,
    pub default_term: String,
    cas_execution: String,
    cas_salt: String,
    cas_lt: String,
    cas_url: String,
    index_url: String,
    mfa_state: Option<MfaState>,
}

impl Default for SicnuPdfClient {
    fn default() -> Self {
        Self::new()
    }
}

impl SicnuPdfClient {
    pub fn new() -> Self {
        let store = Arc::new(InspectableCookieStore::new());
        load_trust_cookies(&store);
        let client = reqwest::Client::builder()
            .cookie_provider(Arc::clone(&store))
            .timeout(Duration::from_secs(20))
            .build()
            .expect("Failed to construct reqwest client");
        Self {
            store,
            client,
            username: String::new(),
            student_name: String::new(),
            terms: Vec::new(),
            default_term: "-1".to_string(),
            cas_execution: String::new(),
            cas_salt: String::new(),
            cas_lt: String::new(),
            cas_url: cas_login_url(),
            index_url: format!("{JWC_HOST}/Index.aspx"),
            mfa_state: None,
        }
    }

    pub fn reset(&mut self) {
        *self = Self::new();
    }

    async fn get_bytes_with_url(
        &self,
        url: &str,
        referer: Option<&str>,
        xhr: bool,
    ) -> Result<(u16, String, String, Vec<u8>), String> {
        let mut req = self
            .client
            .get(url)
            .header("User-Agent", UA)
            .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
            .header("Accept-Language", "zh-CN,zh;q=0.9");
        if let Some(r) = referer {
            req = req.header("Referer", r);
        }
        if xhr {
            req = req.header("X-Requested-With", "XMLHttpRequest");
        }
        let resp = req.send().await.map_err(|e| format!("网络连接失败：{e}"))?;
        let status = resp.status().as_u16();
        let final_url = resp.url().to_string();
        let ct = resp
            .headers()
            .get("content-type")
            .and_then(|v| v.to_str().ok())
            .unwrap_or("")
            .to_string();
        let bytes = resp.bytes().await.map_err(|e| format!("读取响应失败：{e}"))?.to_vec();
        if status >= 400 {
            return Err(format!("服务器返回 HTTP {status}"));
        }
        Ok((status, final_url, ct, bytes))
    }

    async fn post_form(
        &self,
        url: &str,
        form: &[(String, String)],
        referer: &str,
        xhr: bool,
    ) -> Result<(u16, String, String, Vec<u8>), String> {
        let mut req = self
            .client
            .post(url)
            .header("User-Agent", UA)
            .header("Accept", "text/html,application/xhtml+xml,application/json,*/*;q=0.8")
            .header("Accept-Language", "zh-CN,zh;q=0.9")
            .header("Referer", referer)
            .form(form);
        if xhr {
            req = req.header("X-Requested-With", "XMLHttpRequest");
        }
        let resp = req.send().await.map_err(|e| format!("网络连接失败：{e}"))?;
        let status = resp.status().as_u16();
        let final_url = resp.url().to_string();
        let ct = resp
            .headers()
            .get("content-type")
            .and_then(|v| v.to_str().ok())
            .unwrap_or("")
            .to_string();
        let bytes = resp.bytes().await.map_err(|e| format!("读取响应失败：{e}"))?.to_vec();
        if status >= 400 {
            return Err(format!("服务器返回 HTTP {status}"));
        }
        Ok((status, final_url, ct, bytes))
    }

    fn parse_cas_page(&mut self, html: &str, url: &str) {
        self.cas_url = url.to_string();
        let ex_re1 = Regex::new(r#"name="execution"[^>]*value="([^"]+)""#).unwrap();
        let ex_re2 = Regex::new(r#"id="execution"[^>]*value="([^"]+)""#).unwrap();
        let salt_re1 = Regex::new(r#"id="pwdEncryptSalt"[^>]*value="([^"]+)""#).unwrap();
        let salt_re2 = Regex::new(r#"id="encryptSalt"[^>]*value="([^"]+)""#).unwrap();
        let lt_re = Regex::new(r#"name="lt"[^>]*value="([^"]*)""#).unwrap();

        self.cas_execution = ex_re1
            .captures(html)
            .or_else(|| ex_re2.captures(html))
            .map(|c| c[1].to_string())
            .unwrap_or_else(|| "e1s1".to_string());
        self.cas_salt = salt_re1
            .captures(html)
            .or_else(|| salt_re2.captures(html))
            .map(|c| c[1].to_string())
            .unwrap_or_default();
        self.cas_lt = lt_re
            .captures(html)
            .map(|c| c[1].to_string())
            .unwrap_or_default();
    }

    async fn ensure_browser_fingerprint(&self) {
        if self.store.has_cookie_name("MULTIFACTOR_BROWSER_FINGERPRINT") {
            return;
        }
        let bfp_url = format!(
            "{CAS_HOST}/authserver/bfp/info?bfp={}&_={}",
            device_bfp(),
            now_epoch() * 1000
        );
        if self
            .get_bytes_with_url(&bfp_url, Some(&self.cas_url), true)
            .await
            .is_ok()
        {
            save_trust_cookies(&self.store);
        }
    }

    pub async fn prepare_cas(&mut self) -> Result<(String, String), String> {
        let (_st, url, _ct, raw) = self.get_bytes_with_url(&cas_login_url(), None, false).await?;
        let html = String::from_utf8_lossy(&raw).to_string();
        self.parse_cas_page(&html, &url);
        self.ensure_browser_fingerprint().await;
        Ok((url, html))
    }

    pub async fn fetch_captcha_image_b64(&self) -> Option<String> {
        let url = format!("{CAS_HOST}/authserver/getCaptcha.htl?{}", now_epoch() * 1000);
        let (_st, _u, ct, raw) = self.get_bytes_with_url(&url, None, false).await.ok()?;
        if !raw.is_empty() && ct.to_lowercase().contains("image") {
            Some(B64.encode(&raw))
        } else {
            None
        }
    }

    async fn check_need_captcha(&mut self, username: &str) -> (bool, Option<String>) {
        if self.cas_execution.is_empty() {
            let _ = self.prepare_cas().await;
        }
        let url = format!(
            "{CAS_HOST}/authserver/checkNeedCaptcha.htl?username={}&_={}",
            urlencoding::encode(username),
            now_epoch() * 1000
        );
        let need = match self.get_bytes_with_url(&url, None, true).await {
            Ok((_st, _u, _ct, raw)) => {
                let txt = String::from_utf8_lossy(&raw).trim().to_string();
                if txt.eq_ignore_ascii_case("true") {
                    true
                } else {
                    serde_json::from_str::<Value>(&txt)
                        .ok()
                        .and_then(|v| v.get("isNeed")?.as_bool())
                        .unwrap_or(false)
                }
            }
            Err(_) => false,
        };
        if !need {
            (false, None)
        } else {
            (true, self.fetch_captcha_image_b64().await)
        }
    }

    fn parse_mfa_challenge(&mut self, mfa_url: &str, html: &str) -> CasLoginOutcome {
        let param = |key: &str, def: &str| -> String {
            let re = Regex::new(&format!(r#""{}"\s*:\s*"([^"]*)""#, regex::escape(key))).unwrap();
            re.captures(html)
                .map(|c| c[1].replace("\\/", "/"))
                .unwrap_or_else(|| def.to_string())
        };
        let mut cur_type = param("reAuthType", "4");
        let is_mfa = param("isMultifactor", "true");
        let svc = {
            let s = param("service", CAS_SERVICE);
            if s.is_empty() { CAS_SERVICE.to_string() } else { s }
        };
        let uid = {
            let u = param("reAuthUserId", &self.username);
            if u.is_empty() { self.username.clone() } else { u }
        };

        let mut methods: Vec<MfaMethod> = Vec::new();
        let mut seen = Vec::new();
        for pat in [
            r#"data-type="([^"]+)"[^>]*data-name="([^"]+)""#,
            r#"class="reauth-tab-more-item"[^>]*id="([^"]+)"[^>]*data-name="([^"]+)""#,
        ] {
            let re = Regex::new(pat).unwrap();
            for caps in re.captures_iter(html) {
                let id = caps[1].trim().to_string();
                let lbl = caps[2].trim().to_string();
                if mfa_code_type_name(&id).is_some() && !seen.contains(&id) {
                    seen.push(id.clone());
                    methods.push(MfaMethod { id, label: lbl });
                }
            }
        }
        if methods.is_empty() {
            methods = vec![
                MfaMethod { id: "4".into(), label: "企业微信验证码".into() },
                MfaMethod { id: "3".into(), label: "短信验证码".into() },
            ];
        }
        if mfa_code_type_name(&cur_type).is_none() {
            cur_type = methods[0].id.clone();
        }

        let stu_re1 = Regex::new(r"你好[，,]\s*([^\s<]+)").unwrap();
        let stu_re2 = Regex::new(r#"<input[^>]+id="username"[^>]+value="([^"]+)""#).unwrap();
        let stu_name = stu_re1
            .captures(html)
            .or_else(|| stu_re2.captures(html))
            .map(|c| c[1].trim().to_string())
            .unwrap_or_default();
        if !stu_name.is_empty() && stu_name != uid {
            self.student_name = stu_name.clone();
        }

        self.mfa_state = Some(MfaState {
            url: mfa_url.to_string(),
            re_auth_type: cur_type.clone(),
            is_multifactor: is_mfa,
            service: svc,
            re_auth_user_id: uid,
        });

        CasLoginOutcome::Mfa {
            message: "本次登录需要多因子二次认证，请获取并输入验证码".to_string(),
            methods,
            current_type: cur_type,
            student_name: stu_name,
        }
    }

    pub async fn login_with_password(
        &mut self,
        username: &str,
        password: &str,
        captcha: &str,
    ) -> Result<CasLoginOutcome, String> {
        let user = username.trim().to_string();
        if user.is_empty() || password.is_empty() {
            return Err("请输入学号和密码".to_string());
        }
        if self.cas_execution.is_empty() || !self.cas_url.to_lowercase().contains("authserver/login") {
            let (prep_url, prep_html) = self.prepare_cas().await?;
            if !prep_url.to_lowercase().contains("authserver/login") {
                return self.handle_post_auth(&user, prep_url, prep_html).await;
            }
        }
        self.ensure_browser_fingerprint().await;

        if captcha.trim().is_empty() {
            let (need, img) = self.check_need_captcha(&user).await;
            if need {
                return Ok(CasLoginOutcome::Captcha {
                    message: "服务端要求输入图形验证码".to_string(),
                    image_base64: img,
                    slider: false,
                });
            }
        }

        let enc_pwd = encrypt_cas_password(password, &self.cas_salt);
        let form = vec![
            ("username".to_string(), user.clone()),
            ("password".to_string(), enc_pwd),
            ("captcha".to_string(), captcha.trim().to_string()),
            ("_eventId".to_string(), "submit".to_string()),
            ("cllt".to_string(), "userNameLogin".to_string()),
            ("dllt".to_string(), "generalLogin".to_string()),
            ("lt".to_string(), self.cas_lt.clone()),
            ("execution".to_string(), self.cas_execution.clone()),
        ];

        let target = self.cas_url.clone();
        let (_st, final_url, _ct, raw) = self.post_form(&target, &form, &target, false).await?;
        let html = String::from_utf8_lossy(&raw).to_string();

        if final_url.contains("authserver/login") {
            self.parse_cas_page(&html, &final_url);
            let err_re = Regex::new(r#"id="showErrorTip"[^>]*>\s*([^<]+)"#).unwrap();
            let msg = err_re
                .captures(&html)
                .map(|c| c[1].trim().to_string())
                .unwrap_or_default();
            if (html.contains("滑块") || html.contains("sliderCaptcha")) && msg.is_empty() {
                return Ok(CasLoginOutcome::Captcha {
                    message: "需要滑块验证，请点击「备用：浏览器窗口登录」手动验证".to_string(),
                    image_base64: None,
                    slider: true,
                });
            }
            if msg.contains("验证码") {
                let img = self.fetch_captcha_image_b64().await;
                return Ok(CasLoginOutcome::Captcha {
                    message: msg,
                    image_base64: img,
                    slider: false,
                });
            }
            if msg.is_empty() {
                let (need, img) = self.check_need_captcha(&user).await;
                if need {
                    return Ok(CasLoginOutcome::Captcha {
                        message: "登录需要验证码，请输入验证码重试".to_string(),
                        image_base64: img,
                        slider: false,
                    });
                }
                return Err("账号或密码错误，或服务端要求二次验证".to_string());
            }
            return Err(msg);
        }

        self.handle_post_auth(&user, final_url, html).await
    }

    async fn handle_post_auth(
        &mut self,
        user: &str,
        final_url: String,
        html: String,
    ) -> Result<CasLoginOutcome, String> {
        let low = final_url.to_lowercase();
        if low.contains("reauthcheck") || low.contains("reauthloginview") || html.contains("reAuthParams") {
            self.username = user.to_string();
            return Ok(self.parse_mfa_challenge(&final_url, &html));
        }
        if low.contains("authserver.sicnu.edu.cn") {
            return Err("统一身份认证需要额外安全校验，请点击「备用：浏览器窗口登录」完成认证".to_string());
        }
        if low.contains("error.aspx") {
            return Err(extract_jwc_error(&final_url, &html));
        }
        self.username = user.to_string();
        let info = self.finish_login(final_url, html).await?;
        Ok(CasLoginOutcome::Ok { info })
    }

    pub async fn mfa_switch_type(&mut self, re_auth_type: &str) -> Result<(), String> {
        let state = self
            .mfa_state
            .clone()
            .ok_or_else(|| "二次认证会话已失效，请重新登录".to_string())?;
        if mfa_code_type_name(re_auth_type).is_none() {
            return Err("暂不支持该验证方式，请使用「备用：浏览器窗口登录」".to_string());
        }
        if state.re_auth_type == re_auth_type {
            return Ok(());
        }
        let form = vec![
            ("isMultifactor".to_string(), state.is_multifactor.clone()),
            ("reAuthType".to_string(), re_auth_type.to_string()),
            ("service".to_string(), state.service.clone()),
        ];
        let (_st, _u, _ct, raw) = self
            .post_form(
                &format!("{CAS_HOST}/authserver/reAuthCheck/changeReAuthType.do"),
                &form,
                &state.url,
                true,
            )
            .await?;
        let val: Value =
            serde_json::from_slice(&raw).map_err(|_| "切换验证方式返回异常".to_string())?;
        let code_str = val
            .get("code")
            .map(|c| c.as_i64().map(|n| n.to_string()).unwrap_or_else(|| c.as_str().unwrap_or("").to_string()))
            .unwrap_or_default();
        if code_str != "1" {
            let msg = val
                .get("message")
                .or_else(|| val.get("msg"))
                .and_then(|v| v.as_str())
                .unwrap_or("切换认证方式失败");
            return Err(msg.to_string());
        }
        let new_t = val
            .get("data")
            .and_then(|d| d.get("reAuthType"))
            .and_then(|v| v.as_str())
            .unwrap_or(re_auth_type)
            .to_string();
        if let Some(m) = self.mfa_state.as_mut() {
            m.re_auth_type = new_t;
        }
        Ok(())
    }

    pub async fn mfa_send_code(&mut self, re_auth_type: &str) -> Result<(String, u64), String> {
        self.mfa_switch_type(re_auth_type).await?;
        let state = self
            .mfa_state
            .clone()
            .ok_or_else(|| "二次认证会话已失效，请重新登录".to_string())?;
        let code_type = mfa_code_type_name(re_auth_type)
            .ok_or_else(|| "不支持的验证方式".to_string())?;
        let uid = if state.re_auth_user_id.is_empty() {
            self.username.clone()
        } else {
            state.re_auth_user_id
        };
        let form = vec![
            ("userName".to_string(), uid),
            ("authCodeTypeName".to_string(), code_type.to_string()),
        ];
        let (_st, _u, _ct, raw) = self
            .post_form(
                &format!("{CAS_HOST}/authserver/dynamicCode/getDynamicCodeByReauth.do"),
                &form,
                &state.url,
                true,
            )
            .await?;
        let val: Value =
            serde_json::from_slice(&raw).map_err(|_| "发送验证码返回格式异常".to_string())?;
        let res = val.get("res").and_then(|v| v.as_str()).unwrap_or("");
        let ret_msg = val
            .get("returnMessage")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_string();
        if matches!(
            res,
            "success" | "wechat_success" | "cpdaily_success" | "other_success"
        ) {
            let mobile = val.get("mobile").and_then(|v| v.as_str()).unwrap_or("").trim();
            let msg = if ret_msg.is_empty() {
                "验证码已发送，请注意查收".to_string()
            } else {
                format!("{ret_msg}{mobile}")
            };
            let sec = val
                .get("codeTime")
                .and_then(|v| v.as_u64().or_else(|| v.as_str()?.parse().ok()))
                .unwrap_or(if matches!(res, "wechat_success" | "cpdaily_success") {
                    120
                } else {
                    60
                })
                .max(10);
            Ok((msg, sec))
        } else {
            Err(if ret_msg.is_empty() {
                "发送验证码失败，请稍后重试".to_string()
            } else {
                ret_msg
            })
        }
    }

    pub async fn mfa_submit_code(
        &mut self,
        re_auth_type: &str,
        code: &str,
        trust_device: bool,
    ) -> Result<LoginSuccessInfo, String> {
        let code = code.trim();
        if code.is_empty() {
            return Err("请输入收到的验证码".to_string());
        }
        self.ensure_browser_fingerprint().await;
        self.mfa_switch_type(re_auth_type).await?;
        let state = self
            .mfa_state
            .clone()
            .ok_or_else(|| "二次认证会话已失效，请重新登录".to_string())?;
        let svc = if state.service.is_empty() {
            CAS_SERVICE.to_string()
        } else {
            state.service
        };

        let mut form = vec![
            ("service".to_string(), svc.clone()),
            ("reAuthType".to_string(), re_auth_type.to_string()),
            ("isMultifactor".to_string(), state.is_multifactor),
            ("password".to_string(), String::new()),
            ("dynamicCode".to_string(), code.to_string()),
            ("uuid".to_string(), String::new()),
            ("answer1".to_string(), String::new()),
            ("answer2".to_string(), String::new()),
            ("otpCode".to_string(), String::new()),
        ];
        if trust_device {
            form.push(("skipTmpReAuth".to_string(), "true".to_string()));
        }

        let (_st, _u, _ct, raw) = self
            .post_form(
                &format!("{CAS_HOST}/authserver/reAuthCheck/reAuthSubmit.do"),
                &form,
                &state.url,
                true,
            )
            .await?;
        let val: Value =
            serde_json::from_slice(&raw).map_err(|_| "二次验证响应异常".to_string())?;
        let code_str = val
            .get("code")
            .map(|c| c.as_str().map(str::to_string).unwrap_or_else(|| c.to_string()))
            .unwrap_or_default();
        let err_msg = val
            .get("msg")
            .or_else(|| val.get("message"))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_string();

        if code_str == "reAuth_failed" || code_str == "reAuth_unauthorized" {
            return Err(if err_msg.is_empty() {
                "二次验证未通过，请检查验证码".to_string()
            } else {
                err_msg
            });
        }
        if !matches!(code_str.as_str(), "" | "reAuth_success" | "1" | "success") && !err_msg.is_empty() {
            return Err(err_msg);
        }

        if trust_device {
            save_trust_cookies(&self.store);
        }

        let login_target = format!(
            "{CAS_HOST}/authserver/login?service={}",
            urlencoding::encode(&svc)
        );
        let (_st, final_url, _ct, raw) = self
            .get_bytes_with_url(&login_target, Some(&state.url), false)
            .await?;
        if trust_device {
            save_trust_cookies(&self.store);
        }
        let html = String::from_utf8_lossy(&raw).to_string();
        self.finish_login(final_url, html).await
    }

    pub async fn inject_cookies(
        &mut self,
        cookies: Vec<Value>,
        username_hint: &str,
        landed_url: &str,
    ) -> Result<LoginSuccessInfo, String> {
        self.store.clear();
        let mut has_jwc = false;
        for c in cookies {
            let domain = c.get("domain").and_then(|v| v.as_str()).unwrap_or("").to_string();
            if !domain.contains("202.115.194.60") && !domain.contains("sicnu.edu.cn") {
                continue;
            }
            if domain.contains("202.115.194.60") {
                has_jwc = true;
            }
            let name = c.get("name").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let value = c.get("value").and_then(|v| v.as_str()).unwrap_or("").to_string();
            if name.is_empty() {
                continue;
            }
            let expires = c
                .get("expires")
                .and_then(|v| v.as_f64())
                .filter(|&e| e > 0.0)
                .map(|e| e as i64);
            self.store.insert_cookie(StoredCookie {
                name,
                value,
                domain_initial_dot: domain.starts_with('.'),
                domain,
                path: c.get("path").and_then(|v| v.as_str()).unwrap_or("/").to_string(),
                secure: c.get("secure").and_then(|v| v.as_bool()).unwrap_or(false),
                expires,
            });
        }

        save_trust_cookies(&self.store);

        let target = if has_jwc && landed_url.contains("202.115.194.60") {
            landed_url.to_string()
        } else if has_jwc {
            format!("{JWC_HOST}/Index.aspx")
        } else {
            cas_login_url()
        };

        let (_st, mut final_url, _ct, mut raw) = self.get_bytes_with_url(&target, None, false).await?;
        let mut html = String::from_utf8_lossy(&raw).to_string();
        if final_url.to_lowercase().contains("error.aspx") && has_jwc && target != cas_login_url() {
            let (_s2, f2, _c2, r2) = self.get_bytes_with_url(&cas_login_url(), None, false).await?;
            final_url = f2;
            raw = r2;
            html = String::from_utf8_lossy(&raw).to_string();
        }
        if final_url.to_lowercase().contains("authserver/") {
            return Err("浏览器会话尚未完成统一身份认证".to_string());
        }
        if final_url.to_lowercase().contains("error.aspx") {
            return Err(extract_jwc_error(&final_url, &html));
        }

        self.username = username_hint.trim().to_string();
        self.finish_login(final_url, html).await
    }

    fn extract_js_redirect(html: &str, base_url: &str) -> Option<String> {
        let re1 = Regex::new(r#"(?i)(?:window\.)?(?:top\.)?location(?:\.href)?\s*=\s*['"]([^'"]+)['"]"#).unwrap();
        if let Some(caps) = re1.captures(html) {
            let t = caps[1].trim();
            if !t.is_empty() && !t.starts_with("javascript:") && !t.starts_with('#') {
                if let Ok(base) = Url::parse(base_url) {
                    if let Ok(joined) = base.join(t) {
                        return Some(joined.to_string());
                    }
                }
            }
        }
        let re_meta = Regex::new(r#"(?i)<meta[^>]+http-equiv=["']refresh["'][^>]+content=["'][^"']*url=([^"';>\s]+)"#).unwrap();
        if let Some(caps) = re_meta.captures(html) {
            if let Ok(base) = Url::parse(base_url) {
                if let Ok(joined) = base.join(caps[1].trim()) {
                    return Some(joined.to_string());
                }
            }
        }
        None
    }

    pub fn parse_index_profile(&mut self, html: &str) {
        let name_patterns = [
            r"用户[：:]\s*([^\s<|&]+)",
            r"姓名[：:]\s*(?:<[^>]+>)*\s*([^\s<|&]+)",
            r"欢迎[您你]?[：:\s]*([^\s<|（(]{2,6})",
        ];
        if self.student_name.is_empty() {
            for pat in name_patterns {
                if let Some(caps) = Regex::new(pat).unwrap().captures(html) {
                    let n = caps[1].trim().to_string();
                    if !n.is_empty() {
                        self.student_name = n;
                        break;
                    }
                }
            }
        }
        if self.username.is_empty() {
            let id_re1 = Regex::new(r"学号[：:]\s*(?:<[^>]+>)*\s*(\d{8,14})").unwrap();
            let id_re2 = Regex::new(r"[?&]Id=(\d{8,14})").unwrap();
            if let Some(caps) = id_re1.captures(html).or_else(|| id_re2.captures(html)) {
                self.username = caps[1].trim().to_string();
            }
        }
    }

    async fn finish_login(&mut self, mut final_url: String, mut html: String) -> Result<LoginSuccessInfo, String> {
        for _ in 0..2 {
            let low = final_url.to_lowercase();
            if final_url.contains("CasLogin.aspx")
                || (low.contains("202.115.194.60")
                    && !final_url.contains("Index.aspx")
                    && !low.contains("error.aspx"))
            {
                if let Some(nxt) = Self::extract_js_redirect(&html, &final_url) {
                    if nxt != final_url {
                        let (_st, u2, _ct, raw2) = self
                            .get_bytes_with_url(&nxt, Some(&final_url), false)
                            .await?;
                        final_url = u2;
                        html = String::from_utf8_lossy(&raw2).to_string();
                        continue;
                    }
                }
            }
            break;
        }

        let low = final_url.to_lowercase();
        if low.contains("reauthcheck") || low.contains("reauthloginview") || html.contains("reAuthParams") {
            return Err("统一身份认证要求完成二次验证，请重试或改用浏览器窗口登录".to_string());
        }
        if low.contains("authserver") {
            return Err("统一身份认证未完成或会话已失效，请重新验证".to_string());
        }
        if low.contains("error.aspx") {
            return Err(extract_jwc_error(&final_url, &html));
        }
        if !low.contains("202.115.194.60") {
            return Err(format!("未能成功跳转至教务系统（当前页面：{final_url}）"));
        }
        if !self.store.has_domain("202.115.194.60") {
            return Err("未获取到教务系统登录会话（Cookie）".to_string());
        }

        self.index_url = final_url.clone();
        self.parse_index_profile(&html);
        self.load_terms_and_profile().await?;

        Ok(LoginSuccessInfo {
            username: self.username.clone(),
            name: self.student_name.clone(),
            terms: self.terms.clone(),
            default_term: self.default_term.clone(),
        })
    }

    async fn load_terms_and_profile(&mut self) -> Result<(), String> {
        let q_url = format!("{JWC_HOST}/ScoreQuery/wp_MyElectCourseScore_Query.aspx");
        let (_st, u, _ct, raw) = self
            .get_bytes_with_url(&q_url, Some(&self.index_url), false)
            .await?;
        let html = String::from_utf8_lossy(&raw).to_string();
        let low = u.to_lowercase();
        if low.contains("error.aspx") {
            return Err(format!("教务系统会话验证未通过：{}", extract_jwc_error(&u, &html)));
        }
        if low.contains("authserver") || low.contains("login") {
            return Err("教务系统会话未通过认证，请重新登录".to_string());
        }

        let sel_re = Regex::new(
            r#"(?is)<select[^>]+id="ctl00_ctl00_body_body_wucXndXq1_ddlItem"[^>]*>(.*?)</select>"#,
        )
        .unwrap();
        if let Some(sel) = sel_re.captures(&html) {
            let opt_re = Regex::new(r#"(?is)<option([^>]*)value="([^"]*)"[^>]*>([^<]*)</option>"#).unwrap();
            let mut terms = Vec::new();
            for opt in opt_re.captures_iter(&sel[1]) {
                let val = html_escape::decode_html_entities(&opt[2]).trim().to_string();
                let lbl = html_escape::decode_html_entities(&opt[3]).trim().to_string();
                if opt[1].to_lowercase().contains("selected") {
                    self.default_term = val.clone();
                }
                terms.push(TermOption { value: val, label: lbl });
            }
            if !terms.is_empty() {
                self.terms = terms;
            }
        }

        self.parse_index_profile(&html);
        if self.username.is_empty() && html.contains("btnPrintAll") {
            let btn_name = "ctl00$ctl00$body$body$btnPrintAll";
            let btn_val = Self::find_button_value(&html, btn_name, "打印学期成绩册");
            if let Ok((p_url, p_html)) = self.postback_submit(&u, &html, btn_name, &btn_val).await {
                if !p_url.to_lowercase().contains("error.aspx") && !p_url.to_lowercase().contains("authserver") {
                    if let Some(caps) = Regex::new(r"[?&]Id=(\d{8,14})").unwrap().captures(&p_url) {
                        self.username = caps[1].to_string();
                    }
                    self.parse_index_profile(&p_html);
                }
            }
        }
        Ok(())
    }

    pub fn find_button_value(html: &str, button_name: &str, default_val: &str) -> String {
        let inp_re = Regex::new(r"(?is)<input[^>]*>").unwrap();
        let nm_re = Regex::new(r#"(?is)name=["']([^"']+)["']"#).unwrap();
        let vl_re = Regex::new(r#"(?is)value=["']([^"']*)["']"#).unwrap();
        for m in inp_re.find_iter(html) {
            let tag = m.as_str();
            if let Some(nm) = nm_re.captures(tag) {
                if &nm[1] == button_name {
                    if let Some(vl) = vl_re.captures(tag) {
                        return html_escape::decode_html_entities(&vl[1]).to_string();
                    }
                }
            }
        }
        default_val.to_string()
    }

    pub fn extract_form_fields(html: &str) -> HashMap<String, String> {
        let mut fields = HashMap::new();
        let inp_re = Regex::new(r#"(?is)<input[^>]*type=["']hidden["'][^>]*>"#).unwrap();
        let nm_re = Regex::new(r#"(?is)name=["']([^"']+)["']"#).unwrap();
        let vl_re = Regex::new(r#"(?is)value=["']([^"']*)["']"#).unwrap();
        for m in inp_re.find_iter(html) {
            let tag = m.as_str();
            if let Some(nm) = nm_re.captures(tag) {
                let val = vl_re
                    .captures(tag)
                    .map(|v| html_escape::decode_html_entities(&v[1]).to_string())
                    .unwrap_or_default();
                fields.insert(nm[1].to_string(), val);
            }
        }
        let sel_re = Regex::new(r#"(?is)<select[^>]+name=["']([^"']+)["'][^>]*>(.*?)</select>"#).unwrap();
        let opt1 = Regex::new(r#"(?is)<option[^>]*selected[^>]*value=["']([^"']*)["']"#).unwrap();
        let opt2 = Regex::new(r#"(?is)<option[^>]*value=["']([^"']*)["'][^>]*selected"#).unwrap();
        for caps in sel_re.captures_iter(html) {
            let name = caps[1].to_string();
            let body = &caps[2];
            if let Some(opt) = opt1.captures(body).or_else(|| opt2.captures(body)) {
                fields.insert(
                    name,
                    html_escape::decode_html_entities(&opt[1]).to_string(),
                );
            }
        }
        fields
    }

    pub fn resolve_form_action(url_str: &str, html: &str) -> String {
        let re = Regex::new(r#"(?is)<form[^>]+action=["']([^"']*)["']"#).unwrap();
        if let Some(caps) = re.captures(html) {
            let action = html_escape::decode_html_entities(caps[1].trim()).to_string();
            if !action.is_empty() {
                if let Ok(base) = Url::parse(url_str) {
                    if let Ok(joined) = base.join(&action) {
                        return joined.to_string();
                    }
                }
            }
        }
        url_str.to_string()
    }

    async fn postback_select(
        &self,
        url: &str,
        html: &str,
        select_name: &str,
        value: &str,
    ) -> Result<(String, String), String> {
        let mut fields = Self::extract_form_fields(html);
        fields.insert("__EVENTTARGET".to_string(), select_name.to_string());
        fields.insert("__EVENTARGUMENT".to_string(), String::new());
        fields.insert(select_name.to_string(), value.to_string());
        let action = Self::resolve_form_action(url, html);
        let form: Vec<(String, String)> = fields.into_iter().collect();
        let (_st, final_url, _ct, raw) = self.post_form(&action, &form, url, false).await?;
        Ok((String::from_utf8_lossy(&raw).to_string(), final_url))
    }

    async fn postback_submit(
        &self,
        url: &str,
        html: &str,
        button_name: &str,
        button_value: &str,
    ) -> Result<(String, String), String> {
        let mut fields = Self::extract_form_fields(html);
        fields.insert("__EVENTTARGET".to_string(), String::new());
        fields.insert("__EVENTARGUMENT".to_string(), String::new());
        fields.insert(button_name.to_string(), button_value.to_string());
        let action = Self::resolve_form_action(url, html);
        let form: Vec<(String, String)> = fields.into_iter().collect();
        let (_st, final_url, _ct, raw) = self.post_form(&action, &form, url, false).await?;
        Ok((final_url, String::from_utf8_lossy(&raw).to_string()))
    }

    pub async fn fetch_bytes_auth(&self, rel_or_abs: &str, referer: &str) -> Result<(String, Vec<u8>), String> {
        let base = Url::parse(referer).map_err(|e| e.to_string())?;
        let full = base.join(rel_or_abs).map_err(|e| e.to_string())?;
        let (_st, _u, ct, raw) = self.get_bytes_with_url(full.as_str(), Some(referer), false).await?;
        Ok((ct, raw))
    }

    pub async fn fetch_report_html(&mut self, item: &ReportItem, term: &str) -> Result<(String, String), String> {
        if item.id == "score_term" || item.id == "score_all" {
            let mut q_url = format!("{JWC_HOST}/ScoreQuery/wp_MyElectCourseScore_Query.aspx");
            let (_st, actual_url, _ct, raw) = self
                .get_bytes_with_url(&q_url, Some(&self.index_url), false)
                .await?;
            q_url = actual_url;
            let mut q_html = String::from_utf8_lossy(&raw).to_string();
            if q_url.to_lowercase().contains("error.aspx") || q_url.to_lowercase().contains("authserver") {
                return Ok((q_url, q_html));
            }

            let btn_name = if item.id == "score_term" {
                let xq = if !term.is_empty() { term } else { &self.default_term };
                let sel_re = Regex::new(
                    r#"(?is)<select[^>]+name=["']([^"']*wucXndXq[^"']*ddlItem)["'][^>]*>(.*?)</select>"#,
                )
                .unwrap();
                if let Some(caps) = sel_re.captures(&q_html).map(|c| (c[1].to_string(), c[2].to_string())) {
                    let cur_re = Regex::new(r#"(?is)<option[^>]*selected[^>]*value=["']([^"']*)["']"#).unwrap();
                    let cur_val = cur_re
                        .captures(&caps.1)
                        .map(|c| html_escape::decode_html_entities(&c[1]).to_string())
                        .unwrap_or_default();
                    if cur_val != xq && caps.1.contains(&format!("value=\"{xq}\"")) {
                        let (new_html, new_url) =
                            self.postback_select(&q_url, &q_html, &caps.0, xq).await?;
                        q_html = new_html;
                        q_url = new_url;
                    }
                }
                "ctl00$ctl00$body$body$btnPrintQuery"
            } else {
                "ctl00$ctl00$body$body$btnPrintAll"
            };

            let default_lbl = if item.id == "score_term" {
                "打印显示成绩册"
            } else {
                "打印学期成绩册"
            };
            let btn_val = Self::find_button_value(&q_html, btn_name, default_lbl);
            let (final_url, print_html) = self.postback_submit(&q_url, &q_html, btn_name, &btn_val).await?;
            if let Some(caps) = Regex::new(r"[?&]Id=(\d{8,14})").unwrap().captures(&final_url) {
                self.username = caps[1].to_string();
            }
            return Ok((final_url, print_html));
        }

        let path = item.path.trim_start_matches('/');
        let url = format!("{JWC_HOST}/{path}");
        let (_st, mut final_url, _ct, raw) = self
            .get_bytes_with_url(&url, Some(&self.index_url), false)
            .await?;
        let mut html = String::from_utf8_lossy(&raw).to_string();

        if item.uses_term && !term.is_empty() && term != "-1" {
            let sel_re = Regex::new(
                r#"(?is)<select[^>]+name="([^"]*wucXndXq[^"]*ddlItem)"[^>]*>(.*?)</select>"#,
            )
            .unwrap();
            if let Some(caps) = sel_re.captures(&html).map(|c| (c[1].to_string(), c[2].to_string())) {
                let cur_re = Regex::new(r#"(?is)<option[^>]*selected[^>]*value=["']([^"']*)["']"#).unwrap();
                let cur_val = cur_re
                    .captures(&caps.1)
                    .map(|c| html_escape::decode_html_entities(&c[1]).to_string())
                    .unwrap_or_default();
                if caps.1.contains(&format!("value=\"{term}\"")) && cur_val != term {
                    let (h2, u2) = self
                        .postback_select(&final_url, &html, &caps.0, term)
                        .await?;
                    html = h2;
                    final_url = u2;
                }
            }
        }
        Ok((final_url, html))
    }
}

pub async fn interactive_browser_login() -> Result<(Vec<Value>, String), String> {
    tokio::task::spawn_blocking(|| {
        let tmp_dir = tempfile::Builder::new()
            .prefix("sicnu_cas_edge_")
            .tempdir()
            .map_err(|e| format!("创建临时配置目录失败：{e}"))?;
        let port = cdp::find_free_port(9245, 9264).ok_or_else(|| "没有可用调试端口".to_string())?;
        let login_url = cas_login_url();
        let mut child = cdp::spawn_clean_edge_window(tmp_dir.path(), port, &login_url, false)?;

        let deadline = Instant::now() + Duration::from_secs(300);
        let outcome = loop {
            if let Ok(Some(_)) = child.try_wait() {
                break Err("登录窗口已关闭".to_string());
            }
            if Instant::now() >= deadline {
                break Err("等待登录超时".to_string());
            }
            if let Ok(targets) = cdp::list_targets(port) {
                let urls: Vec<String> = targets
                    .iter()
                    .filter(|t| t.get("type").and_then(|v| v.as_str()) == Some("page"))
                    .filter_map(|t| t.get("url").and_then(|v| v.as_str()).map(str::to_string))
                    .collect();
                if let Some(err_u) = urls.iter().find(|u| u.to_lowercase().contains("202.115.194.60/error.aspx")) {
                    break Err(extract_jwc_error(err_u, ""));
                }
                if let Some(landed) = urls.iter().find(|u| u.contains("202.115.194.60/Index.aspx")) {
                    if let Ok(res) = cdp::cdp_call(
                        port,
                        "Storage.getCookies",
                        serde_json::json!({}),
                        Duration::from_secs(5),
                    ) {
                        if let Some(arr) = res.get("cookies").and_then(|v| v.as_array()) {
                            if arr.iter().any(|c| {
                                c.get("domain")
                                    .and_then(|d| d.as_str())
                                    .unwrap_or("")
                                    .contains("202.115.194.60")
                            }) {
                                break Ok((arr.clone(), landed.clone()));
                            }
                        }
                    }
                }
            }
            std::thread::sleep(Duration::from_millis(800));
        };

        cdp::shutdown_edge(&mut child, port);
        drop(tmp_dir);
        outcome
    })
    .await
    .map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn report_catalog_has_14_items() {
        assert_eq!(REPORT_CATALOG.len(), 14);
    }

    #[test]
    fn extract_error_and_form_fields() {
        let e1 = extract_jwc_error(
            "http://202.115.194.60/error.aspx?Err=%E9%9D%9E%E6%B3%95%E8%BF%9B%E5%85%A5%E9%80%89%E8%AF%BE%E9%A1%B5%E9%9D%A2",
            "",
        );
        assert_eq!(e1, "非法进入选课页面");

        let html = r#"
        <form action="wp_MyElectCourseScore_Query.aspx">
          <input type="hidden" name="__VIEWSTATE" value="VS&#43;ok&amp;1" />
          <select name="ctl00$ddl"><option value="25261">第一学期</option><option selected="selected" value="25262">第二学期</option></select>
        </form>"#;
        let fields = SicnuPdfClient::extract_form_fields(html);
        assert_eq!(fields.get("__VIEWSTATE").map(String::as_str), Some("VS+ok&1"));
        assert_eq!(fields.get("ctl00$ddl").map(String::as_str), Some("25262"));
    }

    #[test]
    fn parse_profile_ignores_dotnet_tick_timestamp() {
        let mut cli = SicnuPdfClient::new();
        let index_html = r#"<script src="/WebResource.axd?t=635328527960123456"></script><div>用户: 测试同学 角色: 学生</div>"#;
        cli.parse_index_profile(index_html);
        assert_eq!(cli.student_name, "测试同学");
        assert!(cli.username.is_empty());
    }

    #[test]
    fn cas_password_encrypts_to_valid_base64() {
        let enc = encrypt_cas_password("TestPass!23", "1234567890abcdef");
        let raw = B64.decode(&enc).expect("valid base64");
        assert!(raw.len() >= 80);
    }
}
