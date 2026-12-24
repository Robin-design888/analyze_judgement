import asyncio
import shutil
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path
import edge_tts

VOICE_NAME = "zh-TW-HsiaoChenNeural"

VIDEO_IN   = "防貪大作戰_90秒像素動態預覽.mp4"
BGM_IN     = "防貪大作戰_90秒原創配樂音效.wav"
VOICE_OUT  = "旁白_90秒精準對時.wav"
FINAL_MP4  = "防貪大作戰_90秒完整正式版.mp4"

TOTAL_DURATION_SEC = 90.0
SAMPLE_RATE        = 24000
BGM_BASE_VOLUME    = 0.28
VOICE_VOLUME       = 1.20

SEGMENTS = [
    (5.0,  5.0, "+5%", "+0Hz", "每一年，各機關都努力將寶貴的防貪經驗，編撰成一本本指引。"),
    (10.2, 4.8, "+5%", "+2Hz", "但你有沒有想過，如果這些經驗能夠整合共享，會發生什麼事呢？"),
    (15.5, 4.3, "+8%", "+4Hz", "歡迎加入，《防貪大作戰》！"),
    (20.2, 5.8, "+5%", "+0Hz", "過去，各機關累積了豐富經驗，卻分散在各地。"),
    (26.1, 5.7, "+6%", "+0Hz", "遇到相似業務，難免重複編撰、耗費資源；同仁想查資料，也不易一次找到。"),
    (32.2, 6.3, "+8%", "+2Hz", "所以這一次，我們決定組隊闖關！廉政署號召跨機關夥伴，成立研究小組。"),
    (38.6, 6.2, "+8%", "+3Hz", "無論你擅長分析、實務，或審查整併，都是關鍵技能！"),
    (45.2, 9.6, "+6%", "+0Hz", "我們將整合一一一至一一五年歷年指引與司法判決，透過 AI 與 Python 輔助篩選，歸納五大篇章、十九項共通風險。"),
    (55.2, 9.6, "+6%", "+0Hz", "再由小組人工審認、精選案例，研擬具體防制措施，合力編製跨機關共享的防貪指引電子書。"),
    (65.2, 7.3, "+5%", "+1Hz", "未來上架後，公務人員遇到疑問，能快速辨識風險、做好預防；"),
    (72.6, 7.2, "+5%", "+1Hz", "政風夥伴也能減少重複編撰、減輕負擔，發揮更大防貪效能！"),
    (80.2, 9.3, "+3%", "+2Hz", "每一份經驗，都是防貪的重要力量。這一次，讓我們一起組隊，啟動新的防貪任務！"),
]


def get_ffmpeg_exe() -> str:
    local_exe = Path(__file__).resolve().parent / "ffmpeg.exe"
    if local_exe.exists():
        return str(local_exe)
    sys_exe = shutil.which("ffmpeg")
    if sys_exe:
        return sys_exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("❌ 找不到 ffmpeg！請先執行：pip install imageio-ffmpeg")


FFMPEG_EXE = ""


def check_prerequisites():
    global FFMPEG_EXE
    FFMPEG_EXE = get_ffmpeg_exe()
    print(f"🔧 使用 FFmpeg：{FFMPEG_EXE}")
    for f in [VIDEO_IN, BGM_IN]:
        if not Path(f).exists():
            sys.exit(f"❌ 找不到素材檔案：{f}\n   請確認它與本程式放在同一個資料夾。")


def mp3_to_fitted_wav(mp3_path: Path, wav_path: Path, target_max_sec: float) -> float:
    subprocess.run(
        [
            FFMPEG_EXE, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(mp3_path),
            "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
            str(wav_path),
        ],
        check=True,
    )
    with wave.open(str(wav_path), "rb") as wf:
        dur = wf.getnframes() / wf.getframerate()

    if dur <= target_max_sec:
        return dur

    factor = min(1.35, (dur / target_max_sec) * 1.02)
    print(f"   ↳ 該句長度 {dur:.2f}s 略超過上限 {target_max_sec:.2f}s，自動微調語速 {factor:.2f}x")
    fitted_path = wav_path.with_name(wav_path.stem + "_fit.wav")
    subprocess.run(
        [
            FFMPEG_EXE, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(wav_path),
            "-filter:a", f"atempo={factor:.4f}",
            "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
            str(fitted_path),
        ],
        check=True,
    )
    fitted_path.replace(wav_path)
    with wave.open(str(wav_path), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


async def build_voice_track():
    print(f"🎙️ 正在透過微軟 Edge 語音 [{VOICE_NAME}] 合成 12 段旁白...")
    total_samples = int(TOTAL_DURATION_SEC * SAMPLE_RATE)
    canvas = array("h", [0] * total_samples)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for idx, (start_sec, max_sec, rate, pitch, text) in enumerate(SEGMENTS, start=1):
            mp3_path = tmp / f"seg_{idx:02d}.mp3"
            wav_path = tmp / f"seg_{idx:02d}.wav"

            comm = edge_tts.Communicate(text=text, voice=VOICE_NAME, rate=rate, pitch=pitch)
            await comm.save(str(mp3_path))

            dur = mp3_to_fitted_wav(mp3_path, wav_path, max_sec - 0.15)

            with wave.open(str(wav_path), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
                seg_samples = array("h")
                seg_samples.frombytes(raw)

            start_idx = int(start_sec * SAMPLE_RATE)
            end_idx = min(total_samples, start_idx + len(seg_samples))
            for i in range(end_idx - start_idx):
                mixed = canvas[start_idx + i] + seg_samples[i]
                canvas[start_idx + i] = max(-32768, min(32767, mixed))

            print(f"   ✅ [{idx:02d}/12] 進點 {start_sec:05.1f}s | 長度 {dur:.2f}s / 上限 {max_sec:.1f}s | {text[:18]}...")

    with wave.open(VOICE_OUT, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(canvas.tobytes())
    print(f"💾 已產出 90 秒精準對時旁白檔：{VOICE_OUT}\n")


def merge_final_video():
    print("🎬 正在執行三軌融合（自動配樂閃避 Ducking）...")
    filter_complex = (
        f"[1:a]volume={BGM_BASE_VOLUME}[bgm];"
        f"[2:a]volume={VOICE_VOLUME},asplit=2[vo_main][vo_sc];"
        f"[bgm][vo_sc]sidechaincompress=threshold=0.025:ratio=4.5:attack=40:release=320[bgm_ducked];"
        f"[bgm_ducked][vo_main]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]"
    )

    cmd = [
        FFMPEG_EXE, "-y", "-hide_banner", "-loglevel", "warning",
        "-i", VIDEO_IN,
        "-i", BGM_IN,
        "-i", VOICE_OUT,
        "-filter_complex", filter_complex,
        "-map", "0:v:0",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-t", str(TOTAL_DURATION_SEC),
        FINAL_MP4,
    ]
    subprocess.run(cmd, check=True)
    size_mb = Path(FINAL_MP4).stat().st_size / (1024 * 1024)
    print(f"🎉 完成！正式版 90 秒有聲影片已輸出：{FINAL_MP4}（{size_mb:.2f} MB）")


if __name__ == "__main__":
    check_prerequisites()
    asyncio.run(build_voice_track())
    merge_final_video()
