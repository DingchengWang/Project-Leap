# Project Leap release history / 主程序版本记录

## v1.0.1 (Build 7)

- **Language.** Choose English, Spanish, or Chinese. Changes take effect immediately and persist after restart.
- **Fluorescence analysis.** Remove or replace a selected image before starting an analysis. The preview identifies its channel and Z plane. New reports use the title and filename `Astrocyte Fluorescence Intensity Report` and `Astrocyte Fluorescence Intensity Report.txt`.
- **Cell counting.** The analysis channel description now distinguishes DAPI from the support channel. Click a color swatch to use the macOS Colors panel, enter a hex value, or reset the display color.
- **Saved counts.** You can delete review images and 3D segmentation labels after confirming a count. This permanently disables further review of every revision. The original TIFF, confirmed counts, CSV files, overlays, and session records remain available.
- **Storage.** Project Leap migrates verified default folders to `Project Leap Support` and `Project Leap Settings`. It preserves custom data locations and can resume module updates staged before the folder migration.
- **Maintenance.** Repair progress appears only on the selected module. Starting with this version, the main app shows a three-second countdown before restarting to install an update. Module-only updates do not restart the app.

See the [user guide](docs/user-guide.en.md) for installation and saved data. The [fluorescence](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/releases/tag/v1.1.2) and [counting](https://github.com/DingchengWang/Project-Leap-Cell-Counting/releases/tag/v1.0.1) modules have separate releases.

### 中文说明

- **界面语言**新增西班牙语。切换语言后立即生效，重启后保留选择。
- **荧光分析**开始前可以移除或更换图像。预览图会标明当前通道和 Z 层。新报告的标题为 `Astrocyte Fluorescence Intensity Report`，文件名为 `Astrocyte Fluorescence Intensity Report.txt`。
- **细胞计数**简化了 DAPI 和辅助通道的用途说明。点击通道色块可用 macOS 系统调色盘选色或输入十六进制色码，也可以恢复默认颜色。
- **计数任务**确认后可删除审核图像和三维分割标签。删除后，该任务的所有版本都无法再继续审核。原始 TIFF、已确认计数、CSV 表格、叠加图和会话记录仍会保留。
- **存储与迁移**会将核验通过的默认数据和设置目录分别迁移至 `Project Leap Support` 和 `Project Leap Settings`。自定义数据位置保持不变。迁移前已暂存的模块更新可在重启后继续安装。
- **维护与更新**只在发起修复的模块上显示进度。从本版起，主程序因更新即将重启时会显示三秒倒计时。仅更新模块时不重启。

安装和数据管理步骤见[使用指南](docs/user-guide.zh.md)。[荧光模块](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/releases/tag/v1.1.2)和[计数模块](https://github.com/DingchengWang/Project-Leap-Cell-Counting/releases/tag/v1.0.1)分别发布。

## v1.0.0 (Build 1)

The [first desktop release](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.0) introduced the modular Mac application with local analysis, saved jobs, and in-app component management.

[首个桌面版本](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.0)支持在 Mac 上进行本地分析、保存任务，并在软件内安装和管理组件。
