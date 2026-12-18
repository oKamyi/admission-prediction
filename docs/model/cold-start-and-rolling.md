# 冷启动与滚动预测模型

对应代码：

| 模块 | 阶段 | 说明 |
|---|---|---|
| `src/modeling/cold_start.py` | 首年冷启动（2022） | 类别 × 省份分级收缩 k=3、中位数基线、留一校门槛 |
| `src/modeling/rolling.py` | 第 2 年起（2023–2026） | 锚点持久化 + 对数漂移模型 + 加权集成 |

## 运行

```bash
# 冷启动：留一校评测
python src/modeling/cold_start.py --train data/real/train.csv --k 3

# 滚动：2023–2026 扩张窗口回测
python src/modeling/rolling.py --train data/real/train.csv --panel data/real/panel_clean_blind.csv
```

两个脚本都只依赖训练集与面板，默认相对路径为 `data/real/`；不读取任何测试标签。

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

- 锚点三级回退：上年同校同省真实位次 → 同校最近值 → 同类别同省份中位数。
- 漂移模型：目标为相邻年份的对数漂移，特征为 log 预算 / 教师 / 学生 / 生师比 / 生均预算 / 锚点（log1p）+ 类别与省份哑变量；预测 `pred = 锚点 · exp(0.5·Δ)`，0.5 为阻尼系数。
- 集成：`0.35 × 持久化 + 0.40 × ΔRidge + 0.25 × ΔHGB`。

实测（热启动 838 行，扩张窗口）：

| 方案 | 合并 MAE |
|---|---|
| 持久化 | 8,914 |
| ΔRidge(α=10) | 8,853 |
| ΔHGB | 8,912 |
| 集成（固定权重 0.35/0.40/0.25） | 8,810 |
| 集成（留一年嵌套权重，不带样本内信息） | 8,627 |

两个口径的差别需要说明：8,810 是固定权重在全样本上的样本内结果，8,627 是「每年只用该年之前的年份选权重」的嵌套结果，后者才是可用于对外比较的数字（报告中记为 8,621，差异来自候选模型个数不同）。

分年看，2026 年集成（7,227）差于纯锚点（6,648），但 2026 仅 91 行、为部分年份，已记入 `docs/future-work.md` 待复核。

## 已知限制

- 冷启动预测是 `(类别, 省份)` 的函数，同格内的不同学校得到同一预测值；这是 2022 提交「无法区分同层次院校」的直接原因。
- 滚动模型继承锚点误差；锚点缺失或错误时回退到类别统计量，误差会放大。
- 本地无留出集标签，任何测试集分数都无法复算。

## 相关脚本与结果

| 路径 | 作用 |
|---|---|
| `src/modeling/cold_start.py` | 冷启动模型与留一校评测（单模型） |
| `src/modeling/rolling.py` | 滚动阶段锚点 + 漂移集成 |
| `src/analysis/school_level_gate.py` | 校级门槛：多候选对比、四道门槛、bootstrap 区间、复制增强恒等式检验 |
| `docs/report/sdm371-model-report/results/school_gate/` | 门槛检验输出（`summary_all.json`、逐校 `school_table_*.csv`、`folds.json`） |
| `docs/report/sdm371-model-report/results/leak_safe/` | 特征/模型族消融与 warm 回测输出 |

```bash
python src/analysis/school_level_gate.py --train data/real/train.csv --out outputs/school_gate
```

该校验脚本默认路径与 `cold_start.py` 一致，均指向 `data/real/train.csv`，需先从训练包放入该文件；**不要**指向 `data/processed/panel_clean.csv`，该文件含留出年份标签。
