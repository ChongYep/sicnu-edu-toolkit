# 参与贡献（Contributing Guide）

欢迎川师大同学及开源开发者一起维护 **川师教务工具箱 v2（Tauri v2 · Rust + React + TypeScript）**！

---

## 1. 本地开发环境准备

1. 安装 **Node.js 20+** 与 **pnpm 9+**，以及 **Rust (`rustup`)**：
   - 推荐安装 Visual Studio 2022 Build Tools（勾选「使用 C++ 的桌面开发」）搭配 `stable-x86_64-pc-windows-msvc`。
2. 克隆仓库并安装依赖：

```powershell
git clone <你的 Fork 或本仓库地址>
cd 课表小窗
pnpm install
```

3. 启动桌面调试或运行测试：

```powershell
pnpm typecheck
pnpm build
cd src-tauri && cargo test
pnpm tauri dev
```

4. 打包发布二进制：

```powershell
pnpm tauri build --no-bundle
```

---

## 2. 提交 Issue 与 Pull Request 规范

1. **Fork 本仓库**，基于目标分支拉取功能分支（如 `feat/new-report`、`fix/cas-mfa`）。
2. 提交前请确认：
   - `pnpm typecheck` 与 `pnpm build` 通过；
   - `cargo test` 全部单元测试通过；
   - 涉及 `cas_pdf.rs` 中 `REPORT_CATALOG` 新报表时，请附带实测可用的端到端说明。
3. 推送分支后使用仓库内置 PR 模板发起 Pull Request。

---

## 3. 隐私与安全红线（提交前必查）

- **严禁提交个人数据**：切勿提交 `%LOCALAPPDATA%\SicnuEduToolkit`、`data/`、`pdf_exporter_data/`、`*.bin`、`*.log` 或含学号、姓名、密码、Cookie、真实成绩单截图的内容。
- **不上传大体积 `.exe` / `.zip` / `.msi`**：发行安装包由 GitHub Actions 或 Releases 发布，不进入 Git 历史。
- **不绕过学校风控与验证码**：图形验证码、滑块或企业微信/短信二次认证必须交由用户本人交互完成。
