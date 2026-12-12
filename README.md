# Pipeline Hatch

A configuration-driven DCC (Digital Content Creation) application launcher for VFX/animation pipelines. Built with PySide6.

面向影视/动画管线的、配置驱动的 DCC 启动器。PySide6 实现。

> **Version / 版本：2.4.0**
> **Status / 状态：** development preview — the launcher honours `config/env.yaml` · 开发预览，启动器已接入 `config/env.yaml`；453 tests

## 功能 / Features

- 🚀 **Launch DCC Applications / 启动 DCC** — Maya, Houdini, Nuke with proper environment setup · 带完整环境启动 Maya / Houdini / Nuke
- ⚙️ **Configuration-Driven / 配置驱动** — All DCC paths, flags, and environment variables defined in YAML · DCC 路径、开关、环境变量全部写在 YAML
- 🖥️ **Cross-Platform / 跨平台** — macOS, Linux, and Windows · macOS / Linux / Windows
- 📁 **Project Browser / 项目浏览** — Browse project, sequence, shot, and file hierarchies · 项目 / 序列 / 镜头 / 文件层级浏览
- 🔄 **Auto-Refresh / 自动刷新** — A file system watcher updates file lists · 文件系统监视器自动更新列表
- 📝 **Logging / 日志** — Rotating file logs with console output · 轮转文件日志 + 控制台输出
- 🏷️ **Department-First / 部门优先** — the department owns the work folder and the `DEPARTMENT` env var; the DCC only decides which application opens it · 部门拥有工作目录和 `DEPARTMENT` 变量，DCC 只决定用哪个应用打开
- 🌍 **Layered Environment / 分层环境** — derived values plus a reviewable `config/env.yaml` (`global` / `show` / `dcc` / `department`), edited in the settings panel with a one-click Revert · 推导值 + 可在设置面板编辑、一键 Revert 的 `config/env.yaml`（四层作用域）
- 🆕 **Project Creation / 新建项目** — name, roots, and a dry-run preview of exactly which folders and overrides will be written, then the real thing · 名称、根路径、精确到条目的 dry-run 预览，确认后才真建
- 🧪 **Fully Tested / 测试覆盖** — 453 unit tests over all core modules · 453 项单元测试覆盖全部核心模块

## 快速开始 / Quick Start

### 前置 / Prerequisites

- Python 3.10 or later · Python 3.10+
- PySide6
- PyYAML

### 安装 / Installation

```bash
# Clone / 克隆
git clone https://github.com/FrankShao832/pipeline-hatch.git
cd pipeline-hatch

# Install with pip (recommended) / pip 安装（推荐）
pip install -e .

# Or with dev dependencies / 含开发依赖
pip install -e ".[dev]"

# Or install dependencies manually / 或手动装依赖
pip install -r requirements.txt
```

### 运行 / Running

```bash
# Run the launcher / 启动器
pipeline-hatch

# Or from a checkout, without installing (both forms work)
# 或在源码树里不安装直接跑（两种写法都行）
python -m launcher.main
python launcher/main.py
```

### 桌面启动（薄壳） / Desktop launch (thin shell)

Double-clickable shells live in `launcher/` and delegate to `launcher/launch.py`, which runs **the current working tree** (installed `pipeline-hatch` entry point first, `env/bin/python -m launcher.main` otherwise). They replace the packaged `Pipeline Hatch.app`: a PyInstaller bundle ships an explicit `config/` whitelist, so new config files never reach it until it is rebuilt.

可双击的壳放在 `launcher/`，转调 `launcher/launch.py`，跑的是**当前工作树**（优先已安装的 `pipeline-hatch` 入口，否则 `env/bin/python -m launcher.main`）。它们取代打包的 `Pipeline Hatch.app`：PyInstaller 包带的是写死的 `config/` 白名单，新配置文件不重新打包永远进不去。

```bash
python3 launcher/launch.py --print-command    # show what would run, no GUI / 只打印将执行的命令，不弹界面

cp -R "launcher/macos/Pipeline Hatch.app" ~/Applications/                 # macOS
cp "launcher/linux/Pipeline Hatch.desktop" ~/.local/share/applications/   # Linux
# Windows: launcher/windows/PipelineHatch.bat (edit the LAUNCHER= path)
```

See `launcher/README.md` for resolution order and the one machine-specific path each shell keeps.
解析顺序与各壳里唯一与机器相关的路径见 `launcher/README.md`。

## 词表：部门 vs DCC / Vocabulary (department vs DCC)

Two axes, never interchangeable — full version in [`docs/VOCABULARY.md`](docs/VOCABULARY.md):

两个轴，互不代替——完整版见 [`docs/VOCABULARY.md`](docs/VOCABULARY.md)：

| Axis / 轴 | What it decides / 决定什么 | Where it lives / 存在于 |
|:--|:--|:--|
| **department** (`fx` / `comp` / `lighting` / `model` / …) | who owns the work: folder, approvals, farm pool, version counters · 谁拥有这份工作：目录、审批、农场池、版本计数 | path segment, `DEPARTMENT`, database column · 路径段、`DEPARTMENT`、数据库列 |
| **dcc** (`maya` / `houdini` / `nuke` / `katana`) | which application opens it · 用哪个应用打开 | launch target, file extensions, command flags, provenance · 启动目标、扩展名、命令行、provenance |

Work folders are department-named. A department that runs several applications nests the application inside it:

工作目录以部门命名。一个部门跑多个应用时，应用嵌在部门下面：

```
<project_root>/<show>/<seq>/<shot>/<department>             # e.g. …/cy_city_0010/comp
<project_root>/<show>/<seq>/<shot>/<department>/<dcc>        # e.g. …/demo_shot/fx/houdini
```

The launcher starts with **Select your department** unset: a work folder is only resolved once a department is chosen. The DCC alone is not enough, and app-named folders such as `<shot>/nuke` are kept only as a legacy fallback for trees that have not been migrated.

启动器初始是 **Select your department** 未选状态：选了部门才解析工作目录。光有 DCC 不够；`<shot>/nuke` 这类应用名目录只作为未迁移旧树的兼容兜底保留。

See also `docs/VOCABULARY.md` for the six rules (a dcc name never carries data identity; version counters are scoped to department + publish type; …).
六条规则见 `docs/VOCABULARY.md`（DCC 名不承载数据身份；版本计数按部门 + 产物类型；……）。

## 配置 / Configuration

### DCC 设置 / DCC Settings (`config/dcc.yaml`)

Define DCC applications with their paths, flags, and environment variables:

定义 DCC 的路径、开关与环境变量：

```yaml
dcc:
  maya:
    name: "Maya"
    role: "maya"
    app_name: "Maya.app"
    executable: "/Applications/Autodesk/maya2026/Maya.app/Contents/MacOS/Maya"
    flags:
      file: "-file"
      project: "-proj"

  houdini:
    name: "Houdini"
    role: "houdini"
    app_name: "Houdini FX 20.5.613.app"
    ...

  nuke:
    name: "Nuke"
    role: "nuke"
    app_name: "Nuke16.0v3.app"
    ...

pipeline:
  # Canonical department vocabulary — the data axis (names the work folder).
  # 规范部门词表——数据轴（给工作目录命名）。
  departments:
    - model
    - rig
    - anim
    - layout
    - fx
    - lighting
    - comp
  env_vars:
    - DCC                 # application to launch (maya/houdini/nuke/katana) / 要启动的应用
    - DEPARTMENT          # department that owns the work (fx/comp/…) / 拥有这份工作的部门
    - CACHE_ROOT
    - PROJECT_ROOT
    - PUBLISH_ROOT
    - SHOW
    - SEQ
    - SHOT
    # PIPELINE_* mirrors — the publisher's primary source
    # PIPELINE_* 镜像——发布器的主来源
    - PIPELINE_PROJECT
    - PIPELINE_SEQUENCE
    - PIPELINE_SHOT
    - PIPELINE_DEPARTMENT
    - PIPELINE_DCC
    - PIPELINE_USER
    # dev data root and its sibling roots / 开发数据根及其兄弟根
    - DEV
    - ASSET_ROOT
    - RENDER_ROOT
```

`ROLE` was renamed to `DCC` on 2026-09-08; `DEPARTMENT` is the second axis and is what names the shot work folder.
`ROLE` 已于 2026-09-08 更名为 `DCC`；`DEPARTMENT` 是第二个轴，负责给镜头工作目录命名。

### 环境覆盖 / Environment Overrides (`config/env.yaml`)

The launcher derives most of a launch environment from the context (`SHOW`, `SEQ`, `CACHE_ROOT`, `ASSET_ROOT`, …). Anything a human decides *on top* of that lives here, one file, nested by scope, low → high:

启动环境的大部分由上下文推导（`SHOW`、`SEQ`、`CACHE_ROOT`、`ASSET_ROOT`……）。**人决定的那部分**住在这里——一个文件、按作用域嵌套、由低到高：

```yaml
version: 1
scopes:
  global:
    "":
      OCIO: {value: "${DEV}/color/aces_cg.ocio"}
  show:
    CyberPunk:
      ASSET_ROOT: {value: "${DEV}/assets2/CyberPunk", description: "vendor drop"}
  dcc:
    houdini:
      HOUDINI_PATH: {value: "${DEV}/tools/houdini/&"}
  department:
    fx:
      RENDER_ROOT: {value: "${DEV}/renders/CyberPunk/fx"}
```

- Values are stored verbatim and `${VAR}` is expanded when they are **resolved**, so one file stays readable and machine-independent.
  值按原样保存，`${VAR}` 在**解析时**展开——文件保持可读、与机器无关。
- Writes are atomic (`.env.yaml.tmp` → `os.replace`) and every save keeps the previous bytes as `env.yaml.bak.<epoch-ms>` — that is what the panel's **Revert** restores.
  写入是原子的（`.env.yaml.tmp` → `os.replace`），每次保存把旧字节留成 `env.yaml.bak.<epoch-ms>`——面板的 **Revert** 恢复的就是它。
- The store is only ever written by the settings panel, and only at `show` scope in this version; `derived` values are never stored (two truths = drift).
  store 只由设置面板写入，本版只写 `show` 层；`derived` 值永不落盘（两份真相 = drift）。
- **A launch reads it.** `build_env_context()` produces the derived layer, `merge_env_store()` lays the store on top, and that merged mapping is what the DCC process receives — the panel's preview and the real launch call the same function, so a value you edit cannot be "saved but not injected".
  **启动会读它。** `build_env_context()` 产出推导层，`merge_env_store()` 把 store 叠上去，合并结果就是 DCC 进程拿到的环境——面板预览与真实启动走同一个函数，改过的值不可能"存了但没注入"。
- Two dev tools read the same code from a terminal: `tools/print_env.py` (the resolved environment, `--export` for `NAME=value`) and `tools/verify_launch_env.py` (runs a probe *inside* mayapy / hython / Nuke with the launcher's env and prints what the DCC actually sees).
  两个终端工具复用同一份代码：`tools/print_env.py`（打印解析后的环境，`--export` 出 `NAME=value`）与 `tools/verify_launch_env.py`（按启动器的方式组装 env，在 mayapy / hython / Nuke **里面**跑探针，打印 DCC 实际看到的变量）。

### 项目设置 / Project Settings (`config/projects.yaml`)

Define project roots and publish paths:
定义项目根与发布路径：

```yaml
projects:
  - name: "Demo"
    root: "${DEV}/projects/y_pipeline_projects"
    publish_root: "${DEV}/projects/y_pipeline_publish"
    enabled: true
```

## 项目结构 / Project Structure

```
pipeline-hatch/
├── config/                    # YAML configuration / YAML 配置
│   ├── dcc.yaml              # DCC application settings / DCC 设置
│   └── projects.yaml         # Project list and paths / 项目与路径
├── docs/
│   └── VOCABULARY.md         # Department vs DCC, path templates, rules / 部门 vs DCC、路径模板、规则
├── launcher/
│   ├── main.py               # Application entry point / 入口
│   ├── launch.py             # Stdlib desktop launcher (no Qt import) / 纯标准库桌面启动
│   ├── core/                 # Core logic / 核心逻辑
│   │   ├── config_manager.py # YAML config loader (singleton) / YAML 加载（单例）
│   │   ├── launch_env.py     # The environment a launch injects (one impl) / 启动注入的环境（唯一实现）
│   │   ├── env_store.py      # config/env.yaml: read, atomic write, backup / 读、原子写、备份
│   │   ├── env_resolver.py   # Layered resolve: derived < global < … < dept / 分层解析
│   │   └── dcc_manager.py    # DCC factory (singleton) / DCC 工厂（单例）
│   ├── dcc/                  # DCC implementations / DCC 实现
│   │   ├── base_dcc.py       # Abstract base class / 抽象基类
│   │   ├── dcc_maya.py       # Maya / Maya 实现
│   │   ├── dcc_houdini.py    # Houdini / Houdini 实现
│   │   └── dcc_nuke.py       # Nuke / Nuke 实现
│   ├── ui/                   # User interface / 界面
│   │   ├── main_window.py    # Main window / 主窗口
│   │   ├── settings_window.py# Settings panel (3 columns, no tabs) / 设置面板（三栏无 tab）
│   │   ├── viewmodels.py     # Scope-ordered env view-models / 按作用域排序的视图模型
│   │   ├── fakes.py          # Fixture data source for the settings panel / 设置面板的假数据源
│   │   ├── widgets/          # Pages, selectors, trees, badges / 页面、选择器、树、徽标
│   │   └── imgs/             # Icons / 图标
│   └── utils/
│       └── logger.py         # Logging / 日志
├── tests/                    # Unit tests (453 tests) / 单元测试（453 项）
└── plan/                     # Development plans (local only, not tracked) / 开发计划（仅本地）
```

## 开发 / Development

### 跑测试 / Running Tests

```bash
# Run all tests / 全部测试
pytest tests/ -v

# Run with coverage / 带覆盖率
pytest tests/ --cov=launcher --cov-report=term-missing

# Run one file / 单个文件
pytest tests/test_config.py -v
```

### 类型检查 / Type Checking

```bash
pyright
```

### 架构 / Architecture

The application follows a clean three-layer architecture:
三层架构，依赖向内：

```
┌─────────────────────────────────────┐
│            UI Layer                  │
│  main_window.py / settings_window.py│
│  (layout, events, user interaction)  │
├──────────────────┬──────────────────┤
│   Core Layer     │   DCC Layer      │
│  config_manager  │  base_dcc.py     │
│  dcc_manager     │  dcc_maya.py     │
│  (logic, API)    │  (implementation)│
└──────────────────┴──────────────────┘
```

**Design Patterns / 设计模式：**

- **Singleton / 单例** — ConfigManager, DCCManager, Logger
- **Factory / 工厂** — DCCManager.get_dcc() creates DCC instances by role · 按角色创建 DCC 实例
- **Template Method / 模板方法** — BaseDCC defines the build_command() interface · BaseDCC 定义 build_command() 接口
- **Configuration-Driven / 配置驱动** — All settings in YAML, no hardcoded paths · 配置全在 YAML，不写死路径

## 许可 / License

MIT License — see [LICENSE](LICENSE) for details.
MIT 许可 —— 见 [LICENSE](LICENSE)。
