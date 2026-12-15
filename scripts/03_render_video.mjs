#!/usr/bin/env node
/**
 * 03_render_video.mjs
 * 跨平台、零 npm 依赖的「万物皆弧」4K 60fps 卡点大片一键合成引擎：
 * 1. 自动探测本机 Chrome / Edge 无头模式渲染透明沿弧中英文字幕 PNG
 * 2. 读取 shots.json 与 assets/audio/beat_cuts.txt，自动混编 clips/（优先真动态视频并 -an 去原声）与 keyframes/（高清原画）
 * 3. 自动执行 offsetY 垂直弧线校准，无损拼接 + 混入 bgm.wav，输出 1080p60 + 4K60 + 抽帧验收联系表
 */

import fs from "node:fs";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";

function parseArgs(argv) {
  const args = { project: "", fps: 60, only1080p: false, forceText: false, noPush: false, chrome: "" };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === "--project" && argv[i + 1]) args.project = argv[++i];
    else if (k === "--fps" && argv[i + 1]) args.fps = Number(argv[++i]) || 60;
    else if (k === "--chrome" && argv[i + 1]) args.chrome = argv[++i];
    else if (k === "--only-1080p") args.only1080p = true;
    else if (k === "--force-text") args.forceText = true;
    else if (k === "--no-push") args.noPush = true;
    else if (k === "--help" || k === "-h") {
      console.log(
        "Usage: node 03_render_video.mjs --project <dir> [--fps 60] [--only-1080p] [--force-text] [--no-push] [--chrome <path>]"
      );
      process.exit(0);
    }
  }
  if (!args.project) {
    console.error("[ERR] 请提供 --project <项目根目录>");
    process.exit(1);
  }
  return args;
}

function findBrowser(customPath) {
  if (customPath && fs.existsSync(customPath)) return customPath;
  const candidates = [
    // macOS
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    // Windows
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
    // Linux
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/microsoft-edge",
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  console.error("[ERR] 未找到 Google Chrome 或 Microsoft Edge，请通过 --chrome 手动指定浏览器可执行文件路径。");
  process.exit(1);
}

function getAudioDuration(audioPath) {
  if (!fs.existsSync(audioPath)) return 20.11;
  const out = execFileSync(
    "ffprobe",
    ["-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audioPath],
    { encoding: "utf8" }
  ).trim();
  const d = parseFloat(out);
  return Number.isFinite(d) && d > 1 ? d : 20.11;
}

/**
 * 采样画面字幕落点区域（水平居中 50% 宽，垂直 y=32%~46%）的平均亮度 YAVG (0~255)，
 * 用于自动判断或纠偏白字/深灰字，防止白字融进亮天空、黑字隐身在暗底。
 */
function measureTextZoneLuma(imgPath, offsetY = 0) {
  if (!fs.existsSync(imgPath)) return null;
  const W = 1920, H = 1080;
  const offY = Number(offsetY) || 0;
  const padScale = offY !== 0 ? (H + Math.abs(offY) * 2) / H : 1.0;
  const scaledW = Math.round((W * padScale) / 2) * 2;
  const scaledH = Math.round((H * padScale) / 2) * 2;
  const cropX = Math.round((scaledW - W) / 2);
  const cropY = Math.max(0, Math.round((scaledH - H) / 2 - offY));
  const vf = `scale=${scaledW}:${scaledH}:force_original_aspect_ratio=increase,crop=${W}:${H}:${cropX}:${cropY},crop=960:160:480:340,signalstats,metadata=print:file=-`;
  const res = spawnSync("ffmpeg", ["-v", "error", "-i", imgPath, "-vf", vf, "-frames:v", "1", "-f", "null", "-"], {
    encoding: "utf8",
  });
  const m = (res.stdout || "").match(/lavfi\.signalstats\.YAVG=([0-9.]+)/);
  return m ? parseFloat(m[1]) : null;
}

function getMediaDuration(mediaPath) {
  try {
    const out = execFileSync(
      "ffprobe",
      ["-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", mediaPath],
      { encoding: "utf8" }
    ).trim();
    const d = parseFloat(out);
    return Number.isFinite(d) && d > 0 ? d : 0;
  } catch {
    return 0;
  }
}

function buildOverlayHtml(shot) {
  const color = shot.darkText ? "#1E2229" : "#FFFFFF";
  const subColor = shot.darkText ? "rgba(30,34,41,0.78)" : "rgba(255,255,255,0.88)";
  const shadow = shot.darkText
    ? "0 2px 12px rgba(255,255,255,0.55)"
    : "0 3px 18px rgba(0,0,0,0.55), 0 1px 4px rgba(0,0,0,0.4)";

  const zhFont = `"Songti SC","STSong","SimSun","Noto Serif CJK SC","PingFang SC","Microsoft YaHei",serif`;
  const enFont = `"DIN Condensed","Avenir Next Condensed","Arial Narrow","Helvetica Neue",sans-serif`;

  if (shot.curved) {
    return `<!doctype html><html><head><meta charset="utf-8"><style>
      html,body{margin:0;padding:0;width:1920px;height:1080px;background:transparent;overflow:hidden;}
      svg{width:1920px;height:1080px;display:block;}
      .zh{font-family:${zhFont};font-size:46px;font-weight:600;letter-spacing:6px;fill:${color};}
      .en{font-family:${enFont};font-size:25px;font-weight:500;letter-spacing:3.5px;fill:${subColor};}
    </style></head><body>
      <svg viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <filter id="sh" x="-20%" y="-20%" width="140%" height="140%">
            <feDropShadow dx="0" dy="2" stdDeviation="4" flood-color="${shot.darkText ? "#ffffff" : "#000000"}" flood-opacity="${shot.darkText ? "0.5" : "0.55"}"/>
          </filter>
          <path id="arcZh" d="M 100,565 A 2295,2295 0 0,1 1820,565" />
          <path id="arcEn" d="M 100,608 A 2252,2252 0 0,1 1820,608" />
        </defs>
        <text class="zh" filter="url(#sh)"><textPath href="#arcZh" startOffset="50%" text-anchor="middle">${shot.zh || ""}</textPath></text>
        <text class="en" filter="url(#sh)"><textPath href="#arcEn" startOffset="50%" text-anchor="middle">${shot.en || ""}</textPath></text>
      </svg>
    </body></html>`;
  }

  const zhSize = shot.hero ? 84 : 46;
  const enSize = shot.hero ? 34 : 25;
  const bottomPos = typeof shot.textBottom === "number" ? shot.textBottom : (shot.hero ? 625 : 618);
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    html,body{margin:0;padding:0;width:1920px;height:1080px;background:transparent;overflow:hidden;position:relative;}
    .wrap{position:absolute;left:0;right:0;bottom:${bottomPos}px;text-align:center;}
    .zh{
      font-family:${zhFont};
      font-size:${zhSize}px;
      font-weight:600;
      letter-spacing:${shot.hero ? "10px" : "4px"};
      color:${color};
      text-shadow:${shadow};
      line-height:1.2;
    }
    .en{
      margin-top:${shot.hero ? "8px" : "6px"};
      font-family:${enFont};
      font-size:${enSize}px;
      font-weight:500;
      letter-spacing:${shot.hero ? "5px" : "3px"};
      color:${subColor};
      text-shadow:${shadow};
    }
  </style></head><body>
    <div class="wrap">
      <div class="zh">${shot.zh || ""}</div>
      <div class="en">${shot.en || ""}</div>
    </div>
  </body></html>`;
}

function main() {
  const args = parseArgs(process.argv);
  const PROJ = path.resolve(args.project);
  const SHOTS_JSON = path.join(PROJ, "shots.json");
  const KF_DIR = path.join(PROJ, "assets/keyframes");
  const CLIP_DIR = path.join(PROJ, "assets/clips");
  const AUDIO_PATH = path.join(PROJ, "assets/audio/bgm.wav");
  const CUTS_PATH = path.join(PROJ, "assets/audio/beat_cuts.txt");
  const TEXT_DIR = path.join(PROJ, "build/overlays");
  const SEG_DIR = path.join(PROJ, "build/segments");
  const OUT_DIR = path.join(PROJ, "output");

  if (!fs.existsSync(SHOTS_JSON)) {
    console.error(`[ERR] 缺少分镜配置文件: ${SHOTS_JSON}`);
    process.exit(1);
  }
  if (!fs.existsSync(CUTS_PATH)) {
    console.error(`[ERR] 缺少卡点时间戳文件: ${CUTS_PATH}（请先运行 01_init_project.py）`);
    process.exit(1);
  }

  fs.mkdirSync(TEXT_DIR, { recursive: true });
  fs.mkdirSync(SEG_DIR, { recursive: true });
  fs.mkdirSync(OUT_DIR, { recursive: true });

  const BROWSER = findBrowser(args.chrome);
  const shots = JSON.parse(fs.readFileSync(SHOTS_JSON, "utf8"));
  const totalDur = getAudioDuration(AUDIO_PATH);

  const rawCuts = fs
    .readFileSync(CUTS_PATH, "utf8")
    .trim()
    .split(/\s+/)
    .map(Number)
    .filter((n) => Number.isFinite(n) && n > 0 && n < totalDur - 0.15);

  const timestamps = [0, ...rawCuts, totalDur];
  const segCount = Math.min(shots.length, timestamps.length - 1);
  console.log(`[INFO] 浏览器: ${BROWSER}`);
  console.log(`[INFO] 加载 ${segCount} 个镜头段（音频总长 ${totalDur.toFixed(2)}s, FPS=${args.fps}）`);
  if (!fs.existsSync(AUDIO_PATH)) {
    console.warn(`[WARN] 未找到 ${AUDIO_PATH}，将按默认 ${totalDur}s 渲染无声成片；请先放入 BGM 或重跑 01_init_project.py。`);
  }
  if (shots.length !== timestamps.length - 1) {
    console.warn(
      `[WARN] shots.json 有 ${shots.length} 镜，但卡点表是 ${timestamps.length - 1} 段，只渲染前 ${segCount} 段` +
        `（${shots.length < timestamps.length - 1 ? "成片会比音频短，后半段音乐被截断" : "多出来的镜头被忽略"}）。`
    );
  }

  // Step 1: 渲染透明沿弧字幕 PNG（内置字幕区亮度自动检测与纠偏）
  console.log("[1/4] 正在渲染透明中英文字幕层...");
  for (let i = 0; i < segCount; i++) {
    const shot = { ...shots[i] };
    const sid = shot.id || String(i + 1).padStart(2, "0");
    if (shot.image) {
      const imgPath = path.join(KF_DIR, shot.image);
      const luma = measureTextZoneLuma(imgPath, shot.offsetY);
      if (luma !== null) {
        if (shot.darkText === undefined || shot.darkText === "auto") {
          shot.darkText = luma >= 155;
        } else if (shot.darkText === true && luma < 95) {
          console.warn(`  [AUTO-TEXT] 镜 ${sid} 字幕区偏暗 (YAVG=${luma.toFixed(0)})，自动将 darkText 从 true 纠偏为 false（白字）`);
          shot.darkText = false;
        } else if (shot.darkText === false && luma > 185) {
          console.warn(`  [AUTO-TEXT] 镜 ${sid} 字幕区过亮 (YAVG=${luma.toFixed(0)})，自动将 darkText 从 false 纠偏为 true（深灰字）`);
          shot.darkText = true;
        }
      }
    }
    const htmlPath = path.join(TEXT_DIR, `ov_${sid}.html`);
    const pngPath = path.join(TEXT_DIR, `ov_${sid}.png`);
    const html = buildOverlayHtml(shot);
    // 字幕层缓存按 HTML 内容自动失效：改了 zh/en/curved/darkText/textBottom 后无需再手动加 --force-text
    const htmlChanged = !fs.existsSync(htmlPath) || fs.readFileSync(htmlPath, "utf8") !== html;
    if (!args.forceText && !htmlChanged && fs.existsSync(pngPath) && fs.statSync(pngPath).size > 2000) continue;
    fs.writeFileSync(htmlPath, html, "utf8");
    const fileUrl = "file://" + htmlPath.replace(/\\/g, "/");
    execFileSync(
      BROWSER,
      [
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--default-background-color=00000000",
        "--window-size=1920,1080",
        `--screenshot=${pngPath}`,
        fileUrl,
      ],
      { stdio: "ignore" }
    );
  }

  // Step 2: 逐段编码 1920x1080 帧精确片段
  console.log("[2/4] 正在逐段编码帧精确视频片段...");
  const FPS = args.fps;
  const W = 1920;
  const H = 1080;
  const segPaths = [];
  let videoUsedCount = 0;

  for (let i = 0; i < segCount; i++) {
    const shot = shots[i];
    const sid = shot.id || String(i + 1).padStart(2, "0");
    const rawDur = timestamps[i + 1] - timestamps[i];
    const dur = Math.max(0.15, rawDur);
    const frames = Math.max(8, Math.round(dur * FPS));
    const exactDur = (frames / FPS).toFixed(6);
    if (Math.abs(frames / FPS - rawDur) > 0.02) {
      console.warn(
        `  [WARN] 镜 ${sid} 段长被钳制：卡点间隔 ${rawDur.toFixed(3)}s -> 实际 ${(frames / FPS).toFixed(3)}s（后续卡点会整体偏移）`
      );
    }

    if (!shot.image) {
      console.error(`[ERR] 镜 ${sid} 在 shots.json 里缺少 image 字段`);
      process.exit(1);
    }
    const imgPath = path.join(KF_DIR, shot.image);
    const ovPath = path.join(TEXT_DIR, `ov_${sid}.png`);
    const clipPath = shot.video ? path.join(CLIP_DIR, shot.video) : "";
    const useVideo = clipPath && fs.existsSync(clipPath) && fs.statSync(clipPath).size > 50000;
    const outSeg = path.join(SEG_DIR, `seg_${sid}.mp4`);
    segPaths.push(outSeg);

    const offY = Number(shot.offsetY) || 0;
    const padScale = offY !== 0 ? (H + Math.abs(offY) * 2) / H : 1.0;
    const scaledW = Math.round((W * padScale) / 2) * 2;
    const scaledH = Math.round((H * padScale) / 2) * 2;
    const cropX = Math.round((scaledW - W) / 2);
    const cropY = Math.max(0, Math.round((scaledH - H) / 2 - offY));

    let ffArgs;
    if (useVideo) {
      videoUsedCount++;
      const ss = String(shot.videoStart ?? 0);
      const clipDur = getMediaDuration(clipPath);
      if (clipDur > 0 && Number(ss) + Number(exactDur) > clipDur + 0.05) {
        console.warn(
          `  [WARN] 镜 ${sid} 片段 ${shot.video} 只有 ${clipDur.toFixed(2)}s，从 ${ss}s 起取 ${exactDur}s 不够，本段会偏短、后续卡点整体提前`
        );
      }
      console.log(`  [${sid}] VIDEO (${exactDur}s, ${frames}f) <- ${shot.video}`);
      const fc = [
        `[0:v]fps=${FPS},scale=${scaledW}:${scaledH}:force_original_aspect_ratio=increase:flags=lanczos,crop=${W}:${H}:${cropX}:${cropY},unsharp=5:5:0.5:5:5:0.0[bg]`,
        `[1:v]format=rgba${shot.hero ? `,fade=t=in:st=0:d=0.25:alpha=1` : ""}[txt]`,
        `[bg][txt]overlay=0:0:shortest=1,format=yuv420p[out]`,
      ].join(";");
      ffArgs = [
        "-y", "-ss", ss, "-t", exactDur, "-i", clipPath,
        "-loop", "1", "-framerate", String(FPS), "-t", exactDur, "-i", ovPath,
        "-filter_complex", fc, "-map", "[out]", "-an",
        "-r", String(FPS), "-frames:v", String(frames),
        "-c:v", "libx264", "-preset", "fast", "-crf", "16", outSeg,
      ];
    } else {
      if (!fs.existsSync(imgPath)) {
        console.error(`[ERR] 镜 ${sid} 缺少原画图片: ${imgPath}`);
        process.exit(1);
      }
      console.log(`  [${sid}] IMAGE (${exactDur}s, ${frames}f) <- ${shot.image}${offY ? ` (offsetY=${offY})` : ""}`);
      // 呼吸微推：用 perspective 做亚像素级中心推镜。
      // 注意：不能用 zoompan —— 它把裁切窗口对齐到整数像素，慢速推镜时会每隔几帧跳 1~2px，画面肉眼可见地抖。
      const zoomStep = (0.025 / frames).toFixed(6);
      const z = `(1+on*${zoomStep})`;
      const push = args.noPush
        ? ""
        : `,perspective=x0='W/2-W*${z}/2':y0='H/2-H*${z}/2':x1='W/2+W*${z}/2':y1='H/2-H*${z}/2':x2='W/2-W*${z}/2':y2='H/2+H*${z}/2':x3='W/2+W*${z}/2':y3='H/2+H*${z}/2':sense=destination:eval=frame:interpolation=cubic`;
      const fc = [
        `[0:v]scale=${scaledW}:${scaledH}:force_original_aspect_ratio=increase:flags=lanczos,crop=${W}:${H}:${cropX}:${cropY}${push}[bg]`,
        `[1:v]format=rgba[txt]`,
        `[bg][txt]overlay=0:0:shortest=1,format=yuv420p[out]`,
      ].join(";");
      ffArgs = [
        "-y", "-loop", "1", "-framerate", String(FPS), "-t", exactDur, "-i", imgPath,
        "-loop", "1", "-framerate", String(FPS), "-t", exactDur, "-i", ovPath,
        "-filter_complex", fc, "-map", "[out]", "-an",
        "-r", String(FPS), "-frames:v", String(frames),
        "-c:v", "libx264", "-preset", "fast", "-crf", "16", outSeg,
      ];
    }

    const res = spawnSync("ffmpeg", ffArgs, { stdio: "pipe" });
    if (res.status !== 0) {
      console.error(`[ERR] FFmpeg 编码镜 ${sid} 失败:\n`, res.stderr.toString().slice(-600));
      process.exit(1);
    }
  }

  // Step 3: 拼接全片并混入 BGM -> 1080p60
  if (videoUsedCount === 0) {
    console.warn(
      `[WARN] 当前 assets/clips/ 下未命中任何动态视频（0/${segCount} 镜），全片为纯静图模式，观感会明显偏像 PPT！建议完成步骤 4 为开头及核心长镜头补齐首帧图生视频。`
    );
  } else {
    console.log(`[INFO] 动静混编统计：${videoUsedCount} 镜真动态视频 + ${segCount - videoUsedCount} 镜高清原画`);
  }
  console.log("[3/4] 正在拼接全片并混入 BGM（1080p60）...");
  const concatList = path.join(SEG_DIR, "concat.txt");
  fs.writeFileSync(
    concatList,
    segPaths.map((p) => `file '${p.replace(/\\/g, "/").replace(/'/g, "'\\''")}'`).join("\n"),
    "utf8"
  );

  const out1080 = path.join(OUT_DIR, "final_1080p60.mp4");
  const hasAudio = fs.existsSync(AUDIO_PATH);
  const muxArgs = ["-y", "-f", "concat", "-safe", "0", "-i", concatList];
  if (hasAudio) {
    muxArgs.push("-i", AUDIO_PATH, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest");
  } else {
    muxArgs.push("-map", "0:v:0", "-an");
  }
  muxArgs.push("-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out1080);
  execFileSync("ffmpeg", muxArgs, { stdio: "inherit" });

  // 生成成片抽帧联系表（按实际时长算行数，避免长片被固定 6x7 截断）
  const sheetPath = path.join(OUT_DIR, "final_contact_sheet.jpg");
  const sheetRows = Math.max(1, Math.ceil((totalDur * 2) / 6));
  execFileSync(
    "ffmpeg",
    ["-y", "-i", out1080, "-vf", `fps=2.0,scale=480:-2,tile=6x${sheetRows}`, "-frames:v", "1", "-q:v", "2", sheetPath],
    { stdio: "ignore" }
  );

  if (!args.only1080p) {
    console.log("[4/4] 正在超采锐化输出 4K 60fps 母版（3840x2160）...");
    const out4K = path.join(OUT_DIR, "final_4K60.mp4");
    execFileSync(
      "ffmpeg",
      [
        "-y", "-i", out1080,
        "-vf", "scale=3840:2160:flags=lanczos,unsharp=3:3:0.35:3:3:0.0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", out4K,
      ],
      { stdio: "inherit" }
    );
    console.log(`[DONE] 4K 60fps 交付母版: ${out4K}`);
  }
  console.log(`[DONE] 1080p 60fps 预览版: ${out1080}`);
  console.log(`[DONE] 成片验收联系表: ${sheetPath}`);
}

main();
