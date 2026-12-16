# User guide

[中文](user-guide.zh.md) · [Project home](../README.md) · [About](about.en.md)

**Project Leap v1.0.1 (Build 7)** runs on Apple Silicon Macs with macOS 27 or later. You need an internet connection to download the application, install modules, and obtain updates. Analysis runs locally.

## 1. Install or upgrade the main application

1. On the [v1.0.1 release page](https://github.com/DingchengWang/Project-Leap/releases/tag/v1.0.1), download `Project-Leap-1.0.1-macOS-arm64.dmg`.
2. If you already use Project Leap, finish active analyses and reviews, then quit the app. Leave its data and settings folders in place.
3. Open the DMG and drag **Project Leap.app** to **Applications**. If you are upgrading, replace the previous copy of the app.
4. When copying finishes, eject the DMG and launch Project Leap from Applications.

The public DMG contains the main app only. Project Leap installs the analysis modules you choose and downloads their dependencies.

### If macOS blocks the first launch

This build uses an ad hoc signature and has not been notarized by Apple. macOS may report that the developer cannot be verified or that Apple cannot check the app for malicious software.

Only proceed if you trust the source and have verified that the DMG matches the SHA-256 checksum on the release page.

1. Try opening **Project Leap.app** once, then dismiss the alert.
2. Go to **System Settings → Privacy & Security** and scroll down to the message about the blocked application.
3. Click **Open Anyway**, then confirm **Open** in the next alert. Complete authentication if macOS requests it.

macOS saves the exception for that application. These steps follow [Apple’s official instructions for unnotarized applications](https://support.apple.com/en-us/102445). If an alert says the application will damage your computer or is damaged, investigate that issue separately. If an organization-managed Mac does not allow exceptions, contact its administrator.

## 2. Install analysis modules

1. Select **Modules & Maintenance** in the sidebar.
2. Find the module you need and click **Install analysis module**.
3. Keep the application open and wait for downloading, verification, and installation to finish.
4. The module is ready to use when its status shows **Installed** and its installation button reads **Module ready**.

You can install either module or both. Project Leap also installs the required dependencies. The fluorescence module uses Fiji to review regions of interest.

If an analysis or review is using a component, finish that work before installing or repairing a module. Check the installed version on its card. A GitHub release may appear before the app’s update catalog offers that version.

<!-- leap-media:start guide-modules -->
<figure class="media-figure">
<a class="media-link" href="site-content/assets/images/app-modules-en.png"><img src="site-content/assets/images/app-modules-en.png" alt="The module cards show the installed versions and separate repair controls." width="1948" height="1068" loading="lazy" decoding="async"></a>
<figcaption>The module cards show the installed versions and separate repair controls.</figcaption>
</figure>
<!-- leap-media:end guide-modules -->

## 3. Choose a module and start an analysis

Select an installed module in the sidebar to open its **Analysis Workspace**. Each module guide covers image selection, channel assignments, analysis, review, and saving results.

| Module | Purpose | Guide |
| --- | --- | --- |
| **Astrocyte Fluorescence Intensity Measurement** | Measure fluorescence intensity within astrocyte regions of interest and review those regions in Fiji. | [Fluorescence module user guide](https://github.com/DingchengWang/Project-Leap-2D-Integrated-IHC-fluorescence-analysis/blob/main/docs/guide.en.md) |
| **Cell Counting** | Review candidate cells identified from DAPI and the support channel, edit the count, and save the confirmed results. | [Cell Counting user guide](https://github.com/DingchengWang/Project-Leap-Cell-Counting/blob/main/docs/guide.en.md) |

During analysis, **Run details** shows progress and messages. You can switch to other pages or modules while it runs, then start another analysis once the current one finishes.

**Fluorescence analysis.** Before starting, use **Remove** or **Change image** in the upper-right corner of **Image import**. The source TIFF stays in place. **Current Display Preview** identifies the channel and Z plane shown. In Fiji, choose **Measure Now** for direct measurement or **Review ROIs** to inspect and edit regions first. New results include `Astrocyte Fluorescence Intensity Report.txt`. Earlier jobs may retain `IHC_2D_Analysis_Report.txt`.

**Cell counting.** Under **Display channels and colors**, click a channel’s color swatch to open the macOS Colors panel. Choose a color or enter a hex code under **Color Sliders → RGB Sliders**. Click **Reset** on the channel row to restore its default. Colors affect the review image and saved overlay, without changing automatic detection.

The counting editor saves edits as a draft. Click **Confirm & save Astrocyte count** to save a numbered overlay, CSV table, and session record. After a successful save, the editor closes. Reopen the count and confirm again to save another revision.

## 4. View and manage saved analyses

Open **Jobs & Results**. Jobs are grouped by module. Click a record to expand **Job details** and view its status, result previews, and output files.

- Click a preview or filename to open the corresponding file. For a completed job, **Open results folder** opens its output directory.
- Expand **Run details** to view saved records of the software, inputs, parameters, review, and time taken. The available details depend on what was recorded for that job.
- For counting jobs with session images, click **Reopen count** to edit a confirmed result or **Continue count review** to resume an unfinished review.
- Click **Refresh storage** to update the estimated disk space each analysis uses within application storage.

### Keep a count editable or free up space

Keep the session images if you plan to resume review. You can edit a count on its saved maximum-intensity projection even if the original TIFF is temporarily unavailable. To rerun analysis or revisit the original Z planes, keep the original TIFF. If you move it, use **Locate original image…** in the counting editor. Project Leap checks that the file matches the job.

After confirming a count and closing the editor, click **Delete session images** in **Job details** to see the estimated storage reduction. **Delete permanently** removes the review projections, composite preview, and 3D segmentation labels shared by all revisions. You cannot reopen any revision for review or inspect its original masks afterward. The original TIFF, confirmed counts, CSV files, overlays, and session records remain available. This action always requires confirmation.

<!-- leap-media:start guide-jobs -->
<figure class="media-figure">
<a class="media-link" href="site-content/assets/images/app-jobs-en.png"><img src="site-content/assets/images/app-jobs-en.png" alt="In this synthetic example, Job details shows the confirmed count and the options to reopen the count or delete session images." width="2880" height="1760" loading="lazy" decoding="async"></a>
<figcaption>In this synthetic example, Job details shows the confirmed count and the options to reopen the count or delete session images.</figcaption>
</figure>
<!-- leap-media:end guide-jobs -->

### Delete entire jobs

Click the trash button on a job’s row. To delete several jobs, click **Select**, choose the records, and click **Delete selected**. This permanently deletes their data and results inside the application. Source images and exported copies outside the application data folder remain in place. **Don’t ask again for one month** suppresses job deletion prompts for one calendar month. It does not disable confirmation for **Delete session images**.

## 5. Adjust settings

### Language and appearance

Go to **Settings → Language & appearance**. You can choose **English**, **Español**, or **中文** for the interface language, and **System**, **Light**, or **Dark** for the appearance. Language changes take effect immediately and persist after a restart. System dialogs and Fiji may use their own language settings. Fiji and pages opened in a browser use their own appearance settings.

<!-- leap-media:start guide-appearance -->
<figure class="media-figure">
<a class="media-link" href="site-content/assets/images/app-appearance-en.png"><img src="site-content/assets/images/app-appearance-en.png" alt="Select an interface language and appearance in Settings." width="1828" height="368" loading="lazy" decoding="async"></a>
<figcaption>Select an interface language and appearance in Settings.</figcaption>
</figure>
<!-- leap-media:end guide-appearance -->

### Storage and migration

Open **Settings → Storage & data** and click **Open application data** to see installed components, job records, review data, and saved results in Finder. The default data folder is `~/Library/Application Support/Project Leap Support`. Settings are stored separately in `~/Library/Application Support/Project Leap Settings`.

On first launch after an upgrade, Project Leap verifies and migrates the previous default folders. Custom data locations stay in place. If the app reports a conflict between old and new folders, keep both folders intact until you can verify which contains your data.

To move the data, finish any active work, click **Change storage folder**, and select a **new, empty folder**. Wait for the application to migrate and verify the data and finish restarting. Use this control to change where managed data is stored; moving the folder directly in Finder leaves the application pointing to the old path.

Original input images remain in their original locations. Migrating application data does not move those images or externally exported files. If the application reports that its configured data folder is missing, reconnect the corresponding drive or restore the folder before reopening the application.

### Clear caches

In **Storage & data**, click **Clear cache** and confirm to remove interface caches that can be regenerated and temporary files that are no longer in use. Original images, analysis results, and review data are retained. To remove an analysis and its saved data, use job deletion.

### Update the application

Use **Settings → Software updates → Check for Updates** to check the main app and installed modules together. Project Leap waits for components to be free and verifies downloads before installation. When both the app and modules need updating, it can finish installing the downloaded modules after the app restarts.

Starting with v1.0.1, the app shows a three-second countdown before restarting for an update. An upgrade initiated by v1.0.0 still uses the earlier restart behavior. Module-only updates do not restart the app.

### Check and repair a module

In **Modules & Maintenance**, click **Check and Repair** for an installed module. Progress appears only on that module’s card, even when it checks shared components. The application checks the component contents and repairs missing or damaged components using the same version that is currently installed. If full verification passes, it reports that no repair is needed. Use **Check for Updates** to upgrade to an available newer version.

### Remove modules or uninstall the application

**Remove module** in **Modules & Maintenance** removes the module’s runtime components while retaining its job history and results. Shared components still used by other installed modules are retained. If no module needs a shared model or Fiji, the application may ask whether to remove them as well.

**Settings → Uninstall application** offers two options. One retains jobs, final regions of interest, finalized results, and necessary recovery data. The other also permanently deletes the application data folder. Neither option affects original inputs outside that folder. Choose the uninstall option according to the data you need to retain.

## 6. Handle interrupted operations

| What happens | Next step |
| --- | --- |
| Module download or installation fails | Read the message in **Modules & Maintenance**. Restore the network connection if needed, then retry. If an installed module shows **Repair needed**, click **Check and Repair**. |
| Component verification fails | Retry through the application. If it fails again, report the full message and module version through [GitHub Issues](https://github.com/DingchengWang/Project-Leap/issues). |
| A maintenance button is unavailable | Finish the analysis, review, or update currently using the components, then retry. |
| An analysis fails or is interrupted | In **Jobs & Results**, check the job’s message and **Run details**, then follow the module guide for the affected step. Repair the module when the message explicitly identifies a component problem. |
| A result preview does not load | Click the preview to open the original output file, or use **Open results folder**. |
| A migrated counting job is missing some review totals in Run details | Use **Open results folder** to check `pending_count`, `excluded_count`, and `deleted_count` in `Cell_Count_Session.json`. The confirmed count is preserved. |
| A source image or application data folder cannot be found | Restore the original location or reconnect the drive. If a counting source image has moved, use the relocation control within its session. |

When reporting a problem, include the Project Leap version, module version, macOS version, the operation that failed, and the full message. Attach images only if you are authorized to share the image data.
