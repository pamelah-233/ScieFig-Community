# ScieFig community source: getting started

## 中文

1. 安装 Python 3.14，创建虚拟环境。
2. 安装依赖：`python -m pip install -r requirements.txt`。
3. 运行：`python main.py`。
4. qPCR 可先导入 `sample_data/qpcr_phase2_sample.csv`。这是标明 Demo 的合成数据，
   用于熟悉导入、分组、统计、Layout 和导出操作。
5. 显微图像先检查像素标定，再选择功能和方法。分割后使用原图／叠加和逐对象
   校对确认结果，统计前检查每张图是否作为正确的独立重复。

普通图像处理、统计和排版使用主 Python 环境。离线神经模型通过单独 worker
运行；只有模型推理受 CPU/GPU 选择影响。本源码分支只含模型说明，不含权重和独立运行库。要重建 worker，请从[已发布、按提交固定的模型目录](https://github.com/pamelah-233/ScieFig-Community/tree/98561e62bb4906c399f7d8cbd4b73319f1fe5bb1/packaging/models)取得下列六个文件，保留原名放入 `packaging/models/`：

- `cyto3_dapi_reviewed_v1`
- `cyto3_he_fiber_boundary_v1`
- `cyto3_laminin_final_v1` 和 `cyto3_laminin_final_v1.json`
- `truefad_myotube.pt` 和 `truefad_myotube.json`

权重使用和分发受各自的声明约束，见 [模型清单](../packaging/models/PUBLIC_MODEL_STATUS.json)。

Style PDF/图像处理在本地运行。OCR 需提供 Tesseract 与相应 traineddata；开发
环境路径为 `build/local_style_runtime/tesseract`。对应运行库和模型齐备后才可
按 `packaging/README.md` 打包。公开完整安装包还需核验实际依赖声明与安装结果。

Windows worker 使用单独的 Python 3.12.10 环境和
`packaging/requirements-cellpose-windows.txt`；主程序继续用 Python 3.14。
构建 worker 的入口为 `packaging/build_cellpose.ps1`，构建前应恢复上面列出的权重及元数据。原始两份权重使用固定来源：

- cyto3: https://huggingface.co/spaces/mouseland/cellpose/resolve/b97a37a6237a937c862ad6b6a0ab4ca7adf0925e/cyto3
- nuclei: https://raw.githubusercontent.com/kevinjohncutler/omnipose-models/7730bdbf94d2e92d6f73b929c35d8870015eb682/nucleitorch_0

将两份文件路径分别传给 `-ModelPath` 和 `-NucleiModelPath`。模型副本应保留
`docs/MODEL_LICENSE_REVIEW.md` 及 `LICENSES` 中的模型声明；此处不替代上游数据权利说明。

真实数据回归为显式选择：`SCIEFIG_TEST_IHC_TIFF` 和 `SCIEFIG_TEST_OVERLAY`
可指向自己有权使用的本地文件；不设置时相关真实数据测试跳过。

## English

- Create a Python 3.14 virtual environment and install `requirements.txt`.
- Run `python main.py`; use the labelled synthetic qPCR CSV for a first run.
- Confirm calibration and review saved contours before interpreting measurements.
- Neural inference uses a separately prepared worker and licensed model weights.
  The four adapted/converted weights are not in this tree. Restore the six files listed above from the [pinned public model directory](https://github.com/pamelah-233/ScieFig-Community/tree/98561e62bb4906c399f7d8cbd4b73319f1fe5bb1/packaging/models) into `packaging/models/`. Stock cyto3/nuclei
  are acquired separately from the pinned upstream sources. Data-rights notes remain applicable.
- Read `THIRD_PARTY_NOTICES.md`, the model-status manifest, and
  `docs/MODEL_LICENSE_REVIEW.md` before distributing a build.

## 划痕分析模型 / Scratch assay models

划痕分析的两个像素分类模型由应用直接加载，不属于 Cellpose worker。请按下表取得与 Windows 1.2.7 公开构建源码中相同的模型文件，保留原名放入 `resources/models/`，与同名 JSON 放在一起。训练与验证图像的来源及署名见[第三方声明](../THIRD_PARTY_NOTICES.md#scratch-assay-model-provenance)。

The app loads the Scratch assay models directly, outside the Cellpose worker. Restore these files from the pinned public Windows 1.2.7 build source into `resources/models/` beside the corresponding JSON metadata. For dataset attribution, see the [third-party notices](../THIRD_PARTY_NOTICES.md#scratch-assay-model-provenance).

| 文件 / File | SHA-256 |
| --- | --- |
| [`scratch_gap_forest_v1.npz`](https://raw.githubusercontent.com/pamelah-233/ScieFig-Community/98561e62bb4906c399f7d8cbd4b73319f1fe5bb1/resources/models/scratch_gap_forest_v1.npz) | `07bf8133e223f1671a367c9fb45d6b66674f1a47ec236273383cb9d0470967d3` |
| [`scratch_gap_verifier_v1.npz`](https://raw.githubusercontent.com/pamelah-233/ScieFig-Community/98561e62bb4906c399f7d8cbd4b73319f1fe5bb1/resources/models/scratch_gap_verifier_v1.npz) | `7c2b25b8316d930c741be9d8254fa7e833ed108d3b36cf3ff92d1d00461d801d` |
