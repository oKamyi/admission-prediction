# B 模块交接说明（Spark 分析与 PCA → C 建模）

更新于 2026-12-14，依据 [Issue #13 验收清单](https://github.com/oKamyi/admission-prediction/issues/13#issuecomment-7694017030)。A 的底表版本为 `d702ae8`，B 已完成 Spark 重导、PCA 和历史缺失值实验。正式外部评估等待 C 的逐条预测。

## C 接手时先做这三步

1. 在包含 B 新结果和 C 建模代码的工作目录中，读取[训练侧表](../src/analysis/results/features_train.csv)、[三校外部表](../src/analysis/results/features_external.csv)和[特征清单](../src/analysis/results/feature_manifest.json)。历史填补表仅供报告和探索性图表使用。
2. 用 C 分支 `66026c2` 的划分脚本重新生成 test。在仓库根目录执行下方命令，先写入独立目录，核对 1,133 / 357 / 114 行、`panel_cross_check.stale=false` 和下文指纹。确认后再让评估程序读取新版划分，避免误读旧的 59 行。
3. 固定模型后再评估三校。每个模型交回一份 114 行预测，格式见第 5 节。B 将按原始位次独立复算。

```powershell
python src/modeling/split_data.py --features-dir src/analysis/results --output ../B-results/splits-114
```

## 1. 数据版本和学校划分

输入是 `data/processed/panel_from_mongo.parquet`，共 **1,604 条、47 所学校、10 个省份**。数据来源、覆盖范围和填补规则以 [A 的交接手册](handoff-a-to-bc.md) 和 [数据字典](data-dictionary.md) 为准。

| 数据 | 学校 | 行数 |
| --- | --- | ---: |
| 训练与内部验证 | 其余 44 所学校 | 1,490 |
| 外部验证 | 中山大学 S001、广州大学 S049、深圳大学 S050 | 114 |

外部验证集按学校整组留出，三校分别有 28、26、60 条记录。编码、标准化、PCA、模型训练和调参均在训练侧完成，三校用于模型选定后的最终验证。主键是 `school_id + province + year`。预测目标是最低录取位次 `min_rank`，值越小表示排名越靠前。

2021–2026 年外部记录依次为 10、10、10、29、29、26 条。外部表新增 `is_proxy` 与 `confidence`，只用于溯源与分组复核。中大 16 条、广大 15 条为第三方转载，深大为 0 条。请重新生成 test，旧版缺少 55 条。

清洗表 `panel_clean.csv` 的 Git 文件 MD5 为 `9e897ea7e5686be0536789a74433f0b4`，全表计划数 375 条有值，1,229 条留空。考生总数和夏季考生数分列审计，混合口径的 `province_segment_count` 不参与分析或建模。

训练表 Git 文件 MD5 为 `467de650ab80f91c6a298a58bc47a120`，与 main 一致。C 的 66026c2 划分脚本得到训练 1,133、验证 357、外部 114 条。Windows 下 pandas 2.2.2 默认读取会改变部分 PCA 小数末位，指纹为 0b31c1415764 / 64b7c95b0429。以相同学校名单用 `pd.read_csv(..., float_precision="round_trip")` 读取原表，按 C 的列序加 split 列，CRLF 序列化后复现 879782bac7b6 / 6d2e2c80a888。统一为 LF 后与 C 已提交的 train、val 文件逐字节相同。

## 2. 文件用途与 Spark 复现

在仓库根目录运行下列命令。B 在 Windows 上用 Python 3.12、JDK 17 和 PySpark 3.5.2 实跑，结果默认按这里的命令写到仓库旁边的 `B-results`。

```powershell
$env:PYSPARK_SUBMIT_ARGS = '--master local[2] pyspark-shell'
python -m src.analysis.panel_analysis --output ../B-results
python -m src.analysis.plot_pca ../B-results
```

| 文件 | 用途 |
| --- | --- |
| `features_train.csv` | 1,490 条训练侧记录，含内部验证学校 |
| `features_external.csv` | 用于最终预测的 114 条记录。按清单取输入列，实际位次留作对答案 |
| `feature_manifest.json` | 两版模型的输入列及其顺序、编码映射、目标列和学校划分 |
| `rank_by_*.csv`、`matched_year_change.csv` | 分组位次统计、同省同校相邻年份对比 |
| `coverage.csv`、`pearson_train.csv` | 字段覆盖率、训练侧相关系数及每对字段的样本数 |
| `pca_variance.csv`、`pca_weights.csv`、`figures/` | PCA 方差、权重及结果图 |

本次生成的结果随分支提交到 [B 的结果目录](../src/analysis/results/)。C 可以直接读取，也可以用同一版底表复现。绘图在 Windows 上用了 Matplotlib `3.9.1.post1`，仓库依赖文件仍登记 `3.9.1`。详见 [B 分析报告和复现说明](report/b-analysis.md)。

## 3. 建模时怎么用

1. 从 `feature_manifest.json` 按顺序读取 `baseline_features` 或 `pca_features`。两版共用年份、省份编码、院校层次编码。原始版保留教师数和在校生数，PCA 版用 `pc1` 替代这两列。
2. 用 `min_rank` 作标签。CSV 中形如 `6263.0` 的位次可无损转成整数。把主键保留到预测结果中以便回查。训练输入按 manifest 取列。
3. 按[小组项目方案](project-plan.md)跑线性回归基线及随机森林或 XGBoost。原始特征版和 PCA 版用同一学校划分比较。若在训练侧做交叉验证或调参，按 `school_id` 分组，并在每折的训练侧重新执行 [fit_features](../src/analysis/panel_analysis.py)，再用该折拟合的变换处理该折验证集。上表导出的特征是用全部训练学校拟合的，适合最终训练和三校复核。
4. 训练完保存模型及对应的预处理，记录用的是哪一版输入列和运行命令，便于 B 重跑。

本轮 PC1 解释了师资和学生规模两列 **94.25% 的方差**。原始版与 PCA 版的预测效果要通过实测比较。两版均排除预算、批次线、考生数和计划数。外部仅深大广东 2022–2026 的 5 条有计划数，其余 109 条留空。旧字段 plan_count_imputed=True 现在表示缺失。若另外做下一年预测，需要按预测时点核对输入字段的可用性。

## 4. 缺失值实验如何解读

按课件第 73 页做填补，第 82 页构造分差。运行 `python -m src.analysis.impute_history` 可重建[历史分析表](../src/analysis/results/imputation/historical_estimates.csv)与[遮挡测试结果](../src/analysis/results/imputation/mask_check.csv)。原始底表和两份建模特征表均未被该实验修改。实验只使用 44 校，外部三校不提供参照，也不填补。

| 字段 | 原缺失行 | 填补行 | 仍缺失行 | 依据 |
| --- | ---: | ---: | ---: | --- |
| 最低录取分 | 96 | 56 | 40 | 山东同年同科类按位次线性插值，缺少两侧参照或分数倒挂时跳过 |
| 学校预算 | 927 | 318 | 609 | 按 985、211 分组，每校只计一次，覆盖 9 所缺预算的学校 |
| 总报名人数 | 868 | 33 | 835 | 同省按年份插值，涉及 1 个省年组合 |
| 夏季考生数 | 969 | 76 | 893 | 同省按年份插值，涉及 2 个省年组合 |

共填补 **483 个单元格**。同一学校或省年的估计会出现在多行，不能当作 483 个独立观测。原列保留，`_analysis` 为分析值，`_basis` 记录参照，`_method` 区分原值 observed、插值 linear、均值 mean 和缺失 missing。绘图时应区分实测与估计。招生计划缺失处继续留空，平均分、平均位次整列缺失，无从估算。

遮挡已知数据后，69 个可插值位次点平均差 1.62 分，最大差 13 分。20 所学校的预算均值法平均差 10.99 亿元，中位数法 11.95 亿元。两类考生人数仅有 5 和 4 个可测点，结果仅作参考。这些数字衡量填补误差，不能代表模型预测位次的效果。

**防止数据泄漏**。分差可用行从 1,498 增至 1,554，其中 56 行带 `over_line_estimated` 标记。补分用到了真实位次，跨年插值用到了后续年份。禁止把该历史表直接拼入预测输入。若另做预算实验，每折仅用该折训练学校重新计算均值。

## 5. C 交回什么，B 怎么复核

- **模型与预处理**。附复跑命令、依赖版本、训练配置及实际训练和调参划分。
- **逐条预测表**。线性基线和主模型各一份，均覆盖同样的 114 个外部主键。CSV 列为 `school_id,province,year,prediction`，预测值用位次原单位。
- **初步评估材料**。提供 MAE、RMSE、R²，以及特征重要性、残差分析和拟展示的图，供 B 与独立结果对照。

B 按实际划分检查三校有无进入训练和调参，复跑预测，然后用底表真实位次独立复算。每个模型使用单独的复核目录。

```powershell
python -m src.analysis.validate_predictions --panel data/processed/panel_clean.csv --predictions external_predictions.csv --output ../B-results/validation-main
```

脚本检查预测主键是否完整且唯一，输出 `metrics.json` 和 `residuals.csv`。正残差表示预测位次比实际靠后。B 对比整体、分校和按 is_proxy 分组的误差，再反馈特征重要性、残差和图表的核对意见。正式复核随 C 的模型交付开展。

验收时核对整体 114 条、分校 28 / 26 / 60 条、非转载 83 条和转载 31 条。现阶段仅用测试数据验证过脚本能拒绝少 55 条的旧格式输入、接受 114 个完整主键并分组。正式 MAE、RMSE、R² 待预测到齐后填写。外部三校不含 211 高校，且转载记录集中在中大和广大，解读结果时要说明这两项限制。

## 6. Issue #13 四项待办与复核进度（2026-12-14）

| 原任务 | 本轮结果 | 后续 |
| --- | --- | --- |
| B1 字段适配（T-A） | 已改为两列考生人数并更新覆盖表与清单 | 随 B 分支交付 |
| B2 外部表（T-B） | 114 行、来源列齐全，训练表未改 | C 取新版重新划分并核对指纹 |
| B3 是否另留 211 | [PR #8 已结帖](https://github.com/oKamyi/admission-prediction/pull/8#issuecomment-7693926493)，沿用三校，不另留 S017 或 S021 | 答辩说明外部集没有 211 |
| B4 独立验证（T-C、T-D） | 脚本已测试，完成覆盖率、跨省统计和同批换标签的线性基线 | 等 C 交 114 行逐条预测后复算正式指标 |

[独立复核与答辩摘要](report/b-analysis.md#异常筛查与跨省比较)使用实测数据。对照 [C 的留言](https://github.com/oKamyi/admission-prediction/issues/13#issuecomment-7670675384)，分差覆盖一致。按 44 校、同校同年最少两省、有夏季人数的 583 行计算，跨省对数标准差中位数为 0.352 → 0.258，C 给出 0.378 → 0.277。方向一致，数值未对齐。请 C 提供使用的底表版本、学校和省份筛选、最少省数及标准差分母，并确认换标签实验的模型、折号与 R² 汇总方式。B 的独立基线不能替代 C 的正式评估。

## 7. 待 C 决定，尚未启动

是否增加预算填补对照实验？建议在 C 的 34 所训练校上沿用同一组五折、同一模型与同一位次目标，比较不加预算、按院校层次均值填补、按层次中位数填补。每折仅从拟合学校按校去重计算统计量。普通本科在 44 校中没有可用预算，请先确认是否限于有参照的层次，并让三组使用完全相同的样本。报告折外 MAE、RMSE、R² 和覆盖范围，不动外部三校。第 4 节只是对估算值本身做遮挡测试，此处模型实验等 C 确认再做。
