#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["librosa==0.11.0"]
# ///
"""
01_init_project.py
初始化「万物皆弧」视频项目：
1. 创建标准目录结构
2. 生成 1920x1080 黑白圆弧垫图模板 (arc_template_16x9.png) 与透明红线质检图 (arc_guide_overlay.png)
3. 有音源时按实际音轨提取节拍，无音源时只建项
"""

import argparse
import math
import re
import shutil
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


def reference_targets(path, duration):
    # 将参考片硬切位置按片长归一化，只用作选拍目标。
    length = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=duration", "-of", "csv=p=0", path], text=True).strip())
    if not math.isfinite(length) or length <= 0:
        sys.exit("[ERR] 参考片时长无效，请先转为普通 MP4。")
    proc = subprocess.run([
        "ffmpeg", "-hide_banner", "-i", path, "-an", "-vf",
        "setpts=PTS-STARTPTS,scale=320:-2,select='gt(scene,0.22)',showinfo",
        "-f", "null", "-"
    ], capture_output=True, text=True, check=True)
    return [float(t) * duration / length for t in re.findall(r"pts_time:([0-9.]+)", proc.stderr)]


def select_cuts(samples, sr, beats, duration, args, librosa):
    import numpy as np

    grid = [float(t) for t in beats if np.any(samples[max(0, round(t*sr)-2400):round(t*sr)+2400]) and max(args.min_cut, args.min_gap) <= t
            < duration - max(0.15, args.min_gap)]
    if len(grid) < 2:
        return []
    onset = librosa.onset.onset_strength(y=samples, sr=sr, hop_length=240)
    rms = librosa.feature.rms(y=samples, hop_length=240)[0]
    def score(t):
        i = round(t * sr / 240)
        return float(max(onset[max(0, i-4):i+5], default=0))
    strength = np.array([score(t) for t in grid])
    strength /= max(float(strength.max()), 1e-9)
    targets = reference_targets(args.ref_video, duration) if args.ref_video else []
    chosen = []
    if targets:
        # 密集切点可以合并，不在没有节拍的位置强行补刀。
        period = float(np.median(np.diff(grid)))
        for target in targets:
            if target < args.min_cut or target >= duration - 0.15:
                continue
            i = min(range(len(grid)), key=lambda j: abs(grid[j]-target) - 0.2*period*strength[j])
            if abs(grid[i]-target) <= 0.75*period:
                chosen.append(grid[i])
        print(f"[INFO] 参考片检测到 {len(targets)} 个画面切点，已映射到所选音乐。")
    else:
        if args.ref_video:
            print("[WARN] 未检出参考片硬切，改用音乐能量选拍。")
        # 以四拍为一组，比较各组响度。弱段每两拍选较强拍，强段逐拍。
        levels = [float(np.mean(rms[round(grid[i]*100):round(
            (grid[i+4] if i+4 < len(grid) else duration)*100)]))
                  for i in range(0, len(grid), 4)]
        threshold = max(levels) * 0.85
        for group, level in enumerate(levels):
            start = group * 4
            dense = level >= threshold and min(levels) < threshold
            for i in range(start, min(start+4, len(grid)), 2):
                pair = grid[i:i+2]
                if dense:
                    chosen.extend(pair)
                else:
                    chosen.append(pair[int(np.argmax(strength[i:i+2]))])
    cuts = []
    for t in sorted(set(chosen)):
        if not cuts or t - cuts[-1] >= args.min_gap:
            cuts.append(t)
    return cuts


def analyze_music(source, audio_dir, args):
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
        _, beats = librosa.beat.beat_track(y=samples, sr=sr, hop_length=240, trim=False, units="time")
        cuts = select_cuts(samples, sr, beats, duration, args, librosa)
        if not cuts:
            sys.exit("[ERR] 未找到可用切点，请试听并人工标点。本次未更新音频及切点，禁止沿用旧表。")
        with open(os.path.join(tmp, "beat_cuts.txt"), "w", encoding="utf-8") as f:
            for t in cuts:
                f.write(f"{t:.6f}\n")
        names = ("bgm.wav", "beat_cuts.txt")
        old = [name for name in names if os.path.exists(os.path.join(audio_dir, name))]
        if old:
            if not args.overwrite:
                sys.exit("[ERR] 已有音频或切点，未覆盖。")
            backup = tempfile.mkdtemp(prefix="backup-", dir=audio_dir)
            for name in old:
                shutil.copy2(os.path.join(audio_dir, name), backup)
            print(f"[OK] 原音频和切点已备份至 {backup}")
        written = []
        try:
            for name in names:
                os.replace(os.path.join(tmp, name), os.path.join(audio_dir, name))
                written.append(name)
        except OSError:
            for name in written:
                dest = os.path.join(audio_dir, name)
                if name in old:
                    shutil.copy2(os.path.join(backup, name), dest)
                else:
                    os.unlink(dest)
            raise
        print(f"[OK] 按音轨 {source} 检出 {len(cuts)} 个候选切点，时长 {duration:.3f} 秒。请试听复核。")


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化「万物皆弧」视频项目")
    parser.add_argument("--project", required=True, help="目标项目根目录路径")
    parser.add_argument("--ref-video", default="", help="可选：参考画面节奏，缺少独立 BGM 时同时使用其音轨")
    parser.add_argument("--bgm", default="", help="可选：优先使用的独立音频文件路径（mp3/wav/m4a）")
    parser.add_argument(
        "--min-gap",
        type=float,
        default=0.08,
        help="相邻切点最小间隔（秒），低于此值视为同一次切镜的抖动误检（默认 0.08，约 60fps 下 5 帧）",
    )
    parser.add_argument("--min-cut", type=float, default=0.6, help="开场最短秒数（默认 0.6）")
    parser.add_argument("--overwrite", action="store_true", help="备份旧音频和卡点后允许更新")
    args = parser.parse_args()
    if not all(math.isfinite(v) and v >= 0 for v in (args.min_cut, args.min_gap)):
        parser.error("时间参数必须是非负有限数")

    proj = os.path.abspath(args.project)
    audio_dir = os.path.join(proj, "assets/audio")
    if not args.overwrite and any(os.path.exists(os.path.join(audio_dir, f))
                                  for f in ("bgm.wav", "beat_cuts.txt")):
        sys.exit("[保护] 已有音频或卡点，未修改项目。请另建项目，或确认后用 --overwrite 备份重算。")
    dirs = [
        "assets/originals",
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
    analyze_music(source, audio_dir, args)


if __name__ == "__main__":
    main()
