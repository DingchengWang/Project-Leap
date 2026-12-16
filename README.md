# Project Leap

[中文](README_中文.md) · [Website](https://dingchengwang.github.io/Project-Leap/en/)

**Project Leap v1.0.1 (Build 7)** is a Mac application for analyzing astrocytes in multichannel immunohistochemistry (IHC) fluorescence images. It combines open-source segmentation models with an original method for delineating regions of interest (ROIs). The two analysis modules measure fluorescence in different parts of a cell and locate and count cells across Z planes. All scientific computations run locally.

## Install or update

[Download Project Leap v1.0.1 for Mac](https://github.com/DingchengWang/Project-Leap/releases/download/v1.0.1/Project-Leap-1.0.1-macOS-arm64.dmg) · [Release notes](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.1) · [User guide](docs/user-guide.en.md)

Use an **Apple Silicon Mac running macOS 27 or later**. Open the DMG and drag **Project Leap.app** to **Applications**. If you already use Project Leap, finish any analysis or review and quit the app before replacing it. Keep your application data folder in place.

The DMG contains the main application. In **Modules & Maintenance**, install the modules you need. Project Leap downloads the shared analysis environment and model, plus Fiji for fluorescence analysis. To check for updates, go to **Settings → Software updates → Check for Updates**. GitHub releases may appear before they are available in the app.

You can switch between **English**, **Español**, and **中文** in **Settings → Language & appearance**. See the [changelog](CHANGELOG.md) for the new image controls, session storage options, and update behavior. The [earlier standalone fluorescence package](https://dingchengwang.github.io/Project-Leap/en/downloads/#legacy) remains available separately.

## Choose an analysis module

| Module | Input and result | Documentation |
|---|---|---|
| Astrocyte Fluorescence Intensity Measurement | Requires DAPI, eGFP and/or GFAP, and one target channel: KCNN1, KCNN2, KCNN3, or KCNJ10. Measures raw target-channel intensity, including background, in Whole Cell, Soma, and Processes regions on a 2D maximum intensity projection of the selected Z range. Supports Fiji ROI review and exports measurement tables, overlays, and ROI files. GFAP-only analysis is restricted to mature samples. | [Guide](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/blob/main/docs/guide.en.md) · [Source](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis) |
| Cell Counting | Uses DAPI and a separate support channel to locate nuclei and cell bodies. Review cells across Z planes, edit the count, and save a CSV table, a numbered overlay, and a session record. | [Guide](https://github.com/DingchengWang/Project-Leap-Cell-Counting/blob/main/docs/guide.en.md) · [Source](https://github.com/DingchengWang/Project-Leap-Cell-Counting) |

**Keep the original TIFFs** to rerun an analysis or revisit the original Z planes. To resume a count, also keep its internal session images. Deleting those images preserves confirmed results but permanently ends review for every revision of that job.

<!-- leap-media:start readme-workspace -->
<figure class="media-figure">
<a class="media-link" href="docs/site-content/assets/images/app-workspace-en.png"><img src="docs/site-content/assets/images/app-workspace-en.png" alt="The analysis workspace shows the image import area, with available modules on the left." width="3808" height="1776" loading="lazy" decoding="async"></a>
<figcaption>The analysis workspace shows the image import area, with available modules on the left.</figcaption>
</figure>
<!-- leap-media:end readme-workspace -->

## Source and development

This repository contains the desktop application, shared platform code, build tools, and website. The analysis engines live in the two module repositories linked above. Developers can follow the [build instructions](tools/build/README.md) and consult the [interface contract](docs/implementation/CONTRACT.md) for application–engine requests and results.

## Author and licenses

Developed by **Dingcheng Wang**, a neuroscience undergraduate at **The Ohio State University**. [About Project Leap](docs/about.en.md) describes the research affiliation, AI-assisted development, and upstream methods.

Original Project Leap code is licensed under [Apache License 2.0](LICENSE). Third-party software and models retain their own licenses and notices; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
