import asyncio
import json
import subprocess
import wave
from pathlib import Path

import edge_tts
import numpy as np
from gtts import gTTS
from playwright.async_api import async_playwright

ROOT = Path(__file__).parent.resolve()
CONFIG_PATH = ROOT / "script_config.json"
TMP_DIR = ROOT / ".tmp_render"
OUT_DIR = ROOT / "output"
OUT_MP4 = OUT_DIR / "pigeon_explainer.mp4"
PIPER_MODEL = ROOT / "voices" / "en_US-ryan-medium.onnx"


def synthesize_ui_sfx(path: Path, duration: float, sample_rate: int = 48000):
    """Generate subtle procedural UI ticks/whooshes for HUD beats (no external assets needed)."""
    n_samples = int(duration * sample_rate)
    audio = np.zeros(n_samples, dtype=np.float32)

    def add_tone(t_start: float, dur: float, f0: float, f1: float, amp: float = 0.08):
        i0 = int(t_start * sample_rate)
        length = int(dur * sample_rate)
        if i0 + length > n_samples or i0 < 0:
            return
        t = np.linspace(0, dur, length, endpoint=False)
        freq = np.linspace(f0, f1, length)
        phase = 2 * np.pi * np.cumsum(freq) / sample_rate
        env = np.sin(np.pi * t / dur) ** 1.5
        audio[i0 : i0 + length] += (amp * env * np.sin(phase)).astype(np.float32)

    add_tone(3.0, 0.18, 660, 1180, 0.09)
    for t_snap in [9.7, 11.2]:
        add_tone(t_snap, 0.14, 320, 920, 0.07)
    add_tone(12.6, 0.16, 520, 1040, 0.08)
    add_tone(16.5, 0.22, 220, 440, 0.07)
    add_tone(20.4, 0.16, 620, 1080, 0.07)

    pcm = np.clip(audio * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


async def synthesize_line(text: str, out_path: Path, voice: str, rate: str, use_edge: bool) -> bool:
    """Try edge-tts first; fall back to local Piper neural TTS, then gTTS."""
    if use_edge:
        try:
            comm = edge_tts.Communicate(text, voice=voice, rate=rate)
            await comm.save(str(out_path))
            if out_path.exists() and out_path.stat().st_size > 0:
                return True
        except Exception as e:
            print(f"[TTS] edge-tts failed ({type(e).__name__}: {e}). Switching to offline Piper/gTTS fallback...", flush=True)

    # Tier 2: Offline Piper neural TTS
    if PIPER_MODEL.exists():
        wav_tmp = out_path.with_suffix(".piper.wav")
        proc = subprocess.run(
            ["piper", "--model", str(PIPER_MODEL), "--output_file", str(wav_tmp)],
            input=text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if proc.returncode == 0 and wav_tmp.exists() and wav_tmp.stat().st_size > 0:
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(wav_tmp), "-af", "atempo=1.08", str(out_path)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return False

    # Tier 3: gTTS fallback
    raw_mp3 = out_path.with_suffix(".gtts.mp3")
    gTTS(text=text, lang="en", tld="com").save(str(raw_mp3))
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_mp3), "-af", "atempo=1.12", str(out_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return False


async def generate_voiceover(config: dict, out_wav: Path):
    """Generate per-caption TTS clips and assemble them at exact timestamps via FFmpeg."""
    voice = config.get("voice", "en-US-AndrewNeural")
    rate = config.get("voice_rate", "+5%")
    captions = config["captions"]
    duration = float(config["duration"])

    sfx_wav = TMP_DIR / "sfx.wav"
    synthesize_ui_sfx(sfx_wav, duration)

    clip_paths = []
    edge_ok = True
    for idx, cap in enumerate(captions):
        clip_path = TMP_DIR / f"line_{idx:02d}.mp3"
        edge_ok = await synthesize_line(cap["text"], clip_path, voice, rate, use_edge=edge_ok)
        clip_paths.append((cap["start"], clip_path))

    inputs = ["-i", str(sfx_wav)]
    filter_parts = ["[0:a]volume=0.85[sfx]"]
    mix_labels = ["[sfx]"]

    for idx, (start_sec, clip_path) in enumerate(clip_paths, start=1):
        inputs.extend(["-i", str(clip_path)])
        delay_ms = max(0, int(round(start_sec * 1000)))
        label = f"a{idx}"
        filter_parts.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.15[{label}]")
        mix_labels.append(f"[{label}]")

    amix = "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0[out]"
    filter_parts.append(amix)

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[out]",
        "-t", str(duration),
        "-ar", "48000",
        "-ac", "2",
        str(out_wav),
    ]
    subprocess.run(cmd, check=True)


async def render_frames_to_mp4(config: dict, audio_wav: Path):
    fps = int(config["fps"])
    width = int(config["width"])
    height = int(config["height"])
    duration = float(config["duration"])
    total_frames = int(round(fps * duration))

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "image2pipe",
        "-vcodec", "png",
        "-r", str(fps),
        "-i", "-",
        "-i", str(audio_wav),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        "-movflags", "+faststart",
        str(OUT_MP4),
    ]
    ffmpeg_proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-webgl",
                "--ignore-gpu-blocklist",
                "--no-sandbox",
            ],
        )
        page = await browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        scene_url = (ROOT / "scene.html").as_uri()
        await page.goto(scene_url, wait_until="networkidle")
        await page.evaluate("(cfg) => window.initScene(cfg)", config)

        for frame_idx in range(total_frames):
            t = frame_idx / fps
            await page.evaluate("(time) => window.setTime(time)", t)
            png_bytes = await page.screenshot(type="png")
            ffmpeg_proc.stdin.write(png_bytes)
            if frame_idx % 60 == 0 or frame_idx == total_frames - 1:
                pct = (frame_idx + 1) / total_frames * 100
                print(f"Rendered frame {frame_idx + 1}/{total_frames} ({pct:.1f}%)", flush=True)

        await browser.close()

    ffmpeg_proc.stdin.close()
    ret = ffmpeg_proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg exited with code {ret}")


async def main():
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)

    audio_wav = TMP_DIR / "master_audio.wav"
    print("Generating voiceover and procedural SFX...")
    await generate_voiceover(config, audio_wav)

    print("Rendering 3D WebGL + HUD frames and encoding MP4...")
    await render_frames_to_mp4(config, audio_wav)
    print(f"Done! Output saved to: {OUT_MP4}")


if __name__ == "__main__":
    asyncio.run(main())
