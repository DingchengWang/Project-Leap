# Project Leap release history / 主程序版本记录

## v1.0.2

- After a successful fluorescence analysis, the workspace clears its inputs once the results and final run details are saved. Completed results remain in **Jobs & Results**.
- When you expand a previous job in **Jobs & Results**, it stays open as another task reports progress, finishes, or saves a confirmed count.
- The dots in the analysis progress bar now stay in sync throughout long runs. **Review in Fiji** becomes available when the reviewer is ready.
- Project Leap checks its managed Fiji before fluorescence analysis and directs users to **Check and Repair** if verification fails.

Use the separately released [fluorescence module v1.1.3](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/releases/tag/v1.1.3) for the updated Fiji launch behavior. Cell Counting remains at v1.0.1.

### 中文说明

- 荧光分析成功后，结果和最终运行记录保存完毕，工作台会清空输入。已完成的结果仍可在“**任务与结果**”中查看。
- 后台任务更新进度、运行结束或确认计数时，你正在查看的其他历史记录及其运行细节会保持展开。
- 长时间分析时，进度条上的圆点也能保持同步。审核器就绪后，“**前往 Fiji 审核**”才可用。
- 开始荧光分析前，Project Leap 会检查其管理的 Fiji；校验失败时，引导用户使用“**检查并修复**”。

Fiji 启动方式的更新随[荧光模块 v1.1.3](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/releases/tag/v1.1.3)单独发布。细胞计数模块仍为 v1.0.1。

## v1.0.1

- Spanish is now available under **Settings → Language & appearance**.
- In fluorescence analysis, **Remove** and **Change image** appear at the top right of **Image import**. The preview shows the channel and Z plane. New reports use the filename `Astrocyte Fluorescence Intensity Report.txt`.
- **Cell Counting** now explains the roles of DAPI and the support channel more briefly. Click a channel swatch to select a display color in the macOS Colors panel or enter a hex code. **Reset** restores the default color.
- **Delete session images** frees space after you confirm a count. It permanently removes review images and segmentation labels shared by all revisions. Keep these files to resume review.
- On upgrade, Project Leap migrates the default data and settings folders to `Project Leap Support` and `Project Leap Settings`. It can then finish installing module updates downloaded before the move.
- **Check and Repair** shows progress on the selected module’s card. App updates initiated from v1.0.1 show a three-second countdown before restart.

See the [user guide](docs/user-guide.en.md) for installation and saved data. The [fluorescence](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/releases/tag/v1.1.2) and [counting](https://github.com/DingchengWang/Project-Leap-Cell-Counting/releases/tag/v1.0.1) modules have separate releases.

### 中文说明

- 在“**设置 → 语言与外观**”中可选择西班牙语。
- 荧光分析的“**移除**”和“**更换图像**”按钮位于“**图像导入**”右上角。预览图标明当前通道和 Z 层。新报告的文件名为 `Astrocyte Fluorescence Intensity Report.txt`。
- “**细胞计数**”简化了 DAPI 和辅助通道的用途说明。点击通道色块可打开 macOS 系统调色盘，直接选色或输入十六进制色码。点击“**恢复默认**”可还原默认色。
- 确认计数后，可通过“**删除内部会话图像**”释放存储空间。此操作会永久删除该任务各版本共用的审核图像和分割标签。如需继续审核，请保留这些文件。
- 升级时，软件将原有的默认数据和设置目录分别迁移至 `Project Leap Support` 和 `Project Leap Settings`，随后可继续安装迁移前已下载的模块更新。
- “**检查并修复**”的进度显示在发起检查的模块卡片上。从 v1.0.1 发起主程序更新时，窗口顶部会在重启前显示三秒倒计时。

安装和数据管理步骤见[使用指南](docs/user-guide.zh.md)。[荧光模块](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/releases/tag/v1.1.2)和[计数模块](https://github.com/DingchengWang/Project-Leap-Cell-Counting/releases/tag/v1.0.1)分别发布。

## v1.0.0

The [first desktop release](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.0) introduced the modular Mac application with local analysis, saved jobs, and in-app component management.

[首个桌面版本](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.0)支持在 Mac 上进行本地分析、保存任务，并在软件内安装和管理组件。
