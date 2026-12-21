# B 模块交接说明（Spark 分析与 PCA → C 建模）

更新于 2026-12-15。依据 [PR #19 评审](https://github.com/oKamyi/admission-prediction/pull/19#pullrequestreview-6331886906) 和 [Issue #21 最新协议](https://github.com/oKamyi/admission-prediction/issues/21#issuecomment-7705106600)。以下保留项目评测期间的历史交接流程。四档正式冻结已完成。

## 数据隔离范围

评测期间，为减少测试标签泄露及行级文件误提交，B 将逐行特征、异常回查、插值明细、分折清单及含答案的留出表在仓库外生成并保存。C 的交付目录只包含带 cv_fold 的 train.csv 和遮盖四列录取标签的 panel_clean_blind.csv。完整 split_manifest.json 由 B 保留，对外在评测期间仅公布指纹和分折参数，评测侧独立接收预测与计分。

这是流程性防泄露措施。Git 忽略规则只减少误提交，A 的原完整底表、旧分支和历史提交仍可追溯标签。课程项目通过约定的训练输入与独立计分控制信息边界。

2026 年 12 月 19 日，模型训练与选型工作结束，项目组确认停止独立评测。正式评测只完成 2022 年，其余年份未正式提交。完整冻结标签、逐行特征及首年结果在结案后经单独审查归档至 #33（data/evaluation/final/），用于最终结果分析、课程汇报与复现。日常分析及分折仍默认输出到仓库外，避免误提交，也为未来开展新的独立评测保留流程。

## 评测期间的执行顺序（历史）

1. B 核对新版底表和学校层次，重导特征至仓库外。原始划分名单、带答案的留出表、逐行残差均不推送。旧版三校已被查看，只作事后诊断。新 val 用于一次性评估。
2. B 按第 5 节冻结划分，发布汇总和指纹，私下给 C 训练表、训练校折号和遮盖面板。C 只能用训练校拟合与选型，不使用仓库旧表还原标签。
3. C 按 [#21 事前声明](https://github.com/oKamyi/admission-prediction/issues/21) 做按校五折，主模型必含预算，在预算版和预算加规模版中选择。CV MAE 差距小于 1% 时按折间 MAE 标准差选更稳的一版。先确定一个基线和一个主模型，再交付模型、超参数、预处理与复跑命令。B 一次性评分，公开汇总。看到成绩后的调整单列事后分析。

## 1. 三档历史版本和学校划分（d702ae8）

输入是 `data/processed/panel_from_mongo.parquet`，共 **1,604 条、47 所学校、10 个省份**。数据来源、覆盖范围和填补规则以 [A 的交接手册](handoff-a-to-bc.md) 和 [数据字典](data-dictionary.md) 为准。

| 数据 | 学校 | 行数 |
| --- | --- | ---: |
| 训练与内部验证 | 其余 44 所学校 | 1,490 |
| 外部验证 | 中山大学 S001、广州大学 S049、深圳大学 S050 | 114 |

外部验证集按学校整组留出，三校分别有 28、26、60 条记录。编码、标准化、PCA、模型训练和调参均在训练侧完成，三校现仅用于诊断。主键是 `school_id + province + year`。预测目标是最低录取位次 `min_rank`，值越小表示排名越靠前。

2021–2026 年外部记录依次为 10、10、10、29、29、26 条。外部表新增 `is_proxy` 与 `confidence`，只用于溯源与分组复核。中大 16 条、广大 15 条为第三方转载，深大为 0 条。C 已重建 test，三档版指纹为 `36fa05a9894b`。四档版冻结后旧 train / val 指纹作废。

清洗表 `panel_clean.csv` 的 Git 文件 MD5 为 `9e897ea7e5686be0536789a74433f0b4`，全表计划数 375 条有值，1,229 条留空。考生总数和夏季考生数分列审计，混合口径的 `province_segment_count` 不参与分析或建模。

训练表 Git 文件 MD5 为 `467de650ab80f91c6a298a58bc47a120`（历史版本）。C 的 66026c2 划分脚本得到训练 1,133、验证 357、外部 114 条。Windows 下 pandas 2.2.2 默认读取会改变部分 PCA 小数末位，指纹为 0b31c1415764 / 64b7c95b0429。以相同学校名单用 `pd.read_csv(..., float_precision="round_trip")` 读取原表，按 C 的列序加 split 列，CRLF 序列化后复现 879782bac7b6 / 6d2e2c80a888。统一为 LF 后与 C 已提交的 train、val 文件逐字节相同。

## 2. 文件用途与 Spark 复现

在仓库根目录运行下列命令。B 在 Windows 上用 Python 3.12、JDK 17 和 PySpark 3.5.2 实跑，结果默认按这里的命令写到仓库外的 `../B-private/features`。

```powershell
$env:PYSPARK_SUBMIT_ARGS = '--master local[2] pyspark-shell'
python -m src.analysis.panel_analysis --output ../B-private/features
python -m src.analysis.plot_pca ../B-private/features
```

| 文件 | 用途 |
| --- | --- |
| `features_train.csv` | 1,490 条训练侧记录，含内部验证学校 |
| `features_external.csv` | 用于三校诊断的 114 条记录。按清单取输入列，实际位次留作对答案 |
| `feature_manifest.json` | 两版模型的输入列及其顺序、编码映射、目标列和学校划分 |
| `rank_by_*.csv`、`matched_year_change.csv` | 分组位次统计、同省同校相邻年份对比 |
| `coverage.csv`、`pearson_train.csv` | 字段覆盖率、训练侧相关系数及每对字段的样本数 |
| `pca_variance.csv`、`pca_weights.csv`、`figures/` | PCA 方差、权重及结果图 |

逐行明细仅在仓库外生成，汇总示例见 [B 的结果目录](../src/analysis/results/)。以下材料只用于复现旧版，下一轮请使用 B 单独交付的训练数据。绘图在 Windows 上用了 Matplotlib `3.9.1.post1`，仓库依赖文件仍登记 `3.9.1`。详见 [B 分析报告和复现说明](report/b-analysis.md)。

## 3. 历史特征对照（不用于新一轮选型）

1. 从 `feature_manifest.json` 按顺序读取 `baseline_features` 或 `pca_features`。两版共用年份、省份编码、院校层次编码。原始版保留教师数和在校生数，PCA 版用 `pc1` 替代这两列。
2. 用 `min_rank` 作标签。CSV 中形如 `6263.0` 的位次可无损转成整数。把主键保留到预测结果中以便回查。训练输入按 manifest 取列。
3. 按[小组项目方案](project-plan.md)跑线性回归基线及随机森林或 XGBoost。原始特征版和 PCA 版用同一学校划分比较。若在训练侧做交叉验证或调参，按 `school_id` 分组，并在每折的训练侧重新执行 [fit_features](../src/analysis/panel_analysis.py)，再用该折拟合的变换处理该折验证集。上表导出的特征用全部训练侧学校拟合，仅用于历史复现和三校诊断。
4. 训练完保存模型及对应的预处理，记录用的是哪一版输入列和运行命令，便于 B 重跑。

本轮 PC1（旧 44 校 1,490 行口径）解释了师资和学生规模两列 **94.25% 的方差**。原始版与 PCA 版的预测效果要通过实测比较。两版均排除预算、批次线、考生数和计划数。外部仅深大广东 2022–2026 的 5 条有计划数，其余 109 条留空。旧字段 plan_count_imputed=True 现在表示缺失。若另外做下一年预测，需要按预测时点核对输入字段的可用性。

## 4. 缺失值实验如何解读

按课件第 73 页做填补，第 82 页构造分差。运行 `python -m src.analysis.impute_history` 可重建本地历史分析表 `../B-private/imputation/historical_estimates.csv`与[遮挡测试结果](../src/analysis/results/imputation/mask_check.csv)。原始底表和两份建模特征表均未被该实验修改。实验只使用 44 校，外部三校不提供参照，也不填补。

| 字段 | 原缺失行 | 填补行 | 仍缺失行 | 依据 |
| --- | ---: | ---: | ---: | --- |
| 最低录取分 | 96 | 56 | 40 | 山东同年同科类按位次线性插值，缺少两侧参照或分数倒挂时跳过 |
| 学校预算 | 927 | 318 | 609 | 按 985、211 分组，每校只计一次，覆盖 9 所缺预算的学校 |
| 总报名人数 | 868 | 33 | 835 | 同省按年份插值，涉及 1 个省年组合 |
| 夏季考生数 | 969 | 76 | 893 | 同省按年份插值，涉及 2 个省年组合 |

共填补 **483 个单元格**。同一学校或省年的估计会出现在多行，不能当作 483 个独立观测。原列保留，`_analysis` 为分析值，`_basis` 记录参照，`_method` 区分原值 observed、插值 linear、均值 mean 和缺失 missing。绘图时应区分实测与估计。招生计划缺失处继续留空，平均分、平均位次整列缺失，无从估算。

遮挡已知数据后，69 个可插值位次点平均差 1.62 分，最大差 13 分。20 所学校的预算均值法平均差 10.99 亿元，中位数法 11.95 亿元。两类考生人数仅有 5 和 4 个可测点，结果仅作参考。这些数字衡量填补误差，不能代表模型预测位次的效果。

**防止数据泄漏**。分差可用行从 1,498 增至 1,554，其中 56 行带 `over_line_estimated` 标记。补分用到了真实位次，跨年插值用到了后续年份。禁止把该历史表直接拼入预测输入。若另做预算实验，每折仅用该折训练学校重新计算均值。

## 5. B 私下冻结与评分

依赖 [PR #22](https://github.com/oKamyi/admission-prediction/pull/22) 的 `src/modeling/split_data.py`。在同时包含两个模块的工作目录运行。主分支已合入四档修正。B 的入口直接调用同一模块的 `_assign_val` 和 `_cv_folds`，复用分层等距抽样和按校五折，沿用种子 20261210。种子只影响折号，不改变等距抽取的 val 名单。

```powershell
python -m src.analysis.panel_analysis --input data/processed/panel_clean.csv --output ../B-private/features-four
python -m src.analysis.freeze_holdout --panel data/processed/panel_clean.csv --features ../B-private/features-four --output ../B-private/round-four
python -m src.analysis.validate_predictions --frozen ../B-private/round-four --baseline ../B-private/baseline.csv --predictions ../B-private/main.csv
```

- 正式运行前按 Git blob 的原始字节核对 A 公布的 MD5，用同一份四档 CSV 重导特征和冻结划分。演练须指定仓库外尚不存在的目录并加 `--rehearsal`。正式冻结的 `rehearsal` 为 `false`。B 本地保留完整三表和 `split_manifest.json`。对外只公布三个十二位指纹、`fold_version` 和分折参数 `seed`、`n_folds`、`val_schools`。私下仅交给 C `for_c` 中的 `train.csv`、`panel_clean_blind.csv`。训练表每行都带按校分配的 `cv_fold`，训练指纹覆盖这一列。
- 遮盖面板的 val 和 test 行会清空 `min_rank`、`min_score`、`avg_rank`、`avg_score`，训练校保留原值。训练时禁用最低分、平均位次和平均分作为预测输入。训练表中预计算的 PCA 和编码来自全池，新模型应从原始输入在每折内重做转换。
- C 先前报告的 CV MAE（`M2_hgb·size` 15897、`M2_hgb·full` 15939、`M1_ols·base` 16549、`M1_ols·budg` 16416）均属于预冻阶段，折号版本不同，与正式结果不可比。正式冻结后用新折号重新计算。
- B 在本地对冻结 val 运行两个已定模型，生成列顺序为 `school_id,province,year,prediction` 的两张表。评分器校验 SHA-256、主键与列名，拒绝重复写入。只回传总体、按层次及分校汇总，分校可用匿名编号。不要发送逐行答案或残差。
- 这是约定下的标签隔离。历史底表已公开，训练校名单也可推断其余学校，无法保证严格双盲。应记录可见数据与事前规则。

## 6. #13 复核结论

B1 字段和 B2 重导已由 C 独立复跑通过。B3 维持三校，不另留 211。B4 分差覆盖为 1,394/1,490 和 104/114。C 已撤回旧跨省数字，以 [dispersion.csv](../src/analysis/results/diagnostics/dispersion.csv) 为准。44 校同校同年至少两省，583 行、176 组，样本对数标准差中位数 0.352 → 0.258。至少三省时为 0.355 → 0.254。五折标签对照也已复现。正式新 val 评分待四档数据和模型。

## 7. 缺失处理对照

评审标题提预算，正文指定招生计划。已将两项分开实跑，正文要求的计划数为主，预算作为补充。详见[报告](report/b-analysis.md#缺失处理对照)与[六组结果](../src/analysis/results/diagnostics/missing_cv.csv)。均沿用三档版 379 行，不能作为四档版最终指标。

## 8. 2026-12-15 合并后演练记录

基于 main 7e74e7c，在 Windows 上从 MongoDB Parquet 重跑 Spark，训练侧与外部特征表均与已交付版本逐字节一致。运行第 5 节冻结命令时使用仓库外独立目录并加 `--rehearsal`。三档训练、验证、测试分别为 1,133 / 357 / 114 行，指纹均复现。34 所训练校按 7/7/7/7/6 分折。验证和测试共 471 行的最低位次和最低分均已遮盖，训练校原值保持不变。

两份模拟预测各 357 行，已通过评分入口，未产生正式模型指标。用 `python -m unittest src.analysis.test_holdout` 可复跑四档合成数据测试，覆盖遮盖、学校隔离、预测缺行和重复评分。演练目录不交给 C。正式版等待 #20。

