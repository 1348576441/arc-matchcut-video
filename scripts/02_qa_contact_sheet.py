#!/usr/bin/env python3
"""
02_qa_contact_sheet.py
将 assets/keyframes/ 下的所有原画叠加红色全局圆弧参考线，自动拼成网格质检图。

两种模式：
  - 默认（原始）：assets/qa/qa_all_overlay.jpg
      原画原样叠红线，用来判断每一镜该填多少 offsetY。
  - --apply-offset：assets/qa/qa_final_alignment.jpg
      先按 shots.json 的 offsetY，用与 03_render_video.mjs 完全一致的缩放/裁切逻辑预校正，
      再叠红线。它反映的是「成片真实对齐」结果，用来验收（原始图合格 ≠ 成片合格）。
"""

import argparse
import glob
import json
import math
import os
import re
import subprocess
import sys

W, H = 1920, 1080
TILE_W, TILE_H = 480, 270


def js_round(x: float) -> int:
    """与 JavaScript Math.round 一致（四舍五入，.5 进位），避免 Python 银行家舍入造成偏差。"""
    return int(math.floor(x + 0.5))


def offset_crop(off_y: float):
    """复刻 03_render_video.mjs 的 offsetY 预校正：放大后从指定位置裁回 1920x1080。

    正值把画面整体往下压（弧线偏高时用），负值把画面整体往上提（弧线偏低时用）。
    """
    pad = (H + abs(off_y) * 2) / H if off_y != 0 else 1.0
    sw = js_round(W * pad / 2) * 2
    sh = js_round(H * pad / 2) * 2
    cx = js_round((sw - W) / 2)
    cy = max(0, js_round((sh - H) / 2 - off_y))
    return sw, sh, cx, cy


def load_shots(proj: str):
    """返回 (图片名 -> [(镜头 id, offsetY), ...], 镜头总数)。同一张图被多个镜头复用时按出现顺序全部保留。"""
    p = os.path.join(proj, "shots.json")
    if not os.path.exists(p):
        return {}, 0
    try:
        with open(p, encoding="utf-8") as f:
            shots = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] shots.json 解析失败，将退回按文件名编号: {exc}", file=sys.stderr)
        return {}, 0
    mapping = {}
    for i, s in enumerate(shots, 1):
        img = s.get("image")
        if not img:
            continue
        sid = str(s.get("id") or f"{i:02d}")
        mapping.setdefault(img, []).append((sid, float(s.get("offsetY") or 0)))
    return mapping, len(shots)


def label_for(fpath: str, idx: int, shot_map: dict) -> str:
    base = os.path.basename(fpath)
    if base in shot_map:
        ids = [sid for sid, _ in shot_map[base]]
        # 首尾复用同一张图时，以第一次出现的镜头编号为准，并标出复用次数
        return ids[0] + (f"x{len(ids)}" if len(ids) > 1 else "")
    m = re.match(r"^(\d+)", base)
    if m:
        return m.group(1)
    return f"{idx:02d}"


def main() -> None:
    parser = argparse.ArgumentParser(description="生成红线圆弧对齐质检拼图")
    parser.add_argument("--project", required=True, help="项目根目录路径")
    parser.add_argument(
        "--apply-offset",
        action="store_true",
        help="按 shots.json 的 offsetY 预校正后再叠红线，输出成片真实对齐验收图",
    )
    args = parser.parse_args()

    proj = os.path.abspath(args.project)
    kf_dir = os.path.join(proj, "assets/keyframes")
    ovl = os.path.join(proj, "assets/templates/arc_guide_overlay.png")
    qa_dir = os.path.join(proj, "assets/qa")
    tile_dir = os.path.join(qa_dir, "tiles_final" if args.apply_offset else "tiles")
    os.makedirs(tile_dir, exist_ok=True)

    if not os.path.exists(ovl):
        print(f"[ERR] 缺少红线参考图 {ovl}，请先运行 01_init_project.py", file=sys.stderr)
        sys.exit(1)

    exts = ("*.jpg", "*.jpeg", "*.png", "*.webp")
    files = []
    for ext in exts:
        files.extend(glob.glob(os.path.join(kf_dir, ext)))
    files = sorted(files)

    if not files:
        print(f"[ERR] {kf_dir} 下未找到任何原画图片", file=sys.stderr)
        sys.exit(1)

    shot_map, shot_count = load_shots(proj)

    # 交叉核对：shots.json 引用的图是否存在、是否有图没被任何镜头引用
    if shot_map:
        on_disk = {os.path.basename(f) for f in files}
        missing = sorted(img for img in shot_map if img not in on_disk)
        unused = sorted(on_disk - set(shot_map))
        if missing:
            print(f"[WARN] shots.json 引用了 {len(missing)} 张不存在的原画: {', '.join(missing)}")
        if unused:
            print(f"[WARN] 有 {len(unused)} 张原画没被任何镜头引用: {', '.join(unused)}")
        if shot_count and shot_count != len(files):
            print(
                f"[INFO] shots.json 共 {shot_count} 镜，keyframes 目录有 {len(files)} 张图"
                f"（首尾复用同一张图属正常情况）"
            )

    # 清理旧瓦片
    for old in glob.glob(os.path.join(tile_dir, "t_*.jpg")):
        os.remove(old)

    mode = "成片真实对齐（含 offsetY 预校正）" if args.apply_offset else "原始原画"
    print(f"[INFO] 正在为 {len(files)} 张原画叠加红线基准并编号（模式：{mode}）...")

    for idx, fpath in enumerate(files, 1):
        out_tile = os.path.join(tile_dir, f"t_{idx:03d}.jpg")
        base = os.path.basename(fpath)
        label = re.sub(r"[^0-9A-Za-z_-]", "", label_for(fpath, idx, shot_map)) or f"{idx:02d}"

        pre = f"scale={TILE_W}:{TILE_H}:force_original_aspect_ratio=increase,crop={TILE_W}:{TILE_H}"
        if args.apply_offset:
            entries = shot_map.get(base, [("", 0)])
            off_y = entries[0][1]
            if len({o for _, o in entries}) > 1:
                print(
                    f"[WARN] {base} 被镜头 {'/'.join(sid for sid, _ in entries)} 复用，但 offsetY 不一致"
                    f"（{sorted({o for _, o in entries})}）；质检图只按第一个镜头 {entries[0][0]} 展示，"
                    f"请确认复用镜头填了同样的 offsetY，否则成片里那一镜的弧线会错位。"
                )
            if off_y != 0:
                sw, sh, cx, cy = offset_crop(off_y)
                pre = (
                    f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
                    f"crop={W}:{H}:{cx}:{cy}," + pre
                )
                label = f"{label}{int(off_y):+d}"

        cmd = [
            "ffmpeg", "-y", "-i", fpath, "-i", ovl,
            "-filter_complex",
            (
                f"[0:v]{pre}[v];"
                f"[1:v]scale={TILE_W}:{TILE_H}[o];"
                f"[v][o]overlay=0:0,"
                f"drawtext=text='{label}':x=10:y=10:fontsize=28:fontcolor=yellow:box=1:boxcolor=black@0.6[out]"
            ),
            "-map", "[out]", "-q:v", "3", out_tile,
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    n = len(files)
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    out_sheet = os.path.join(
        qa_dir, "qa_final_alignment.jpg" if args.apply_offset else "qa_all_overlay.jpg"
    )

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", os.path.join(tile_dir, "t_%03d.jpg"),
            "-vf", f"tile={cols}x{rows}",
            "-frames:v", "1", "-q:v", "2",
            out_sheet,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    print(f"[OK] {cols}x{rows} 红线对齐质检总览图已生成: {out_sheet}")


if __name__ == "__main__":
    main()
