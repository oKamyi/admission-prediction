"""Plot PCA and the training correlation matrix from Spark outputs."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def plot(directory):
    variance = read_rows(directory / "pca_variance.csv")
    figures = directory / "figures"
    figures.mkdir(exist_ok=True)

    fig, ax = plt.subplots(figsize=(6, 4), layout="constrained")
    names = [row["component"].upper() for row in variance]
    ax.bar(names, [100 * float(row["explained"]) for row in variance], label="Individual")
    ax.plot(names, [100 * float(row["cumulative"]) for row in variance], "o-", label="Cumulative")
    ax.axhline(90, color="0.4", linestyle="--", label="Retention threshold")
    ax.set(ylabel="Explained variance (%)", ylim=(0, 106), title="PCA variance on training records")
    ax.legend(loc="lower right")
    fig.savefig(figures / "pca_variance.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4), layout="constrained")
    for filename, name, alpha in (
        ("features_train.csv", "Training schools", 0.35),
        ("features_external.csv", "External schools", 0.85),
    ):
        # These school-level inputs repeat across provinces and years.
        points = sorted({(float(r["pc1"]), float(r["pc2"])) for r in read_rows(directory / filename)})
        x, y = zip(*points)
        ax.scatter(x, y, label=name, alpha=alpha)
    ax.set(xlabel="PC1 score", ylabel="PC2 score", title="School features projected onto two PCs")
    ax.axhline(0, color="0.75", linewidth=0.8)
    ax.axvline(0, color="0.75", linewidth=0.8)
    ax.legend()
    fig.savefig(figures / "pca_projection.png", dpi=180)
    plt.close(fig)


    correlations = read_rows(directory / "pearson_train.csv")
    names = [r["feature_a"] for r in correlations if r["feature_a"] == r["feature_b"]]
    pairs = {}
    for row in correlations:
        left, right = row["feature_a"], row["feature_b"]
        value = float(row["pearson_r"]) if row["pearson_r"] else float("nan")
        pairs[left, right] = pairs[right, left] = value
    fig, ax = plt.subplots(figsize=(8, 6), layout="constrained")
    heatmap = ax.imshow([[pairs[a, b] for b in names] for a in names], cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(names)), names, rotation=35, ha="right")
    ax.set_yticks(range(len(names)), names)
    ax.set_title("Pearson correlations on training records")
    fig.colorbar(heatmap, ax=ax, label="Pearson r")
    fig.savefig(figures / "pearson_train.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    plot(parser.parse_args().directory)
