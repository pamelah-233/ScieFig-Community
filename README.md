# ScieFig

[![Downloads](https://img.shields.io/github/downloads/pamelah-233/ScieFig-Community/total?label=Downloads)](https://github.com/pamelah-233/ScieFig-Community/releases)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-5865A8)](#下载--downloads)

ScieFig 是一款桌面软件，用于显微图像定量、实验数据分析与绘图，以及论文组版。  
ScieFig is a desktop application for quantifying microscopy images, analyzing and plotting experimental data, and assembling figures for publication.

## 下载 / Downloads

当前正式版为 [ScieFig 1.3.0](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.3.0)。 / The current stable release is ScieFig 1.3.0.

### Windows x64 · Windows 10 / 11

| 安装包 / Installer | 适用情况 / Choose this if |
| --- | --- |
| [完整离线包 / Full offline installer](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.3.0/ScieFig_1.3.0_Windows_Setup.exe) | 需要 NVIDIA GPU 加速。内置离线模型、CPU 和 CUDA 运行库。 / Choose this for NVIDIA GPU acceleration. Includes offline models and both CPU and CUDA runtimes. |
| [CPU 安装包 / CPU installer](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.3.0/ScieFig_1.3.0_Windows_CPU_Setup.exe) | 使用 CPU 分析，希望下载更小的安装包。内置离线模型和 CPU 运行库。 / Choose the smaller download for CPU analysis. Includes offline models and the CPU runtime. |

安装后从开始菜单打开 ScieFig。 / Open ScieFig from the Start menu after installation.

> [!IMPORTANT]
> **Windows 11 智能应用控制 / Smart App Control**
>
> 如果 Windows 提示智能应用控制拦截了 ScieFig 或模型组件，请在 **Windows 安全中心 → 应用和浏览器控制** 查看拦截提示。关闭智能应用控制会影响整台电脑。
>
> If Windows reports that Smart App Control blocked ScieFig or a model component, check **Windows Security → App & browser control**. Turning off Smart App Control affects the whole PC.

### macOS

| 安装包 / Installer | 适用机型 / Supported Macs |
| --- | --- |
| [Apple Silicon DMG · 1.3.0](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.3.0/ScieFig_1.3.0_macOS_arm64.dmg) | Apple 芯片 Mac。此版本未经 Apple 公证。 / For Macs with Apple silicon. This build is not notarized by Apple. |
| [Intel DMG · 1.2.7](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.2.7/ScieFig_1.2.7_macOS_x86_64.dmg) | Intel Mac 请继续使用 1.2.7。 / Intel Macs remain on 1.2.7. |

打开 DMG，将 ScieFig 拖入「应用程序」。 / Open the DMG and drag ScieFig to Applications.

### Linux

Ubuntu x86-64 的 CPU 安装包保留在 1.2.6。  
Version 1.2.6 remains available for Ubuntu x86-64 on CPU. [下载 .deb / Download .deb](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.2.6/ScieFig_1.2.6_Ubuntu_amd64_CPU.deb)

[安装与使用 / Getting started](docs/GETTING_STARTED.md) · [所有版本 / All releases](https://github.com/pamelah-233/ScieFig-Community/releases)

## 1.3.0 更新 / What's new in 1.3.0

先在 **Layout** 选一张结果图，调整坐标轴、图例和各组样式。单图可以直接导出。需要组图时，点 **Send to Composer**，把统计图、条带图、显微图或外部 SVG 放在同一页。

In **Layout**, select a result and adjust its axes, legend and series styles. Export the chart on its own or choose **Send to Composer** to combine plots, blots, micrographs and imported SVGs on one page.

在 **Composer** 中多选子图，统一宽度或高度，再调整间距。返修时，选中保留来源的子图，点 **Edit source** 编辑副本，再点 **Save in place**。这样能保留子图的位置和尺寸，其他子图也不会移动。

In **Composer**, select several panels to match their widths or heights and set the spacing. To revise a linked panel, choose **Edit source**, edit the copy and select **Save in place**. The panel keeps its size and position, and the other panels stay in place.

![将子图 b 的柱形图改成带散点的箱线图，使用合成数据 / Panel b revised from bars to a box plot with individual points using synthetic data](https://raw.githubusercontent.com/pamelah-233/ScieFig-Community/1d2a6abef89cd295a29a79c2ad575eea0e2d4dd8/docs/showcase/1.3.0/workflow-03-source-revision.png)

CCK-8、划痕和 Transwell 结果也可单独出图。整页支持非破坏性裁切和 SVG、PDF、PNG、TIFF 导出。 / CCK-8, scratch and Transwell results also support standalone charts. Composer supports non-destructive cropping and SVG, PDF, PNG and TIFF export.

[1.3.0 发布说明与图示 / Release notes and illustrated workflow](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.3.0)

## 早期更新 / Earlier updates

### 1.2.7 更新 / What's new in 1.2.7

- **扫片浏览与裁切 / Whole-slide viewing and cropping**。在图片浏览器里打开 SVS 或 MRXS，按通道调色。每张扫片可保留各自的选区，也可锁定裁切尺寸继续处理下一张。批量导出原分辨率 PNG，沿用扫片自带的像素标定。 / View and adjust SVS and MRXS slides in the image browser. Keep a separate selection for each slide or reuse the same crop dimensions. Export crops in batches as native-resolution PNGs with the source calibration when available.
- **批量校色 / Batch color matching**。用一张参考图统一一批 H&E 或其他明场染色图的颜色。可分屏预览，并按原尺寸导出。 / Match a batch of H&E or other stained brightfield images to one reference. Compare the result in split view and export at the original dimensions.
- **轻度去虚焦 / Mild defocus correction**。提供自适应与 Wiener–Hunt 两种方法。实验性的 Restormer 需要另选模型文件。 / Choose adaptive correction or Wiener–Hunt for mild defocus. Experimental Restormer requires a separate model file.
- **组版与图像处理 / Composer and image workflows**。可以从文件夹直接把图片拖进 Composer 画布。修复 SVG 图表文字编辑、Western blot 重复裁切和荧光视口跳动，改进蓝紫染色 Transwell 图的计数。 / Drag images from a folder straight onto the Composer canvas. This release fixes SVG label editing, duplicate Western blot crops, and fluorescence view jumps, and improves counting on blue-violet Transwell images.

![两个 40× H&E 视野的校色前后及共用参考图 / Two 40× H&E fields before and after color matching, with the shared reference](docs/showcase/1.2.7/he-color-matching.jpg)

[1.2.7 发布说明与示例 / 1.2.7 release notes and examples](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.2.7)

### 1.2.6 · Western blot 与实验测定 / Western blot and assays

- **Western blot**。拖动泳道两侧的定量边界，切换绝对灰度与归一化结果，并把统计表导出到 Excel。 / Drag the lane boundaries, switch between absolute and normalized values, and export the statistics to Excel.
- **实验测定 / Assays**。在同一工作台做 IHC、Transwell 计数或划痕测量。划痕的宽度和面积可自动计算，边界可手动调整和导出。 / Use one workbench for IHC, Transwell counting, and scratch assays. Measure gap width and area, then edit the boundaries and export them.
- **表格导入 / Table import**。qPCR 可读取更多仪器结果表。已有时间或剂量分组的 CCK-8 吸光度表可直接汇总并绘图。 / Import more qPCR instrument formats and plot CCK-8 absorbance tables with defined time or dose groups.
- **分割复核 / Segmentation review**。在明场和荧光叠加图上对照结果表编号，按原图尺寸导出。DAPI 的默认分割减少同一细胞核被重复切分的情况。 / Match labeled objects to the results table and export overlays at native size. The default DAPI settings reduce splits within individual nuclei.

![Transwell 计数标记和划痕边界 / Transwell count markers and scratch boundaries](docs/showcase/1.2.6/assays.png)

左图取自 Xia 等（2023）图 4C 的侵袭实验原图 `T-1 241.tif`，右图为 Mariotto 等（2026）划痕数据集中的 `Snap-58_209.png`。两张图等比例缩放，图上的标记和边界由 ScieFig 生成。  
The left image is the original invasion field `T-1 241.tif` for Xia et al. (2023), Fig. 4C. The right image is `Snap-58_209.png` from the scratch dataset by Mariotto et al. (2026). Both were scaled for display. ScieFig generated the markers and boundaries. [Transwell 论文 / Paper](https://doi.org/10.1371/journal.pone.0291693) · [原始数据 / Raw data](https://doi.org/10.6084/m9.figshare.24114909.v1) · [划痕数据集 / Scratch dataset](https://doi.org/10.5281/zenodo.21779854) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

![模拟 DAPI 视野的分割对比 / Segmentation comparison on a simulated DAPI field](docs/showcase/1.2.6/dapi.png)

[1.2.6 发布说明 / 1.2.6 release notes](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.2.6)

### 1.2.4 · ND2 导入与更新提示 / ND2 import and update checks

修复部分 ND2 读取时的卡顿和崩溃。Windows 包含旧版 ND2 所需的 JPEG 2000 解码器。应用可在后台检查正式发布，并在本平台有新版安装包时提供下载入口。  
Fixed freezes and crashes with some ND2 files. Windows installers include the JPEG 2000 decoder needed by legacy ND2 files. The app checks stable releases in the background and links to a newer installer when one is available for your platform. [1.2.4 发布说明 / 1.2.4 release notes](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.2.4)

### 1.2.3 · 多标记表型与细胞邻域 / Multi-marker phenotypes and cell neighborhoods

先复核 DAPI 核分割，再按各通道的原始信号和阈值识别标记组合。可以测量某组细胞到另一组最近细胞的核质心距离，也可以统计指定半径内的细胞组成。点选细胞即可查看位置、标记信号均值和邻居，结果可导出为 CSV。详细表格按需加载。  
Review the DAPI segmentation, then use raw channel intensities and adjustable thresholds to identify marker combinations. Measure nucleus-centroid distances to the nearest cell of a selected target group, or inspect the cells within a fixed radius. Select a cell to see its position, mean marker intensities, and neighbors. Export the results as CSV. Detailed tables load on demand.

![扁桃体的多标记表型和细胞邻域 / Marker phenotypes and cell neighborhoods in tonsil tissue](docs/showcase/1.2.3/tonsil-overview.png)

<details>
<summary>核分割与最近邻测量截图 / Screenshots of segmentation and nearest-neighbor measurement</summary>

![复核 DAPI 核轮廓 / Reviewing DAPI nuclear contours](docs/showcase/1.2.3/tonsil-nuclei.png)

![选择来源和目标表型 / Selecting source and target phenotypes](docs/showcase/1.2.3/tonsil-nearest-neighbor.png)

</details>

示例使用 Anna Pascual-Reguant 等（2021）发表的 MELC 扁桃体数据，取同一视野的 DAPI、CD3、CD8、CD45 通道。伪彩和轮廓由 ScieFig 生成。表型阈值需用实验对照校准，示例仅展示标记组合。  
The example uses the same field from the DAPI, CD3, CD8, and CD45 channels in the MELC tonsil dataset published by Anna Pascual-Reguant et al. (2021). ScieFig generated the false colors and contours. Calibrate marker thresholds against experimental controls. The example shows marker combinations. [原论文 / Paper](https://www.nature.com/articles/s41467-021-21994-8) · [原始数据 / Dataset](https://doi.org/10.5281/zenodo.3744152) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

[Windows 1.2.5](https://github.com/pamelah-233/ScieFig-Community/releases/tag/windows-v1.2.5) · [macOS 1.2.5](https://github.com/pamelah-233/ScieFig-Community/releases/tag/macos-v1.2.5)

## 分析示例 / Example workflows

### qPCR

导入受支持的 Excel 仪器结果表，识别样本、靶标和 Ct 值，再选内参和对照计算表达量。下图用实测工作簿示范导入和绘图，不做显著性检验。  
Import a supported Excel instrument export to read samples, targets, and Ct values. Select a reference gene and control to calculate expression. The example uses a real workbook to show import and plotting without a test of statistical significance.

![qPCR 样本导入与表达量图 / qPCR sample import and expression plot](docs/showcase/qpcr.jpg)

### Western blot

逐条裁切并对齐条带，标记分组、处理和蛋白，再测量灰度。示例用实测灰度作中心，为每个条件生成三个模拟重复。误差线表示模拟点的标准差，分组和处理标签用于示范排版。  
Crop and align strips, label groups, treatments, and proteins, then measure density. The example generates three simulated replicates per condition around the measured density. Error bars show the simulated standard deviation. Group and treatment labels demonstrate how to lay out the figure.

![Western blot 条带与定量图 / Western blot strips and density plot](docs/showcase/wb.jpg)

### IHC

检测 DAB 阳性区域并测量面积。在同一视野切换原图和叠加图，复核阳性区域。  
Detect DAB-positive regions and measure their area. Toggle between the original and the overlay to review the same field.

![IHC 原图与检测结果 / IHC image and detected regions](docs/showcase/ihc.jpg)

### 荧光核计数 / Fluorescence nucleus counting

选定通道后分割细胞核，逐个检查亮核和暗核的轮廓。可以单独选择用于显示和用于分割的图像。  
Segment nuclei in the selected channel and review contours for both bright and dim nuclei. Choose the display image and the segmentation input independently.

![荧光核轮廓 / Fluorescence nuclear contours](docs/showcase/fluorescence.jpg)

### 明场细胞测量 / Brightfield cell measurements

用 Cellpose 分割细胞，统计数量、面积和尺寸。需要时可先做局部对比增强。  
Segment cells with Cellpose and measure counts, areas, and sizes. Apply local contrast enhancement when needed.

![明场细胞的分割轮廓 / Brightfield cell contours](docs/showcase/brightfield.jpg)

### 肌纤维面积与计数 / Muscle-fiber area and count

Laminin 图像可按膜信号分割纤维。H&E 图像可分割肌纤维横截面。两种流程均可按轮廓复核计数和单根面积。  
Segment fibers by membrane signal in Laminin images or by cross-section in H&E images. Review the contours to check counts and individual fiber areas.

![Laminin 肌纤维轮廓 / Muscle-fiber contours from Laminin staining](docs/showcase/laminin.jpg)

![H&E 肌纤维横截面 / Muscle-fiber cross-sections in H&E](docs/showcase/he-fiber.jpg)

这些示例的轮廓由软件从实图生成。实际分析时可按图像调整参数。  
ScieFig generated the contours shown here from real images. Adjust the analysis settings to suit your images.

### 组版与绘图样式 / Figure assembly and plot styles

在 Composer 中排布图片、图表、文字和图形，再导出图版。Style 可从参考图或 PDF 提取绘图样式。  
Arrange images, plots, text, and shapes in Composer, then export the figure. Use Style to extract plot styling from a reference image or PDF.

## 源码与许可 / Source and license

从源码运行需要 Python 3.14。安装 `requirements.txt` 中的依赖后运行 `python main.py`。离线模型的配置步骤见使用说明。  
To run from source, use Python 3.14, install the dependencies in `requirements.txt`, and run `python main.py`. See the guide for offline model setup. [使用说明 / Guide](docs/GETTING_STARTED.md)

[Windows 1.3.0 构建源码 / Windows build source](https://github.com/pamelah-233/ScieFig-Community/tree/880eb34ec17aee7c4ff217f9672afc8affb780d7) · [macOS 1.3.0 构建源码 / macOS build source](https://github.com/pamelah-233/ScieFig-Community/tree/f431d6dfce142429095d8b8fa2560b9d4640f527)

[许可 / License](LICENSE) · [第三方声明 / Third-party notices](THIRD_PARTY_NOTICES.md)

问题反馈和功能需求可提交到 GitHub。 / Use GitHub to report a problem or request a feature. [GitHub Issues](https://github.com/pamelah-233/ScieFig-Community/issues)
