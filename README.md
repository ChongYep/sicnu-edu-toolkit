# 川师教务工具箱（Tauri v2 重构版）

四川师范大学开源桌面助手，将 **桌面课表小窗**（`jwcxk.sicnu.edu.cn`）与 **免 C-Lodop 教务高清 PDF 导出工具**（`202.115.194.60`）合二为一，使用 **Tauri v2（Rust + TypeScript + React + Tailwind CSS）** 完全重构（原 Python/PyQt6 版本归档于 `main` 分支与 `v1.0-python` 标签）。

## 核心特性

- **极轻原生体积**：复用 Windows WebView2 内核，Rust 原生异步后端 + React 前端，彻底告别 PyQt6 多份运行时体积膨胀。
- **双窗口合一 & 系统托盘**：
  - **课表小窗**：无边框悬浮卡片，支持「今日 / 整周」视图切换、实时进行中进度条与倒计时、本周概览、明日预告、单日停课与临时补课安排（仅存本机）、光明/淡彩/深色三套主题、透明度调节、置顶、开机自启与每 5 分钟自动后台同步/静默续期。
  - **教务 PDF 导出**：内置金智统一身份认证 AES-128-CBC 加密登录、`/authserver/bfp/info` 设备指纹注册、企业微信/短信多因子动态验证码与「信任此设备」DPAPI 持久化免验，严格执行 ASP.NET WebForms PostBack 抓取 14 类官方报表，调用本机 Edge 无头模式生成 A4 矢量高清 PDF（可选附加「四川师范大学教务处制」防伪水印）。
- **纯净隐私边界**：所有课表缓存、Session、密码与设备指纹仅存本机 `%LOCALAPPDATA%\SicnuEduToolkit`（凭据与信任 Cookie 经 Windows DPAPI 加密）。

---

## 目录结构

| 路径 | 用途 |
| --- | --- |
| `src/` | React 19 + TypeScript + Tailwind v4 双窗口前端（`ScheduleWidget` / `PdfExporter`） |
| `src-tauri/src/` | Rust 后端：`jwcxk.rs`（新教务同步）、`cas_pdf.rs`（CAS + MFA + PostBack）、`pdf_render.rs`（A4 PDF 渲染）、`schedule.rs`、`cdp.rs`、`dpapi.rs`、`storage.rs` |
| `.github/` | Issue 与 PR 模板 |
| `docs/ci-build-windows.yml` | GitHub Actions 自动构建配置参考（需移入 `.github/workflows/` 启用） |

---

## 本地开发与构建

需要 Windows 10/11、Node.js 20+、pnpm 9+ 与 Rust（`msvc` 或 `gnu` 工具链）：

```powershell
pnpm install
pnpm tauri dev              # 热更新联合调试
pnpm typecheck && pnpm build # 前端类型检查与打包
cd src-tauri && cargo test   # 运行 Rust 单元测试
pnpm tauri build             # 构建发行版 .exe / 安装包
```

> 说明：Windows 正式单文件静态发行包建议在 MSVC 工具链（或使用 `docs/ci-build-windows.yml` 配合 GitHub Actions `windows-latest` CI）下构建；若使用 MinGW GNU 工具链构建，运行同目录需附带 `WebView2Loader.dll`（位于构建产物目录）。

---

## 参与协作

欢迎通过 Issue 反馈适配问题或提交 Pull Request 共建新报表与功能改进，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。本项目基于 [MIT License](LICENSE) 开源。
