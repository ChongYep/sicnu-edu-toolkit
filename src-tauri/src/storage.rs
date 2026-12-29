//! Persistent JSON & DPAPI-encrypted storage under `%LOCALAPPDATA%\SicnuEduToolkit`.

use crate::dpapi;
use serde::{de::DeserializeOwned, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub fn app_data_dir() -> PathBuf {
    let base = dirs::data_local_dir()
        .unwrap_or_else(|| std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
    base.join("SicnuEduToolkit")
}

pub fn edge_schedule_profile_dir() -> PathBuf {
    app_data_dir().join("edge_schedule_profile")
}

pub fn default_export_dir() -> PathBuf {
    dirs::desktop_dir()
        .unwrap_or_else(app_data_dir)
        .join("教务PDF导出")
}

pub fn load_json<T: DeserializeOwned>(path: &Path) -> Option<T> {
    let raw = fs::read_to_string(path).ok()?;
    serde_json::from_str(&raw).ok()
}

pub fn save_json<T: Serialize>(path: &Path, value: &T) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("创建目录失败：{e}"))?;
    }
    let tmp = path.with_extension("json.tmp");
    let text = serde_json::to_string_pretty(value).map_err(|e| format!("序列化失败：{e}"))?;
    fs::write(&tmp, text).map_err(|e| format!("写入文件失败：{e}"))?;
    fs::rename(&tmp, path).map_err(|e| format!("替换文件失败：{e}"))?;
    Ok(())
}

pub fn save_encrypted_json<T: Serialize>(path: &Path, value: &T) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("创建目录失败：{e}"))?;
    }
    let plain = serde_json::to_vec(value).map_err(|e| format!("序列化失败：{e}"))?;
    let cipher = dpapi::protect(&plain)?;
    let tmp = path.with_extension("bin.tmp");
    fs::write(&tmp, cipher).map_err(|e| format!("写入加密文件失败：{e}"))?;
    fs::rename(&tmp, path).map_err(|e| format!("替换加密文件失败：{e}"))?;
    Ok(())
}

pub fn load_encrypted_json<T: DeserializeOwned>(path: &Path) -> Option<T> {
    let raw = fs::read(path).ok()?;
    let plain = dpapi::unprotect(&raw).ok()?;
    serde_json::from_slice(&plain).ok()
}

pub fn remove_if_exists(path: &Path) {
    let _ = fs::remove_file(path);
}
