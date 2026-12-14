# B 模块交接说明（Spark 分析与 PCA → C 建模）

B 已用 A 在提交 `d702ae8` 导出的底表完成 Spark 统计、相关性分析和 PCA。C 可以按同一份特征清单训练两版模型，最后把模型和三校预测交回 B 复核。

## 1. 数据版本和学校划分

输入是 `data/processed/panel_from_mongo.parquet`，共 **1,604 条、47 所学校、10 个省份**。数据来源、覆盖范围和填补规则以 [A 的交接手册](handoff-a-to-bc.md) 和 [数据字典](data-dictionary.md) 为准。

| 数据 | 学校 | 行数 |
| --- | --- | ---: |
| 训练 | 其余 44 所学校 | 1,490 |
| 外部验证 | 中山大学 S001、广州大学 S049、深圳大学 S050 | 114 |

外部验证集按学校整组留出，三校分别有 28、26、60 条记录。编码、标准化、PCA、模型训练和调参均在训练侧完成，三校用于模型选定后的最终验证。主键是 `school_id + province + year`。预测目标是最低录取位次 `min_rank`，值越小表示排名越靠前。

2021–2026 年外部记录依次为 10、10、10、29、29、26 条。外部表新增 `is_proxy` 与 `confidence`，只用于溯源与分组复核。中大 16 条、广大 15 条为第三方转载，深大为 0 条。请重新生成 test，旧版缺少 55 条。

训练表 Git 文件 MD5 为 `467de650ab80f91c6a298a58bc47a120`，与 main 一致。C 的 66026c2 划分脚本得到训练 1,133、验证 357、外部 114 条。Windows 下 pandas 2.2.2 默认读取会改变部分 PCA 小数末位，指纹为 0b31c1415764 / 64b7c95b0429。以相同学校名单用 `pd.read_csv(..., float_precision="round_trip")` 读取原表，按 C 的列序加 split 列，CRLF 序列化后复现 879782bac7b6 / 6d2e2c80a888。统一为 LF 后与 C 已提交的 train、val 文件逐字节相同。

## 2. C 先拿哪些文件

在仓库根目录运行下列命令。B 在 Windows 上用 Python 3.12、JDK 17 和 PySpark 3.5.2 实跑，结果默认按这里的命令写到仓库旁边的 `B-results`。

```powershell
$env:PYSPARK_SUBMIT_ARGS = '--master local[2] pyspark-shell'
python -m src.analysis.panel_analysis --output ../B-results
python -m src.analysis.plot_pca ../B-results
```

| 文件 | 用途 |
| --- | --- |
| `features_train.csv` | 用于训练的 1,490 条记录 |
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

## 4. C 交回什么，B 怎么复核

- **模型与预处理**。附复跑命令、依赖版本、训练配置及实际训练和调参划分。
- **逐条预测表**。线性基线和主模型各一份，均覆盖同样的 114 个外部主键。CSV 列为 `school_id,province,year,prediction`，预测值用位次原单位。
- **初步评估材料**。提供 MAE、RMSE、R²，以及特征重要性、残差分析和拟展示的图，供 B 与独立结果对照。

B 按实际划分检查三校有无进入训练和调参，复跑预测，然后用底表真实位次独立复算。每个模型使用单独的复核目录。

```powershell
python -m src.analysis.validate_predictions --predictions external_predictions.csv --output ../B-results/validation-main
```

脚本检查预测主键是否完整且唯一，输出 `metrics.json` 和 `residuals.csv`。正残差表示预测位次比实际靠后。B 对比整体、分校和按 is_proxy 分组的误差，再反馈特征重要性、残差和图表的核对意见。正式复核随 C 的模型交付开展。
