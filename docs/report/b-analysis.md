# B 模块 · Spark 分析、PCA 与模型复核

输入为 A 在提交 d702ae8 更新的 MongoDB 导出底表。课程第 11 讲第 11–20、30、51–56 页介绍了本模块采用的 Spark SQL、DataFrame 和 PySpark 文件读写。第 8 讲第 32–35 页对应标准化、主成分权重和得分。

## 复现

在仓库根目录，用已配置 Java 和 PySpark 的环境执行。输出目录位于仓库旁边。

```powershell
$env:PYSPARK_SUBMIT_ARGS = '--master local[2] pyspark-shell'
python -m src.analysis.panel_analysis --output ../B-results
python -m src.analysis.plot_pca ../B-results
```

默认读 Parquet。也可以为分析脚本传入 `--input data/processed/panel_clean.csv`。绘图脚本使用 Matplotlib。本机用 3.9.1.post1 的 Windows wheel 生成图，仓库依赖文件仍为 3.9.1。Windows 本次运行使用 Java 17、Python 3.12 和 PySpark 3.5.2。

## 已验证的分析结果

- 1,604 条记录，47 校、10 省。训练学校共 1,490 条，外部留出 114 条。留出的 S001 中山大学有 28 条，S049 广州大学 26 条，S050 深圳大学 60 条。
- `rank_by_*.csv` 给出分组内的样本数、学校数和最低位次四分位数。`matched_year_change.csv` 固定省份和学校，比较相邻两年都有记录的样本。比如广东 2023 到 2024 年的 35 所匹配学校，12 所的最低位次靠前、23 所靠后。省份和年份的全样本汇总会受覆盖学校变化影响。
- 训练数据中，师资和学生规模的 Pearson 相关系数为 0.885。它们与最低位次的相关系数约为 −0.454 和 −0.406。相关系数来自面板记录，重复出现次数更多的学校权重更高，也可能混合院校层次、省份等因素。
- 训练侧预算覆盖 589/1,490，批次线覆盖 1,490/1,490。总报名人数和夏季考生数分开统计，分别覆盖 694 和 586 条。最低分减批次线得到的分差 over_line 覆盖训练侧 1,394 条、外部 104 条。分差使用当年录取结果，仅作描述分析。
- 招生计划在训练侧有 370 条、外部有 5 条实值，剩下 1,229 条保留为空。相关系数仅用成对非空值计算。外部 114 条中 31 条为第三方转载，保留来源标记用于复核。
- 将训练记录中的师资和学生数标准化后，PC1 解释了 94.25% 的方差，按预设累计解释方差 ≥90% 的规则保留 PC1。两个输入在 PC1 的权重绝对值均为 0.707。主成分方向的正负由算法决定。
- `pca_variance.csv`、`pca_weights.csv` 和 `figures/` 包含方差解释、权重和图。二维图用于检查投影，建模版本使用 manifest 指定的主成分。

## 给 C 的接口

- `features_train.csv` 和 `features_external.csv` 按整校拆分。目标是 `min_rank`，主键是 `school_id + province + year`。
- `feature_manifest.json` 的 `baseline_features` 为年份、独热编码及原始师资和学生数，`pca_features` 用 PC1 替换后两列。请按清单选列。位次、录取分数、来源字段和学校编号只用于目标、核对或追溯。
- 训练集内做交叉验证时，在每折训练学校上重新调用 `fit_features`，用同一折模型变换验证侧。导出的特征表使用全部训练学校拟合转换，适合最终训练与三校验证。学校层特征是当前底表的口径，若另外验证未来年份，要核对特征在预测时点是否已知。

## B 独立复核

C 交付模型、复跑命令、实际训练划分和逐条预测后，先检查三校从未用于预处理拟合、调参和训练，再用交付模型复跑外部集。每个候选模型各给一份 CSV，必需列为 `school_id,province,year,prediction`。

```powershell
python -m src.analysis.validate_predictions --predictions external_predictions.csv --output ../B-results/validation
```

脚本从底表独立读取真实位次，拒绝重复、缺失或多余的预测主键，导出整体、分校及按 is_proxy 分组的 MAE、RMSE、R²、平均有符号误差，以及逐条残差。正的残差表示预测位次比实际靠后。用同一批 114 条分别复核线性基线和主模型，然后对比误差。正式结果等待 C 的模型和预测表。
