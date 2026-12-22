import logging
import subprocess
from pathlib import Path

from infra.config import Config
from infra.media import speech

from .files import save, writing
from .storyboard import Inputs, Shot, Storyboard


def ffmpeg(*args):
    from imageio_ffmpeg import get_ffmpeg_exe

    result = subprocess.run(
        [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y", *args],
        capture_output=True, text=True, timeout=300,
    )
    if result.returncode:
        raise RuntimeError(f"FFmpeg 处理失败：{result.stderr.strip()}")


def extract(source: Path, target: Path):
    with writing(target) as temporary:
        ffmpeg("-i", source, "-map", "0:a:0", "-vn", "-c:a", "pcm_s16le", temporary)


def mux(video: Path, track: Path, target: Path, duration: int):
    with writing(target) as temporary:
        ffmpeg("-i", video, "-i", track, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
               "-c:a", "aac", "-af", f"apad=pad_dur={duration}", "-shortest", "-movflags", "+faststart", temporary)


def export_track(shot: Shot, inputs: Inputs, config: Config, video: Path, track: Path) -> bool:
    if shot.audio:
        logging.info("转换输入音频：%s", track.name)
        extract(inputs.audio[shot.audio], track)
        return True
    has_speech = config.audio.model and shot.narration
    if video.is_file() and (config.video.generate_audio or not has_speech):
        try:
            extract(video, track)
            logging.info("提取原声：%s", track.name)
            return True
        except RuntimeError as error:
            if "matches no streams" not in str(error):
                raise
    if not has_speech:
        return False
    logging.info("合成语音：%s", track.name)
    save(track, speech(config.audio, shot.narration))
    return True


def audio(root: Path, board: Storyboard, inputs: Inputs, config: Config, force: bool):
    missing = []
    ready = []
    for number, shot in enumerate(board.shots, 1):
        video = root / "video" / f"{number:03}.mp4"
        track = root / "audio" / f"{number:03}.wav"
        if track.is_file() and not force:
            logging.info("复用音频：%s", track.name)
        elif not export_track(shot, inputs, config, video, track):
            missing.append(video.stem)
            continue
        if config.audio.mux and video.is_file():
            ready.append((video, track, shot.duration))

    for video, track, duration in ready:
        final = video.parent / "muxed" / video.name
        latest = max(track.stat().st_mtime_ns, video.stat().st_mtime_ns)
        if final.is_file() and not force and final.stat().st_mtime_ns >= latest:
            continue
        logging.info("合成视频：%s", final.relative_to(root))
        mux(video, track, final, duration)
    return missing
