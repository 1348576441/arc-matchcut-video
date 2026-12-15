#!/usr/bin/env python3
"""
01_init_project.py
零外部依赖初始化「万物皆弧」视频项目：
1. 创建标准目录结构
2. 生成 1920x1080 黑白圆弧垫图模板 (arc_template_16x9.png) 与透明红线质检图 (arc_guide_overlay.png)
3. 可选：从参考视频提取 48kHz BGM 与精确卡点时间戳，或生成默认 20.11s 标准节奏表
"""

import argparse
import math
import os
import re
import struct
import subprocess
import sys
import zlib

# 默认 20.11s「前慢 -> 中段提速 -> 尾声骤停呼应」37 切点（38 段）标准节拍表
DEFAULT_CUTS = [
    1.317, 2.383, 3.400, 3.850, 4.317, 4.833, 5.433, 5.950, 6.517, 7.117,
    7.617, 8.183, 8.783, 9.117, 9.517, 9.817, 10.250, 10.733, 11.050, 11.450,
    11.783, 12.100, 12.533, 12.817, 13.050, 13.383, 13.683, 13.983, 14.317,
    14.533, 14.817, 15.100, 15.383, 15.617, 15.817, 16.017, 17.783,
]


def save_png(path: str, width: int, height: int, rgba_bytes: bytes) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    stride = width * 4
    raw = b"".join(b"\x00" + rgba_bytes[y * stride : (y + 1) * stride] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)


def generate_arc_templates(tpl_dir: str, top_y: int = 500, edge_y: int = 720) -> None:
    W, H = 1920, 1080
    d = edge_y - top_y
    R = (960**2 + d**2) / (2.0 * d)
    cx, cy = W / 2.0, top_y + R

    tpl = bytearray(W * H * 4)
    ovl = bytearray(W * H * 4)

    for y in range(H):
        dy = y - cy
        dy2 = dy * dy
        row_off = y * W * 4
        for x in range(W):
            dx = x - cx
            dist = math.sqrt(dx * dx + dy2)
            idx = row_off + x * 4
            if abs(dist - R) <= 3.5:
                tpl[idx : idx + 4] = b"\xff\xff\xff\xff"
                ovl[idx : idx + 4] = b"\xff\x3c\x3c\xd8"
            elif dist < R:
                tpl[idx : idx + 4] = b"\x48\x48\x50\xff"
            else:
                tpl[idx : idx + 4] = b"\x12\x12\x16\xff"

    tpl_path = os.path.join(tpl_dir, "arc_template_16x9.png")
    ovl_path = os.path.join(tpl_dir, "arc_guide_overlay.png")
    save_png(tpl_path, W, H, bytes(tpl))
    save_png(ovl_path, W, H, bytes(ovl))
    print(f"[OK] 圆弧垫图模板已生成: {tpl_path}")
    print(f"[OK] 红线质检参考图已生成: {ovl_path} (弧顶 y={top_y}, 边缘 y={edge_y}, 半径 R={R:.1f})")


def extract_from_ref_video(
    ref_video: str,
    audio_dir: str,
    threshold: float = 0.22,
    min_gap: float = 0.08,
    min_cut: float = 0.1,
) -> None:
    bgm_wav = os.path.join(audio_dir, "bgm.wav")
    cuts_txt = os.path.join(audio_dir, "beat_cuts.txt")

    r = subprocess.run(
        ["ffmpeg", "-y", "-i", ref_video, "-vn", "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2", bgm_wav],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if r.returncode != 0:
        print(
            f"[ERR] 参考视频没有可用的音轨，无法提取 BGM：{ref_video}\n"
            f"      请改用 --bgm 单独提供音频文件。",
            file=sys.stderr,
        )
        sys.exit(1)
    print(f"[OK] 已从参考视频提取 48kHz BGM: {bgm_wav}")

    proc = subprocess.run(
        ["ffmpeg", "-i", ref_video, "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    raw_times = [float(m) for m in re.findall(r"pts_time:([0-9.]+)", proc.stderr)]
    # 过滤同一次切镜被重复检出的抖动误检。
    # 注意：阈值必须明显小于成片里真实存在的超快切（参考片实测有 0.167s 的真快切），
    # 旧版写死 0.18s 会把这种真快切一并删掉，导致卡点整体错位。
    cleaned = []
    for t in raw_times:
        if t < min_cut:
            print(f"[WARN] 丢弃过早的切点 {t:.6f}s（早于 --min-cut {min_cut}s）")
            continue
        if cleaned and (t - cleaned[-1]) < min_gap:
            print(
                f"[WARN] 丢弃疑似抖动误检 {t:.6f}s"
                f"（距上一切点仅 {t - cleaned[-1]:.3f}s，小于 --min-gap {min_gap}s）"
            )
            continue
        cleaned.append(t)

    with open(cuts_txt, "w", encoding="utf-8") as f:
        for t in cleaned:
            f.write(f"{t:.6f}\n")
    print(f"[OK] 已检测并写入 {len(cleaned)} 个切镜卡点（共 {len(cleaned) + 1} 段）: {cuts_txt}")


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化「万物皆弧」视频项目")
    parser.add_argument("--project", required=True, help="目标项目根目录路径")
    parser.add_argument("--ref-video", default="", help="可选：参考卡点视频路径（自动提取 BGM 与切镜时间戳）")
    parser.add_argument("--bgm", default="", help="可选：独立音频文件路径（mp3/wav/m4a）")
    parser.add_argument("--scene-threshold", type=float, default=0.22, help="参考视频切镜检测灵敏度（默认 0.22）")
    parser.add_argument(
        "--min-gap",
        type=float,
        default=0.08,
        help="相邻切点最小间隔（秒），低于此值视为同一次切镜的抖动误检（默认 0.08，约 60fps 下 5 帧）",
    )
    parser.add_argument("--min-cut", type=float, default=0.1, help="丢弃早于此时间的切点（默认 0.1）")
    args = parser.parse_args()

    proj = os.path.abspath(args.project)
    dirs = [
        "assets/templates",
        "assets/keyframes",
        "assets/clips",
        "assets/audio",
        "assets/qa",
        "build/overlays",
        "build/segments",
        "output",
    ]
    for d in dirs:
        os.makedirs(os.path.join(proj, d), exist_ok=True)
    print(f"[OK] 项目目录已就绪: {proj}")

    generate_arc_templates(os.path.join(proj, "assets/templates"))

    audio_dir = os.path.join(proj, "assets/audio")
    cuts_txt = os.path.join(audio_dir, "beat_cuts.txt")
    bgm_wav = os.path.join(audio_dir, "bgm.wav")

    if args.ref_video:
        if not os.path.exists(args.ref_video):
            print(f"[ERR] 参考视频不存在: {args.ref_video}", file=sys.stderr)
            sys.exit(1)
        extract_from_ref_video(args.ref_video, audio_dir, args.scene_threshold, args.min_gap, args.min_cut)
    else:
        with open(cuts_txt, "w", encoding="utf-8") as f:
            for t in DEFAULT_CUTS:
                f.write(f"{t:.6f}\n")
        print(f"[OK] 已写入默认 38 段标准卡点节奏表: {cuts_txt}")
        if args.bgm:
            if not os.path.exists(args.bgm):
                print(f"[ERR] BGM 文件不存在: {args.bgm}", file=sys.stderr)
                sys.exit(1)
            subprocess.run(
                ["ffmpeg", "-y", "-i", args.bgm, "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2", bgm_wav],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            print(f"[OK] 已转换 BGM 为 48kHz WAV: {bgm_wav}")
        else:
            print(f"[TIP] 尚未提供 BGM，请稍后将音频放入 {bgm_wav}（或重新带 --bgm / --ref-video 运行本脚本）")


if __name__ == "__main__":
    main()
