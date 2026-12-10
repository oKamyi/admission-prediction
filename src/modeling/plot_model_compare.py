"""把 train.py 产出的 train_cv_metrics.csv 画成"交叉验证 vs 训练集内"对比图。

用途：直观展示树模型在训练集内的分数有多虚高，说明报告里为什么只能引用 CV 数字。

    python -m src.modeling.plot_model_compare
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULT_DIR = REPO_ROOT / "src" / "modeling" / "results" / "modeling"
FIG_DIR = RESULT_DIR / "figures"

MODEL_STYLE = {
    "M0_lookup": ("查表基线", "#9e9e9e"),
    "M1_ols": ("线性回归", "#4c72b0"),
    "M1_ridge": ("岭回归", "#55a868"),
    "M2_rf": ("随机森林", "#c44e52"),
    "M2_hgb": ("梯度提升", "#8172b2"),
}
LABEL = {"base": "省+层次+年份", "size": "+在校生数", "budg": "+预算", "full": "+规模+预算", "-": "—"}


def main() -> int:
    df = pd.read_csv(RESULT_DIR / "train_cv_metrics.csv")
    cv = df[df["kind"] == "cv"].copy()
    ins = df[df["kind"] == "insample"].copy()
    merged = cv.merge(
        ins, on=["model", "feature_set"], suffixes=("_cv", "_insample")
    )
    merged["gap"] = merged["mae_cv"] - merged["mae_insample"]
    merged = merged.sort_values("mae_cv")

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(13, 6.4))

    labels = [
        f"{MODEL_STYLE[m][0]}\n{LABEL[f]}" for m, f in zip(merged["model"], merged["feature_set"])
    ]
    y = range(len(merged))

    ax = axes[0]
    ax.barh([i + 0.2 for i in y], merged["mae_cv"], height=0.4, label="按校分组交叉验证", color="#c44e52")
    ax.barh([i - 0.2 for i in y], merged["mae_insample"], height=0.4, label="训练集内（同一批数据）", color="#ddb3b4")
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("MAE（位次）")
    ax.set_title("训练集内分数 vs 交叉验证分数", fontsize=12)
    ax.legend(fontsize=9)
    ax.grid(axis="x", alpha=0.3)
    for i, (c, s) in enumerate(zip(merged["mae_cv"], merged["mae_insample"])):
        ax.text(c + 300, i + 0.2, f"{c:,.0f}", va="center", fontsize=7)
        ax.text(s + 300, i - 0.2, f"{s:,.0f}", va="center", fontsize=7, color="#777")

    ax = axes[1]
    colors = [MODEL_STYLE[m][1] for m in merged["model"]]
    ax.barh(list(y), merged["gap"], color=colors, height=0.6)
    ax.set_yticks(list(y))
    ax.set_yticklabels([MODEL_STYLE[m][0] for m in merged["model"]], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("CV MAE − 训练集内 MAE（越大越过拟合）")
    ax.set_title("过拟合间隙", fontsize=12)
    ax.grid(axis="x", alpha=0.3)
    for i, g in enumerate(merged["gap"]):
        ax.text(g + 200, i, f"{g:,.0f}", va="center", fontsize=7)

    fig.suptitle("训练集 1133 行 / 34 校　目标 log(min_rank)　验证集与测试集已冻结", fontsize=11)
    fig.tight_layout()
    out = FIG_DIR / "cv_vs_insample.png"
    fig.savefig(out, dpi=160, bbox_inches="tight")
    print("已写出", out.relative_to(REPO_ROOT))
    print()
    print(merged[["model", "feature_set", "mae_cv", "mae_insample", "gap"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
