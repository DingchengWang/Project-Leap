# Project Leap

[English](README.md) · [项目网站](https://dingchengwang.github.io/Project-Leap/zh/)

**Project Leap v1.0.1（Build 7）** 是一款用于分析多通道免疫组化（IHC）荧光图像中星形胶质细胞的 Mac 软件。它结合开源分割模型和原创的细胞框选方法，勾画感兴趣区域（ROI）。两个分析模块分别用于测量细胞不同区域的荧光强度，以及在不同 Z 层定位细胞并计数。所有科学计算均在本机完成。

## 安装与更新

[下载 Project Leap v1.0.1 Mac 版](https://github.com/DingchengWang/Project-Leap/releases/download/v1.0.1/Project-Leap-1.0.1-macOS-arm64.dmg) · [发布说明](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.1) · [使用指南](docs/user-guide.zh.md)

请使用配备 Apple 芯片、运行 **macOS 27 或更高版本**的 Mac。打开 DMG，将 **Project Leap.app** 拖入“**应用程序**”。如果已安装旧版，请先完成当前分析或审核，退出软件后再替换应用，保留原有软件数据目录。

DMG 仅包含主程序。在“**功能与维护**”中选择需要的分析模块，软件会一并下载共享分析环境和模型。安装荧光模块时还会下载 Fiji。进入“**设置 → 软件更新 → 检查更新**”可检查主程序和已安装模块的更新。新版本可能先在 GitHub 发布，随后才在软件内提供。

在“**设置 → 语言与外观**”中可选择 **English**、**Español** 或**中文**。新版的图像操作、会话存储与更新方式见[版本记录](CHANGELOG.md)。此前的[独立荧光分析脚本包](https://dingchengwang.github.io/Project-Leap/zh/downloads/#legacy)仍可单独下载。

## 选择分析模块

| 模块 | 输入与结果 | 文档 |
|---|---|---|
| 星形胶质细胞荧光强度分析 | 需要 DAPI、eGFP 和／或 GFAP，以及 KCNN1、KCNN2、KCNN3、KCNJ10 中的一个目标通道。在选定 Z 区间的二维最大强度投影上，分别测量完整细胞、胞体和突起区域的原始目标通道强度，包含背景信号。支持在 Fiji 中审核 ROI，导出测量表、叠加图和 ROI 文件。GFAP-only 分析仅适用于成熟样本。 | [使用指南](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/blob/main/docs/guide.zh.md) · [源码](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis) |
| 细胞计数 | 使用 DAPI 和独立的辅助通道定位细胞核与胞体。可逐层审核细胞、编辑计数，并保存 CSV 表格、编号叠加图和会话记录。 | [使用指南](https://github.com/DingchengWang/Project-Leap-Cell-Counting/blob/main/docs/guide.zh.md) · [源码](https://github.com/DingchengWang/Project-Leap-Cell-Counting) |

**请保留原始 TIFF**，以便重新分析或查看原始 Z 切片。如果需要继续审核计数，还要保留内部会话图像。删除这些图像后，已确认的结果仍会保留，但该任务的所有版本都无法再继续审核。

<!-- leap-media:start readme-workspace -->
<figure class="media-figure">
<a class="media-link" href="docs/site-content/assets/images/app-workspace-zh.png"><img src="docs/site-content/assets/images/app-workspace-zh.png" alt="分析工作台显示图像导入区，左侧列出可用模块。" width="3808" height="1776" loading="lazy" decoding="async"></a>
<figcaption>分析工作台显示图像导入区，左侧列出可用模块。</figcaption>
</figure>
<!-- leap-media:end readme-workspace -->

## 源码与开发

本仓库保存桌面主程序、共享平台代码、构建工具和网站，两个分析引擎分别保存在上表链接的模块仓库中。开发者可按[构建说明](tools/build/README.md)准备依赖和打包；主程序与引擎之间的请求和结果格式见[接口与数据约定](docs/implementation/CONTRACT.md)。

## 作者与许可

开发者为 **Dingcheng Wang**，**俄亥俄州立大学**神经科学本科生。[关于 Project Leap](docs/about.zh.md)说明研究归属、AI 辅助开发，以及分析中使用的上游方法。

Project Leap 原创代码采用 [Apache License 2.0](LICENSE)。第三方软件与模型保留各自的许可证和声明，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
