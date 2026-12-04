# -*- coding: utf-8 -*-
"""
下载安徽省教育厅转载的《2026 年普通高校招生普通本科批院校投档最低分及名次
（物理科目组合）》17 张扫描长图（无文字层、带蓝色斜水印）。

原图属中间产物，落盘到 data/real/_raw/ah_2026/imgs/（已 gitignore，不入库）；
随后由 parse_ah_2026_ocr.py 做 RapidOCR 识别。

源页：https://jyt.ah.gov.cn/public/7071/40796643.html
用法：
    python3 src/collection/fetch_ah_2026_images.py
"""
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMGDIR = ROOT / "data/real/_raw/ah_2026/imgs"

BASE = "https://jyt.ah.gov.cn"
PATHS = [
    "/group3/M00/14/CC/wKg86mpmsr-AYi_tAAx8S7SSPWI037.jpg",
    "/group3/M00/14/CC/wKg86mpmsraAeXDPAA0dCmFNVMo652.jpg",
    "/group3/M00/14/CC/wKg86mpmsreAV47JAA0P_dT-8iA243.jpg",
    "/group3/M00/14/CC/wKg86mpmsriAb5-6AA1Z4k50NyY498.jpg",
    "/group3/M00/14/CC/wKg86mpmsriAXT0mAA0LQ75szPY060.jpg",
    "/group3/M00/14/CC/wKg86mpmsrmAMMd-AA1ELiS8XhA677.jpg",
    "/group3/M00/14/CC/wKg86mpmsrmAYp9AAAzfD_8PIho432.jpg",
    "/group3/M00/14/CC/wKg86mpmsrqATnWWAAyWszVcKTQ510.jpg",
    "/group3/M00/14/CC/wKg86mpmsrqAWr_EAAzX8ZN4RjU801.jpg",
    "/group3/M00/14/CC/wKg86mpmsruAfCDoAA2NVgJCfDk517.jpg",
    "/group3/M00/14/CC/wKg86mpmsruAZYHKAA0X8yMMTgk672.jpg",
    "/group3/M00/14/CC/wKg86mpmssCALxElAAz1ny-g3XM088.jpg",
    "/group3/M00/14/CC/wKg86mpmssCAPnzvAAzmJgUhaws406.jpg",
    "/group3/M00/14/CC/wKg86mpmssGADVPoAA2tNK71nBo238.jpg",
    "/group3/M00/14/CC/wKg86mpmssGAfxxCAAzqVp0FEzQ518.jpg",
    "/group3/M00/14/CC/wKg86mpmssKABS6_AAzXXvSwnGQ241.jpg",
    "/group3/M00/14/CC/wKg86mpmssKATC35AA3pVVzzXn8928.jpg",
]

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def main():
    IMGDIR.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(PATHS, 1):
        dst = IMGDIR / f"ah26_{i:02d}.jpg"
        if dst.exists() and dst.stat().st_size > 10000:
            print(f"{i:02d} 已存在 {dst.stat().st_size} B")
            continue
        req = urllib.request.Request(BASE + p, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        dst.write_bytes(data)
        print(f"{i:02d} 下载 {len(data)} B  {dst.name}")
    print("完成")


if __name__ == "__main__":
    main()
