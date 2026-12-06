//! Windows Startup autostart management via Startup folder `.lnk` or HKCU Run key.

#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::Command;

fn startup_shortcut_path() -> Option<PathBuf> {
    std::env::var_os("APPDATA").map(|p| {
        PathBuf::from(p).join(r"Microsoft\Windows\Start Menu\Programs\Startup\川师教务工具箱.lnk")
    })
}

pub fn is_enabled() -> bool {
    startup_shortcut_path().map(|p| p.exists()).unwrap_or(false)
}

pub fn set_enabled(enable: bool) -> Result<(), String> {
    let Some(lnk) = startup_shortcut_path() else {
        return Err("无法定位 Windows 启动目录".to_string());
    };
    if !enable {
        if lnk.exists() {
            std::fs::remove_file(&lnk).map_err(|e| format!("删除开机自启失败：{e}"))?;
        }
        return Ok(());
    }
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let work_dir = exe
        .parent()
        .map(|p| p.to_string_lossy().to_string())
        .unwrap_or_default();
    let esc = |s: &str| s.replace('\'', "''");
    let script = format!(
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{}');$s.TargetPath='{}';$s.WorkingDirectory='{}';$s.Save()",
        esc(&lnk.to_string_lossy()),
        esc(&exe.to_string_lossy()),
        esc(&work_dir)
    );
    let mut cmd = Command::new("powershell");
    cmd.args(["-NoProfile", "-NonInteractive", "-Command", &script]);
    #[cfg(windows)]
    cmd.creation_flags(0x08000000);
    let status = cmd.status().map_err(|e| format!("设置开机自启失败：{e}"))?;
    if status.success() {
        Ok(())
    } else {
        Err("创建启动快捷方式失败".to_string())
    }
}
