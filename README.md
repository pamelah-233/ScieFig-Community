# ScieFig 1.3.0 · macOS

Apple Silicon（arm64）正式版本的 PyQt6 源码。此分支提供分析、绘图和排版应用的源码，不含安装包、运行库、原始科研数据或打包后的模型权重。

PyQt6 application source for the Apple Silicon (arm64) edition. Installers, runtimes, research data and packaged model weights are not stored in this branch.

[安装包与历史发布 / Installers and releases](https://github.com/pamelah-233/ScieFig-Community/releases) · [运行源码 / Run from source](docs/GETTING_STARTED.md)

## 从分析到组图 / From analysis to figure assembly

在 qPCR、Western blot、荧光、IHC 或明场模块中，选中结果后可单独导出，也可以从 Layout 送入 Composer 排版。保留了来源信息的子图可回原模块编辑副本，修改后在整页原位置更新。工程可保存、重开，并导出 SVG、PDF 或 PNG。

Select a result in qPCR, Western blot, fluorescence, IHC or Brightfield. Export it individually or send it from Layout to Composer. Where source information is available, edit a copy in the original module and update it in place. Save and reopen projects or export figures as SVG, PDF or PNG.

## 开始使用 / Getting started

使用 Python 3.12.14，安装 `requirements.txt`，再运行 `python main.py`。模型推理所需的独立 worker 和权重恢复步骤见[使用说明](docs/GETTING_STARTED.md)和 [macOS 构建说明](packaging/README.md)。

With Python 3.12.14, install `requirements.txt` and run `python main.py`. Neural inference needs a separate worker and model files. See the [guide](docs/GETTING_STARTED.md) and [macOS build instructions](packaging/README.md).

[AGPL-3.0-only](LICENSE) · [第三方声明 / Third-party notices](THIRD_PARTY_NOTICES.md) · [模型授权 / Model notices](packaging/models/PUBLIC_MODEL_STATUS.json) · [反馈 / Issues](https://github.com/pamelah-233/ScieFig-Community/issues)
