# ScieFig 1.2.7

## Windows x64

| 安装包 / Installer | 说明 / Details |
| --- | --- |
| [Windows 完整安装包 / Full installer](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.2.7/ScieFig_1.2.7_Windows_Setup.exe) | 含离线模型及 CPU、NVIDIA CUDA 运行库 / Includes offline models, CPU and NVIDIA CUDA runtime |
| [Windows CPU 安装包 / CPU installer](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.2.7/ScieFig_1.2.7_Windows_CPU_Setup.exe) | 含离线模型及 CPU 运行库 / Includes offline models and CPU runtime |
| [Windows 纯英文 CPU 安装包 / English-only CPU installer](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.2.7/ScieFig_1.2.7_Windows_English_CPU_Setup.exe) | 纯英文界面，含离线模型及 CPU 运行库 / English-only interface with offline models and CPU runtime |

两个 CPU 包支持[现有 NVIDIA GPU 补充包](https://github.com/pamelah-233/ScieFig-Community/releases/download/community-v1.2.2/ScieFig_GPU_cellpose3_torch212_win64_v1.zip)。 / The CPU editions support the existing optional NVIDIA GPU component.

> [!IMPORTANT]
> **Windows 11 智能应用控制 / Smart App Control**
>
> 如果 Windows 提示智能应用控制阻止了 ScieFig 或其模型组件，请在 Windows 安全中心查看拦截信息。关闭智能应用控制会影响整台电脑。 / If Windows reports that Smart App Control blocked ScieFig or a model component, review the block in Windows Security. Turning off Smart App Control affects the entire PC.

[Windows 构建源码 / Build source](https://github.com/pamelah-233/ScieFig-Community/tree/@WINDOWS_COMMIT@) · [安装验收 / Installer checks](https://github.com/pamelah-233/ScieFig-Community/actions/runs/@WINDOWS_RUN@)

Windows 验收覆盖三个安装包的安装、启动退出、WB 示例、CPU 模型推理、旧版升级和 ND2 像素对照。CUDA 实际推理需在 NVIDIA 硬件上验证。 / Windows checks cover installation of all three packages, startup and shutdown, the WB example, CPU inference, upgrading an earlier installation, and ND2 pixel fidelity. CUDA inference requires verification on NVIDIA hardware.

## macOS

等待 macOS 最终安装包验收。 / Final macOS installer verification is pending.

## 更新内容 / What's new

- 图像浏览器支持批量校色、校色前后对照和去虚焦。 / The image browser adds batch color matching, before-and-after preview, and defocus correction.
- 支持 SVS、MRXS 扫片预览，按原始分辨率批量裁切并保留标定。 / Browse SVS and MRXS slides and export native-resolution crops with scale calibration.
- 改进 Transwell 计数、WB 裁切及荧光视口。 / Improved Transwell counting, WB cropping, and the fluorescence viewport.
- Composer 支持将图片直接拖到画布，并修复空白素材占位和 SVG 图表编辑后的散点显示。 / Composer accepts images dropped directly onto the canvas and fixes blank asset placeholders and scatter markers after editing SVG charts.
