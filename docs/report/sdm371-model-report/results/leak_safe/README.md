# leak_safe 结果快照口径说明

## 本目录的 warm 快照为旧口径，待重算

`ensemble_weights.json`、`warm_pooled.csv`、`warm_by_year.csv` 由 `analysis/experiments/05b_warm_only.py`
（四模型变体）生成，**不是** `src/modeling/rolling.py` 的当前配置：

| 项目 | 本目录快照（旧） | `src/modeling/rolling.py`（当前） |
|---|---|---|
| 模型 | 持久化 + ΔRidge λ=0.25 + ΔRidge λ=0.5 + ΔHGB λ=0.5 | 持久化 + ΔRidge(α=10) + ΔHGB |
| 权重 | 0 / 0.40 / 0.25 / 0.35 | 0.35 / 0.40 / 0.25 |
| 类别编码 | 训练/验证两侧各自 `get_dummies(drop_first=True)` | 训练侧固定 `OneHotEncoder(handle_unknown="ignore", drop="first")` |
| 权重选择 | 留一年嵌套（用到 t 年之后的年份） | 严格扩张窗口（只用 `year < t`） |

生成脚本仍带「编码错位」与「权重吃到未来信息」两处缺陷，因此本目录里的 warm 数字
（`loyo_mae` 8,620.6、`loyo_folds`、`mae_in_sample` 8,810、以及 `warm_by_year.csv`
的逐年 MAE）**属于旧口径、待重算**：

- 不得与 `src/modeling/rolling.py` 的三模型数字（见 `docs/model/cold-start-and-rolling.md`）互比；
- 不得作为对外结论引用；报告正文需要这些数字时，先按修复后的四模型重算再落库。

`cold_results.csv` 不在此列（冷启动侧未改动）。

重算方式：修正 `05b_warm_only.py` 的编码与权重逻辑后重跑，覆盖本目录三个 warm 文件，
并同步更新报告表格。
