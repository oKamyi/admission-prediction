# -*- coding: utf-8 -*-
"""校级胜率门槛评测（预注册口径）

评价单位从「行」改为「学校」：LOYO 每折留出一所学校，用其余学校拟合，
分别算候选模型与「类别×省份中位数」基线的 MAE，比较该校是否变好。

门槛（候选必须同时满足）：
  1. 胜率 >= 70%
  2. 胜率 bootstrap 90% 下界 > 0.55
  3. 合并（按行加权）MAE 增益 > 0
  4. 每一档至少 1 所学校胜出

候选（同一批冻结折）：
  shrink_k3    现行提交口径，k=3
  pertier_k1   小样本档（985/211/双一流）k=1，其余 k=3
  size_prior   k=3 再乘校级规模先验：exp(beta_cat * (log规模 - 格内均值))，beta 按档估计并向 0 收缩

注意：这一轮共比较 2 个新候选，未做多重比较校正，结论只作方向筛选。
"""
import argparse
import hashlib
import json
import os
from functools import partial
from math import comb

import numpy as np
import pandas as pd

# 结案归档（#33）；归档含完整留出标签，仅作复现与结果分析，不得据此重新选型。
_DEFAULT_TRAIN = os.path.join("data", "evaluation", "final", "train.csv")
_DEFAULT_OUT = os.path.join("outputs", "school_gate")


def _parse_args(argv=None):
    ap = argparse.ArgumentParser(description="校级门槛：冷启动候选 vs 中位数基线（留一校折）")
    ap.add_argument("--train", default=_DEFAULT_TRAIN,
                    help="训练集 csv，需含 school_id/province/year/category/min_rank；缺省 #33 归档 data/evaluation/final/train.csv")
    ap.add_argument("--out", default=_DEFAULT_OUT, help="结果输出目录，缺省 outputs/school_gate")
    return ap.parse_args(argv)
SEED = 20221217
N_BOOT = 4000
K_SHRINK = 3.0
KAPPA_SIZE = 3.0

WIN_RATE_MIN = 0.70
CI_LOW_MIN = 0.55
BASELINE = "median_baseline"
REFERENCE = "shrink_k3"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fit_predict_shrink(fit, hold, k_map=None):
    """对数空间分级收缩：格子均值向类别均值收缩，k 为伪样本数。"""
    lf = np.log(fit["min_rank"].to_numpy())
    tmp = pd.DataFrame({"cat": fit["category"].to_numpy(), "prov": fit["province"].to_numpy(), "lr": lf})
    cat_mean = tmp.groupby("cat")["lr"].mean()
    cell = tmp.groupby(["cat", "prov"])["lr"].agg(["mean", "size"])
    pred = []
    for _, r in hold.iterrows():
        cm = cat_mean.get(r["category"], lf.mean())
        k = k_map.get(r["category"], K_SHRINK) if k_map else K_SHRINK
        if (r["category"], r["province"]) in cell.index:
            mu, n = cell.loc[(r["category"], r["province"])]
            pred.append(np.exp((n * mu + k * cm) / (n + k)))
        else:
            pred.append(np.exp(cm))
    return np.asarray(pred, dtype=float)


def fit_predict_size_prior(fit, hold):
    """收缩预测再叠加档内规模先验；beta 由校级残差~log规模估计并向 0 收缩。"""
    base = fit_predict_shrink(fit, hold)
    ls_fit = np.log(fit["student_count"].to_numpy())
    lr_fit = np.log(fit["min_rank"].to_numpy())
    tmp = pd.DataFrame({"cat": fit["category"].to_numpy(), "prov": fit["province"].to_numpy(),
                        "sid": fit["school_id"].to_numpy(), "ls": ls_fit, "lr": lr_fit})
    tmp["cell_ls"] = tmp.groupby(["cat", "prov"])["ls"].transform("mean")
    tmp["cell_lr"] = tmp.groupby(["cat", "prov"])["lr"].transform("mean")
    tmp["d_ls"] = tmp["ls"] - tmp["cell_ls"]
    tmp["d_lr"] = tmp["lr"] - tmp["cell_lr"]
    sch = tmp.groupby(["cat", "sid"]).agg(d_ls=("d_ls", "mean"), d_lr=("d_lr", "mean")).reset_index()
    beta, cell_ls_mean, cat_ls_mean = {}, {}, {}
    for c, g in sch.groupby("cat"):
        if len(g) >= 3 and g["d_ls"].std() > 1e-9:
            b = float(np.polyfit(g["d_ls"], g["d_lr"], 1)[0])
        else:
            b = 0.0
        beta[c] = b * len(g) / (len(g) + KAPPA_SIZE)
    for c, g in tmp.groupby("cat"):
        cat_ls_mean[c] = float(g["ls"].mean())
        for p, gg in g.groupby("prov"):
            cell_ls_mean[(c, p)] = float(gg["ls"].mean())
    adj = []
    for _, r in hold.iterrows():
        c = r["category"]
        ref = cell_ls_mean.get((c, r["province"]), cat_ls_mean.get(c))
        adj.append(np.log(r["student_count"]) - ref if ref is not None else 0.0)
    return base * np.exp(np.asarray([beta.get(r["category"], 0.0) for _, r in hold.iterrows()]) * np.asarray(adj))


def _cell_index(cat, prov):
    idx = {}
    for i, (c, p) in enumerate(zip(cat, prov)):
        idx.setdefault((c, p), []).append(i)
    return idx


def fit_predict_kernel_size(fit, hold, h=0.20):
    """加权增强（规模核）：格内按 |log规模差| 高斯核加权求均值，n 不变。

    h 越大越接近现行模型；h 越小越只信规模相近的学校。
    """
    lr = np.log(fit["min_rank"].to_numpy())
    ls = np.log(fit["student_count"].to_numpy())
    cat = fit["category"].to_numpy()
    cell = _cell_index(cat, fit["province"].to_numpy())
    cat_mean = pd.DataFrame({"c": cat, "lr": lr}).groupby("c")["lr"].mean()
    pred = []
    for _, r in hold.iterrows():
        ii = np.asarray(cell.get((r["category"], r["province"]), []), dtype=int)
        if ii.size == 0:
            pred.append(np.exp(cat_mean.get(r["category"], lr.mean())))
            continue
        w = np.exp(-0.5 * ((ls[ii] - np.log(r["student_count"])) / h) ** 2)
        mu = float((w * lr[ii]).sum() / w.sum())
        n = float(ii.size)
        c = cat_mean.get(r["category"], lr.mean())
        pred.append(np.exp((n * mu + K_SHRINK * c) / (n + K_SHRINK)))
    return np.asarray(pred, dtype=float)


def fit_predict_year_decay(fit, hold, lam=0.8):
    """加权增强（年份近权）：格内按 lam^(近年数) 加权求均值，n 不变。"""
    lr = np.log(fit["min_rank"].to_numpy())
    yr = fit["year"].to_numpy()
    cat = fit["category"].to_numpy()
    cell = _cell_index(cat, fit["province"].to_numpy())
    cat_mean = pd.DataFrame({"c": cat, "lr": lr, "y": yr}).groupby("c").apply(
        lambda g: np.average(g["lr"], weights=lam ** (g["y"].max() - g["y"])), include_groups=False)
    tmax = {c: yr[cat == c].max() for c in np.unique(cat)}
    pred = []
    for _, r in hold.iterrows():
        ii = np.asarray(cell.get((r["category"], r["province"]), []), dtype=int)
        if ii.size == 0:
            pred.append(np.exp(cat_mean.get(r["category"], lr.mean())))
            continue
        w = lam ** (yr[ii].max() - yr[ii])
        mu = float((w * lr[ii]).sum() / w.sum())
        n = float(ii.size)
        c = cat_mean.get(r["category"], lr.mean())
        pred.append(np.exp((n * mu + K_SHRINK * c) / (n + K_SHRINK)))
    return np.asarray(pred, dtype=float)


def fit_predict_median(fit, hold):
    """评估器用的基线：训练集「类别×省份」原始位次中位数。"""
    med = fit.groupby(["category", "province"])["min_rank"].median()
    glob = fit["min_rank"].median()
    return np.asarray([med.get((r["category"], r["province"]), glob) for _, r in hold.iterrows()], dtype=float)


MODELS = {
    REFERENCE: fit_predict_shrink,
    "pertier_k1": partial(fit_predict_shrink, k_map={"985": 1.0, "211": 1.0, "双一流": 1.0}),
    "size_prior": fit_predict_size_prior,
    "kernel_size_h020": fit_predict_kernel_size,
    "year_decay08": fit_predict_year_decay,
    BASELINE: fit_predict_median,
}
CANDIDATES = [REFERENCE, "pertier_k1", "size_prior", "kernel_size_h020", "year_decay08"]


def build_folds(df):
    schools = sorted(df["school_id"].unique())
    folds = []
    for i, s in enumerate(schools):
        hold_idx = df.index[df["school_id"] == s].tolist()
        fit_idx = df.index[df["school_id"] != s].tolist()
        folds.append({"fold": i, "hold_school": s, "fit_schools": sorted(set(df.loc[fit_idx, "school_id"])),
                      "hold_rows": len(hold_idx)})
    folds_sha = hashlib.sha256(json.dumps(folds, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return folds, folds_sha


def run_loyo(df):
    rows = []
    for s in sorted(df["school_id"].unique()):
        fit = df[df["school_id"] != s]
        hold = df[df["school_id"] == s]
        block = hold[["school_id", "category", "province", "year", "min_rank"]].copy()
        for name, fn in MODELS.items():
            block[f"pred_{name}"] = fn(fit, hold)
        rows.append(block)
    return pd.concat(rows).sort_index()


def binom_p(k, n):
    return float(sum(comb(n, i) * 0.5 ** n for i in range(k, n + 1)))


def evaluate(pred, cand, n_school, folds_sha):
    pred = pred.copy()
    pred["err_c"] = (pred["min_rank"] - pred[f"pred_{cand}"]).abs()
    pred["err_b"] = (pred["min_rank"] - pred[f"pred_{BASELINE}"]).abs()
    pred["rel_c"] = pred["err_c"] / pred["min_rank"]
    pred["rel_b"] = pred["err_b"] / pred["min_rank"]

    sch = pred.groupby(["school_id", "category"]).agg(
        n=("min_rank", "size"), mae_c=("err_c", "mean"), mae_b=("err_b", "mean")).reset_index()
    sch["improve"] = 1.0 - sch["mae_c"] / sch["mae_b"]
    win = int((sch["improve"] > 0).sum())
    win_rate = win / n_school

    mae_c, mae_b = float(pred["err_c"].mean()), float(pred["err_b"].mean())
    gain = 1.0 - mae_c / mae_b
    rel_c_med, rel_b_med = float(pred["rel_c"].median()), float(pred["rel_b"].median())

    rng = np.random.default_rng(SEED)
    per_school_idx = {s: g.index.to_numpy() for s, g in pred.groupby("school_id")}
    schools = sch["school_id"].to_numpy()
    boots = {"win_rate": [], "gain": [], "rel_diff_pp": []}
    for _ in range(N_BOOT):
        take = rng.choice(schools, size=n_school, replace=True)
        sub = sch.set_index("school_id").loc[take]
        boots["win_rate"].append(float((sub["improve"] > 0).mean()))
        boots["gain"].append(float(1.0 - (sub["mae_c"] * sub["n"]).sum() / (sub["mae_b"] * sub["n"]).sum()))
        idx = np.concatenate([per_school_idx[s] for s in take])
        boots["rel_diff_pp"].append(float(100 * (pred.loc[idx, "rel_c"].median() - pred.loc[idx, "rel_b"].median())))
    ci = {k: [float(np.percentile(v, 5)), float(np.percentile(v, 95))] for k, v in boots.items()}

    by_cat = sch.groupby("category").apply(
        lambda x: pd.Series({"schools": len(x), "win": int((x["improve"] > 0).sum()),
                             "median_improve": float(x["improve"].median())}), include_groups=False)
    checks = [
        ("胜率 >= 70%", win_rate >= WIN_RATE_MIN, f"{win}/{n_school} = {win_rate:.1%}"),
        ("胜率 90% 下界 > 0.55", ci["win_rate"][0] > CI_LOW_MIN, f"下界 {ci['win_rate'][0]:.3f}"),
        ("合并 MAE 增益 > 0", gain > 0, f"{gain:+.2%}（{mae_c:.0f} vs {mae_b:.0f}）"),
        ("每档至少 1 所胜出", bool((by_cat["win"] >= 1).all()),
         " / ".join(f"{c} {int(r.win)}-{int(r.schools - r.win)}" for c, r in by_cat.iterrows())),
    ]
    summary = {
        "candidate": cand, "baseline": BASELINE, "folds_sha256": folds_sha, "k_shrink": K_SHRINK,
        "kappa_size": KAPPA_SIZE, "seed": SEED, "n_boot": N_BOOT,
        "thresholds": {"win_rate_min": WIN_RATE_MIN, "ci_low_min": CI_LOW_MIN},
        "pooled_mae": {"candidate": mae_c, "baseline": mae_b, "gain": gain},
        "pooled_median_rel_error": {"candidate": rel_c_med, "baseline": rel_b_med,
                                    "diff_pp": 100 * (rel_c_med - rel_b_med)},
        "win": {"any": win, "ge5pct": int((sch["improve"] >= 0.05).sum()),
                "ge10pct": int((sch["improve"] >= 0.10).sum()),
                "lose": int((sch["improve"] <= 0).sum()), "n": n_school},
        "win_rate": win_rate, "win_rate_binom_p": binom_p(win, n_school), "bootstrap_ci90": ci,
        "by_category": by_cat.round(4).to_dict(orient="index"),
        "gate": {c[0]: bool(c[1]) for c in checks}, "gate_passed": all(c[1] for c in checks),
    }
    return sch, summary, checks


def check_replication_noop(df):
    """验证「复制小样本档数据」在本模型里等价于只改 k，不增加任何信息。"""
    hold = df[df["category"].isin(["985", "211"])]
    aug = pd.concat([df, hold, hold])  # 小样本档 3 倍复制，其余不动
    p_aug = fit_predict_shrink(aug, hold)
    p_k = fit_predict_shrink(df, hold, k_map={"985": K_SHRINK / 3, "211": K_SHRINK / 3})
    return float(np.max(np.abs(p_aug / p_k - 1.0)))


def main(argv=None):
    args = _parse_args(argv)
    OUT = args.out
    os.makedirs(OUT, exist_ok=True)
    train_path = args.train
    df = pd.read_csv(train_path).dropna(subset=["min_rank"]).copy()

    folds, folds_sha = build_folds(df)
    pred = run_loyo(df)
    n_school = pred["school_id"].nunique()

    results = {}
    print("=" * 92)
    print("校级胜率门槛评测 | 训练集 %d 行 / %d 校 | train.csv sha256 %s"
          % (len(df), n_school, sha256_file(train_path)[:12]))
    print("=" * 92)
    for cand in CANDIDATES:
        sch, summary, checks = evaluate(pred, cand, n_school, folds_sha)
        results[cand] = summary
        tag = "summary.json" if cand == REFERENCE else "summary_%s.json" % cand
        with open(os.path.join(OUT, tag), "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        sch.round(4).to_csv(os.path.join(OUT, "school_table_%s.csv" % cand), index=False, encoding="utf-8-sig")
        print("\n---- %s ----" % cand)
        print("  合并 MAE %.0f vs %.0f  增益 %+.2f%% | 中位相对误差 %.2f%% vs %.2f%% (%+.2f pp)"
              % (summary["pooled_mae"]["candidate"], summary["pooled_mae"]["baseline"],
                 100 * summary["pooled_mae"]["gain"], 100 * summary["pooled_median_rel_error"]["candidate"],
                 100 * summary["pooled_median_rel_error"]["baseline"], summary["pooled_median_rel_error"]["diff_pp"]))
        print("  胜率 %d/%d = %.1f%%（>=5%% %d, >=10%% %d, 变差 %d）90%% 区间 %.3f~%.3f"
              % (summary["win"]["any"], n_school, 100 * summary["win_rate"], summary["win"]["ge5pct"],
                 summary["win"]["ge10pct"], summary["win"]["lose"],
                 summary["bootstrap_ci90"]["win_rate"][0], summary["bootstrap_ci90"]["win_rate"][1]))
        for name, ok, detail in checks:
            print("    [%s] %-16s %s" % ("PASS" if ok else "FAIL", name, detail))
        print("  门槛结论：%s" % ("通过" if summary["gate_passed"] else "未通过"))

    print("\n" + "=" * 92)
    print("%-12s %9s %8s %10s %8s %8s %8s %8s %6s" % ("候选", "MAE", "增益", "胜率", "985", "211", "双一流", "本科", "门槛"))
    for cand in CANDIDATES:
        s = results[cand]
        bc = s["by_category"]
        fmt = lambda c: "%d-%d" % (bc[c]["win"], bc[c]["schools"] - bc[c]["win"]) if c in bc else "-"
        print("%-12s %9.0f %+7.2f%% %5d/%-4d %8s %8s %8s %8s %6s"
              % (cand, s["pooled_mae"]["candidate"], 100 * s["pooled_mae"]["gain"], s["win"]["any"], s["win"]["n"],
                 fmt("985"), fmt("211"), fmt("双一流"), fmt("本科"), "通过" if s["gate_passed"] else "未通过"))

    noop = check_replication_noop(df)
    print("\n复制增强检验：小样本档行 3 倍复制 vs 仅把 k 改成 k/3，预测最大相对差 %.2e" % noop)

    with open(os.path.join(OUT, "summary_all.json"), "w", encoding="utf-8") as f:
        json.dump({"results": results, "replication_noop_max_rel_diff": noop,
                   "n_candidates_compared": len(CANDIDATES), "multiple_comparison_note":
                   "本轮比较了 %d 个候选，未做校正，只用于方向筛选" % len(CANDIDATES)},
                  f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT, "folds.json"), "w", encoding="utf-8") as f:
        json.dump({"sha256": folds_sha, "folds": folds}, f, ensure_ascii=False, indent=2)
    pred.to_csv(os.path.join(OUT, "loyo_rows.csv"), index=False, encoding="utf-8-sig")
    print("输出目录：%s" % OUT)


if __name__ == "__main__":
    main()
