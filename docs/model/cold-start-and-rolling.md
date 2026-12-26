# 冷启动与滚动预测模型

对应代码：

| 模块 | 阶段 | 说明 |
|---|---|---|
| `src/modeling/cold_start.py` | 首年冷启动（2022） | 类别 × 省份分级收缩 k=3、中位数基线、留一校门槛 |
| `src/modeling/rolling.py` | 第 2 年起（2023–2026） | 锚点持久化 + 对数漂移模型 + 加权集成 |

## 运行

```bash
# 冷启动：留一校评测（缺省读 #33 归档 data/evaluation/final/train.csv）
python src/modeling/cold_start.py --k 3

# 滚动：2023–2026 扩张窗口回测（缺省读归档 train.csv + PR26 候选面板）
python src/modeling/rolling.py

# 正式预测入口：只读 year < --year 的历史标签，输出 school_id/province/year/prediction
python src/modeling/predict_year.py --year 2026 --out submissions/predictions_2026.csv

# 回归测试
python -m unittest src.modeling.test_rolling
```

三个入口默认读 `data/evaluation/final/` 的 #33 结案归档，按仓库可直接运行；评测期私有训练包可用 `--train` / `--panel` 覆盖。`rolling.py` 只从面板取 `school_budget`，不把留出行的标签并入训练；归档含完整留出标签，仅作结案后复现与结果分析，不得据此重新选型。

## 冷启动：分级收缩

先算 `(category, province)` 单元格的 log 位次均值 `mu` 与样本数 `n`，再向类别均值 `cm` 收缩：

```
pred = exp( (n·mu + k·cm) / (n + k) )     # k = 3
```

实测（34 校 / 1153 行，留一校 34 折）：

| 模型 | 合并 MAE | 中位相对误差 |
|---|---|---|
| 分级收缩 k=3 | **15,079** | 33.60% |
| 中位数基线（同类别 × 省份） | 15,831 | 35.05% |

增益 +4.75%；逐校 **24 胜 / 10 负**（胜率 70.6%，二项检验 p = 0.0122）；分档胜负：985 4-3、211 8-6、双一流 2-0、本科 10-1。

不使用预算与规模的原因：位次方差 84.2% 落在学校之间（ICC 0.842），而冷启动时学校身份不可见；加入 log 预算使五折 MAE 从 14,590 恶化到 15,194。详见报告第 2 节。

## 滚动：锚点 + 漂移集成

- 锚点三级回退：上年同校同省真实位次 → 同校最近年份中位数（该校最近可得年份内全部省份位次的中位数，与输入行序无关）→ 同类别同省份中位数。
- 漂移模型：目标为相邻年份的对数漂移，特征为 log 预算 / 教师 / 学生 / 生师比 / 生均预算 / 锚点（log1p）+ 类别与省份哑变量；预测 `pred = 锚点 · exp(0.5·Δ)`，0.5 为阻尼系数。
- 类别编码：由训练侧拟合固定的 `OneHotEncoder(handle_unknown="ignore", drop="first")`，验证侧只做 transform。旧实现在训练与验证两侧各自 `get_dummies(drop_first=True)`，验证子集缺少参考类别时会把另一类别误编码成基线；2026 年验证行只含安徽 / 山东 / 广东 / 浙江四省，正好触发该问题。训练集未出现的类别行在回测/预测摘要中以 `unseen_rows` 报数（附样例键），不会被静默当成基线类别。
- 冷启动锚点行（`anchor_level` 为 `cat_prov` / `cat` / `global`，即无本校历史）只保留锚点值，**不进漂移模型**：滚动回测只覆盖热启动行，这部分外推没有经过评估。`predict_year` 的摘要里用 `warm_rows` / `cold_rows` 分开报数。
- 集成：`0.35 × 持久化 + 0.40 × ΔRidge + 0.25 × ΔHGB`（固定权重，交付口径）。

实测（热启动 838 行 = 823 行上年同校同省 + 15 行同校跨省回退，扩张窗口；2026-12-26 锚点取值确定化后重跑，下表为当前口径）：

| 方案 | 按行合并 MAE | 年度宏平均 MAE |
|---|---|---|
| 持久化 | 8,837 | 8,490 |
| ΔRidge(α=10) | 8,786 | 8,571 |
| ΔHGB | 8,844 | 8,499 |
| 集成（固定权重 0.35/0.40/0.25） | 8,739 | 8,435 |
| 集成（扩张窗口选权重，只用当年之前年份） | 8,803 | 8,569 |

两种指标口径不可互比：按行合并 MAE 是全部行一起算，行多的年份权重大；年度宏平均是先算每年 MAE 再对年份取平均。分年（固定权重集成 / 持久化）：2023 8,244 / 8,244（打平）、2024 9,812 / 10,047（+2.3%）、2025 8,867 / 9,021（+1.7%）、2026 6,818 / 6,648（−2.6%）。

**权重口径修正（本次修复）**：旧文档记的 8,810 是固定权重在全样本上的结果，8,627 是「留一年嵌套」结果——后者在预测某一年时用到了该年之后的年份来选权重，属于未来信息，已作废。修复后按严格扩张窗口选权重得到 8,803，**反而不如固定权重 8,739**（2024 年起选出的权重几乎全是 ΔRidge），因此交付继续锁定固定权重，把「用历史回测结果选权重」记为不采用。

分年看，2026 年集成（6,818）差于纯锚点（6,648），但 2026 仅 91 行、为部分年份，已记入 `docs/future-work.md` 待复核。


## 已知限制

- 冷启动预测是 `(类别, 省份)` 的函数，同格内的不同学校得到同一预测值；这是 2022 提交「无法区分同层次院校」的直接原因。
- 滚动模型继承锚点误差；锚点缺失或错误时回退到类别统计量，误差会放大。
- 评测期本地无留出集标签；2026-12-19 结案后 #33 已归档完整冻结标签（`data/evaluation/final/val.csv`，337 行 / 10 校）与 2022 评分（`score_2022.json`、`submission_2022.csv`）。用归档文件可复算 2022 年 8 校 71 行 MAE = 13,943.45。归档只用于结案后的结果分析，不用于重新选型。

## 相关脚本与结果

| 路径 | 作用 |
|---|---|
| `src/modeling/cold_start.py` | 冷启动模型与留一校评测（单模型） |
| `src/modeling/rolling.py` | 滚动阶段锚点 + 漂移集成（含扩张窗口权重对照与输入/输出校验） |
| `src/modeling/predict_year.py` | 正式预测入口：历史标签 + 当年特征 → 提交用四列 CSV |
| `src/modeling/test_rolling.py` | 编码映射、空年份、非正位次、权重时间顺序、预测边界的最小回归测试 |
| `src/analysis/school_level_gate.py` | 校级门槛：多候选对比、四道门槛、bootstrap 区间、复制增强恒等式检验 |
| `docs/report/sdm371-model-report/results/school_gate/` | 门槛检验输出（`summary_all.json`、逐校 `school_table_*.csv`、`folds.json`） |
| `docs/report/sdm371-model-report/results/leak_safe/` | 特征/模型族消融与 warm 回测输出（warm 三个文件为旧四模型快照，已作废，见目录 README） |
| `data/evaluation/final/` | 结案归档（#33）：完整冻结划分、标签与 2022 评分 |

```bash
python src/analysis/school_level_gate.py --out outputs/school_gate
```

该校验脚本默认路径与 `cold_start.py` 一致，均指向 #33 归档 `data/evaluation/final/train.csv`；**不要**指向 `data/processed/panel_clean.csv`（旧口径、含留出年份标签）或归档面板的留出行。
