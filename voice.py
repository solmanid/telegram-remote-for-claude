"""Local speech-to-text (Whisper) and text-to-speech (Piper). Audio stays on this computer.

Runs as a separate process for each message, so the model's memory is released
afterwards.  Usage:  voice.py --download | voice.py AUDIO_FILE
        voice.py --speak OUTPUT.ogg   (text on stdin)
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

CONF = dotenv_values(Path(__file__).with_name(".env"))
MODEL = CONF.get("VOICE_MODEL") or "large-v3-turbo"
LANGUAGE = CONF.get("VOICE_LANGUAGE") or "auto"  # auto: Persian or English, per message
MODELS = Path(os.environ.get("CLAUDE_TG_DATA", "~/.claude-tg")).expanduser() / "models"
FOLDER = MODELS / MODEL.replace("/", "--")
DETECTOR = "tiny"  # telling two languages apart does not need the slow model
# Nudges spelling of the English terms that programmers mix into Persian.
HINT = "سلام، لطفاً این پروژه را بررسی کن. فایل README، کد Python، گیت، commit، سرور، API، تست و باگ."


SPEAKERS = {
    "fa": ("fa_IR", CONF.get("VOICE_SPEAKER") or "magnoliasis"),
    "en": ("en_US", CONF.get("VOICE_SPEAKER_EN") or "lessac"),
}
PERSIAN = re.compile(r"[\u0600-\u06ff]")


def installed() -> bool:
    return (FOLDER / "ready").exists()


def use_proxy():
    if proxy := CONF.get("CLAUDE_HTTP_PROXY"):
        os.environ.update(HTTPS_PROXY=proxy, HTTP_PROXY=proxy)


def speaker_file(language: str) -> Path:
    region, name = SPEAKERS[language]
    return MODELS / f"{region}-{name}-medium.onnx"


def download_speaker(language: str):
    use_proxy()
    region, name = SPEAKERS[language]
    file = speaker_file(language)
    url = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{language}/{region}/{name}/medium/{file.name}"
    MODELS.mkdir(parents=True, exist_ok=True)
    for suffix in (".json", ""):  # the model goes last, so its presence means "complete"
        target = Path(f"{file}{suffix}")
        if not target.exists():
            partial = target.with_name(target.name + ".part")
            urllib.request.urlretrieve(url + suffix, partial)
            partial.replace(target)


def speak(text: str, output: str):
    """Write text as an Ogg/Opus file, the format Telegram shows as a voice message."""
    import av
    import numpy as np
    from piper_tts import PiperVoice

    language = "fa" if PERSIAN.search(text) else "en"
    if not speaker_file(language).exists():
        download_speaker(language)
    speaker = PiperVoice.load(str(speaker_file(language)))
    with av.open(output, "w", format="ogg") as file:
        stream = file.add_stream("libopus", rate=48000)
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for chunk in speaker.synthesize(text):
            pause = np.zeros(chunk.sample_rate // 4, dtype=np.int16)
            samples = np.concatenate([chunk.audio_int16_array, pause]).reshape(1, -1)
            frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
            frame.sample_rate = chunk.sample_rate
            for part in resampler.resample(frame):
                file.mux(stream.encode(part))
        for part in resampler.resample(None):
            file.mux(stream.encode(part))
        file.mux(stream.encode(None))


def download():
    from faster_whisper import download_model

    use_proxy()
    FOLDER.mkdir(parents=True, exist_ok=True)
    download_model(MODEL, output_dir=str(FOLDER))
    (FOLDER / "ready").touch()


def detect(path: str) -> str:
    """Persian or English, whichever the small model finds more likely."""
    from faster_whisper import WhisperModel, decode_audio, download_model

    folder = MODELS / DETECTOR
    if not (folder / "ready").exists():
        use_proxy()
        folder.mkdir(parents=True, exist_ok=True)
        download_model(DETECTOR, output_dir=str(folder))
        (folder / "ready").touch()
    model = WhisperModel(str(folder), device="cpu", compute_type="int8")
    _, _, scores = model.detect_language(decode_audio(path), vad_filter=True)  # type: ignore[arg-type]
    odds = dict(scores)
    return "en" if odds.get("en", 0) > odds.get("fa", 0) else "fa"


def transcribe(path: str) -> str:
    from faster_whisper import WhisperModel

    language = detect(path) if LANGUAGE == "auto" else LANGUAGE
    model = WhisperModel(str(FOLDER), device="cpu", compute_type="int8",
                         cpu_threads=min(os.cpu_count() or 4, 8))
    segments, _ = model.transcribe(
        path, language=language,
        beam_size=1, vad_filter=True, initial_prompt=HINT if language == "fa" else None, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip()


if __name__ == "__main__":
    if sys.argv[1:] == ["--download"]:
        if not installed():
            download()
        for code in SPEAKERS:
            download_speaker(code)
    elif sys.argv[1:2] == ["--speak"]:
        speak(sys.stdin.read(), sys.argv[2])
    else:
        if not installed():
            download()
        print(json.dumps({"text": transcribe(sys.argv[1])}, ensure_ascii=False))
