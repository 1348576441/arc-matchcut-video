#!/usr/bin/env python3
"""
01_init_project.py
初始化「万物皆弧」视频项目：
1. 创建标准目录结构
2. 生成 1920x1080 黑白圆弧垫图模板 (arc_template_16x9.png) 与透明红线质检图 (arc_guide_overlay.png)
3. 有音源时按实际音轨提取节拍，无音源时只建项
"""

import argparse
import math
import os
import tempfile
import struct
import subprocess
import sys
import zlib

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


def analyze_music(source, audio_dir, min_gap, min_cut):
    try:
        import librosa
    except ImportError:
        sys.exit("[ERR] 缺少节拍分析依赖，请按 README 使用 uv 或安装 librosa==0.11.0")

    # 在临时目录分析，失败时不覆盖原项目的音频和切点。
    with tempfile.TemporaryDirectory(dir=audio_dir) as tmp:
        wav = os.path.join(tmp, "bgm.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-i", source, "-map", "0:a:0",
                        "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", wav], check=True)
        samples, sr = librosa.load(wav, sr=24000)
        duration = len(samples) / sr
        _, beats = librosa.beat.beat_track(y=samples, sr=sr, hop_length=240, units="time")
        cuts = []
        for t in beats:
            if max(min_cut, min_gap) <= t < duration - max(0.15, min_gap):
                if not cuts or t - cuts[-1] >= min_gap:
                    cuts.append(float(t))
        if len(cuts) < 2:
            sys.exit("[ERR] 未找到足够节拍，请试听并人工标点。本次未更新音频及切点，禁止沿用旧表。")
        with open(os.path.join(tmp, "beat_cuts.txt"), "w", encoding="utf-8") as f:
            for t in cuts:
                f.write(f"{t:.6f}\n")
        for name in ("bgm.wav", "beat_cuts.txt"):
            os.replace(os.path.join(tmp, name), os.path.join(audio_dir, name))
        print(f"[OK] 按音轨 {source} 检出 {len(cuts)} 个候选切点，时长 {duration:.3f} 秒。请试听复核。")


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化「万物皆弧」视频项目")
    parser.add_argument("--project", required=True, help="目标项目根目录路径")
    parser.add_argument("--ref-video", default="", help="可选：参考卡点视频路径（仅在未提供独立 BGM 时分析其音轨）")
    parser.add_argument("--bgm", default="", help="可选：优先使用的独立音频文件路径（mp3/wav/m4a）")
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
    source = args.bgm or args.ref_video
    existing = os.path.join(audio_dir, "bgm.wav")
    if not source and os.path.isfile(existing):
        source = existing
    if not source:
        print("[TIP] 暂无音频，仅建项。请提供 --bgm 后再确定切点。")
        return
    if not os.path.isfile(source):
        sys.exit(f"[ERR] 音源不存在：{source}")
    analyze_music(source, audio_dir, args.min_gap, args.min_cut)


if __name__ == "__main__":
    main()
