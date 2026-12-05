# 参与贡献（Contributing Guide）

欢迎川师大同学及开源开发者一起维护与改进 **川师教务工具箱**（`课表小窗` + `教务PDF导出工具`）！

---

## 1. 本地开发环境配置

需要 Windows 10/11、Python 3.11+ 与 Microsoft Edge：

```powershell
git clone <你的 Fork 或本仓库地址>
cd 课表小窗
pip install -r requirements.txt
```

### 从源码运行

- 启动桌面课表小窗：

```powershell
python app.py
```

- 启动教务 PDF 导出工具：

```powershell
python pdf_exporter/main.py
```

---

## 2. 打包单文件 `.exe`

```powershell
# 打包教务 PDF 导出工具
python -m PyInstaller --noconfirm --clean pdf_exporter/教务PDF导出.spec
```

构建产物默认生成在 `dist/`，`.gitignore` 已屏蔽二进制、构建缓存及个人数据目录。

---

## 3. 提交 Issue 与 Pull Request 规范

1. **Fork 本仓库**，从 `main` 拉取功能分支（如 `feat/new-report`、`fix/cas-mfa`）。
2. 修改代码后，确保 `python -m py_compile` 全部源码通过，且实测对应功能可用。
3. 提交 PR 时请使用仓库自带的 PR 模板，简要说明改动背景、兼容影响与测试情况。
4. 欢迎新增更多教务报表端点（见 `pdf_exporter/sicnu_client.py` 中的 `REPORT_CATALOG`）、优化界面或适配新学期系统改版。

---

## 4. 隐私与安全红线（提交前必查）

- **严禁提交个人数据**：切勿提交 `data/`、`pdf_exporter_data/`、`*.bin`、`*.log` 或测试产生的个人课表、成绩单 PDF、Cookie、学号、姓名与密码。
- **不上传大体积 `.exe` / `.zip`**：二进制发行包统一通过 GitHub Releases 发布，不进入 Git 版本历史。
- **不绕过学校系统风控与验证码**：遇到图形验证码、滑块或企业微信/短信二次验证时，均需交由用户本人交互完成。
