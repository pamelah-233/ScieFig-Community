# ScieFig 使用说明 / Getting started

## 下载与安装 / Download and install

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

安装包无需另装 Python。 / The installers run without a separate Python installation.

[历史版本 / Previous releases](https://github.com/pamelah-233/ScieFig-Community/releases) · [1.2.3](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.2.3)

## 1.3.0 出图与组版 / Plotting and figure assembly

先在 **Layout** 选一张结果图，调整坐标轴、图例和各组样式。单图可以直接导出。需要组图时，点 **Send to Composer**，把统计图、条带图、显微图或外部 SVG 放在同一页。

In **Layout**, select a result and adjust its axes, legend and series styles. Export the chart on its own or choose **Send to Composer** to combine plots, blots, micrographs and imported SVGs on one page.

在 **Composer** 中多选子图，统一宽度或高度，再调整间距。返修时，选中保留来源的子图，点 **Edit source** 编辑副本，再点 **Save in place**。这样能保留子图的位置和尺寸，其他子图也不会移动。

In **Composer**, select several panels to match their widths or heights and set the spacing. To revise a linked panel, choose **Edit source**, edit the copy and select **Save in place**. The panel keeps its size and position, and the other panels stay in place.

裁切时框选要保留的区域，按 Enter 应用，按 Esc 取消。保存 `.sfig` 工程以便继续编辑，再导出 SVG、PDF、PNG 或 TIFF。

Draw a box around the area to keep. Press Enter to apply the crop or Esc to cancel. Save the editable project as a `.sfig` file, then export SVG, PDF, PNG or TIFF.

[Windows 1.3.0 构建源码 / Windows build source](https://github.com/pamelah-233/ScieFig-Community/tree/880eb34ec17aee7c4ff217f9672afc8affb780d7) · [macOS 1.3.0 构建源码 / macOS build source](https://github.com/pamelah-233/ScieFig-Community/tree/f431d6dfce142429095d8b8fa2560b9d4640f527)

## 源码运行 / Running from source

### 中文

下面是默认分支的源码运行说明。1.3.0 的打包源码按平台列在[发布页](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.3.0)。

1. 安装 Python 3.14，创建虚拟环境。
2. 安装依赖：`python -m pip install -r requirements.txt`。
3. 运行：`python main.py`。
4. qPCR 可先导入 `sample_data/qpcr_phase2_sample.csv`。这是标明 Demo 的合成数据，
   用于熟悉导入、分组、统计、Layout 和导出操作。
5. 显微图像先检查像素标定，再选择功能和方法。分割后使用原图／叠加和逐对象
   校对确认结果，统计前检查每张图是否作为正确的独立重复。

普通图像处理、统计和排版使用主 Python 环境。离线神经模型通过单独 worker
运行；只有模型推理受 CPU/GPU 选择影响。公开源码候选包含三份已授权微调权重与 TRUEFAD 转换权重，原始 cyto3/nuclei
另按打包文档中的固定上游来源取得。请先阅读 `packaging/models/PUBLIC_MODEL_STATUS.json`，不要把私有安装目录里的
模型直接重新上传，也不要将缺少模型误认为算法自动切换到别的方法。

Style PDF/图像处理在本地运行。OCR 需提供 Tesseract 与相应 traineddata；开发
环境路径为 `build/local_style_runtime/tesseract`。对应运行库和模型齐备后才可
按 `packaging/README.md` 打包。公开完整安装包还需核验实际依赖声明与安装结果。

Windows worker 使用单独的 Python 3.12.10 环境和
`packaging/requirements-cellpose-windows.txt`；主程序继续用 Python 3.14。
构建 worker 的入口为 `packaging/build_cellpose.ps1`，其中三份微调权重和
TRUEFAD 权重已经随公开源码候选提供。原始两份权重使用固定来源：

- cyto3: https://huggingface.co/spaces/mouseland/cellpose/resolve/b97a37a6237a937c862ad6b6a0ab4ca7adf0925e/cyto3
- nuclei: https://raw.githubusercontent.com/kevinjohncutler/omnipose-models/7730bdbf94d2e92d6f73b929c35d8870015eb682/nucleitorch_0

将两份文件路径分别传给 `-ModelPath` 和 `-NucleiModelPath`。模型副本应保留
`docs/MODEL_LICENSE_REVIEW.md` 及 `LICENSES` 中的模型声明；此处不替代上游数据权利说明。

真实数据回归为显式选择：`SCIEFIG_TEST_IHC_TIFF` 和 `SCIEFIG_TEST_OVERLAY`
可指向自己有权使用的本地文件；不设置时相关真实数据测试跳过。

### English

These instructions apply to the default branch. The [1.3.0 release page](https://github.com/pamelah-233/ScieFig-Community/releases/tag/community-v1.3.0) links to the exact source used for each platform.

- Create a Python 3.14 virtual environment and install `requirements.txt`.
- Run `python main.py`; use the labelled synthetic qPCR CSV for a first run.
- Confirm calibration and review saved contours before interpreting measurements.
- Neural inference uses a separately prepared worker and licensed model weights.
  The source candidate includes four approved local weights. Stock cyto3/nuclei
  are acquired separately from the pinned upstream sources. Data-rights notes remain applicable.
- Read `THIRD_PARTY_NOTICES.md`, the model-status manifest, and
  `docs/OPEN_SOURCE_READINESS.md` before distributing a build.

