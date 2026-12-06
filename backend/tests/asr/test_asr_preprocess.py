"""Audio decoding and validation (offline)."""

from __future__ import annotations

import io

import numpy as np
import pytest

from app.services.asr import ASRError, ErrorCode
from app.services.asr import preprocess
from app.services.asr.preprocess import PreparedAudio, has_sound, prepare_audio


@pytest.mark.parametrize("fmt", ["wav", "webm", "ogg", "mp4", "m4a", "mp3", "flac"])
def test_decodes_browser_and_recorder_formats(audio, fmt):
    data = audio.encode(audio.tone(3.0), fmt)
    prepared = prepare_audio(data)
    assert prepared.sample_rate == 16_000
    assert prepared.samples.dtype == np.float32
    assert prepared.samples.ndim == 1
    # AAC adds a few ms of encoder padding; everything else is exact.
    assert 2_950 <= prepared.duration_ms <= 3_150


def test_stereo_44k_is_converted_to_mono_16k():
    import av

    sr = 44_100
    t = np.arange(sr * 2) / sr
    left = 0.3 * np.sin(2 * np.pi * 440 * t)
    stereo = np.stack([left, left]).astype(np.float32)
    pcm = (stereo * 32767).astype(np.int16)
    buf = io.BytesIO()
    out = av.open(buf, mode="w", format="wav")
    stream = out.add_stream("pcm_s16le", rate=sr, layout="stereo")
    frame = av.AudioFrame.from_ndarray(pcm.T.reshape(1, -1), format="s16", layout="stereo")
    frame.sample_rate = sr
    for p in stream.encode(frame):
        out.mux(p)
    for p in stream.encode(None):
        out.mux(p)
    out.close()

    prepared = prepare_audio(buf.getvalue())
    assert prepared.sample_rate == 16_000
    assert abs(prepared.duration_ms - 2_000) <= 20


def test_accepts_path_and_file_object(tmp_path, audio):
    data = audio.encode(audio.tone(2.0), "wav")
    path = tmp_path / "chunk.wav"
    path.write_bytes(data)
    assert prepare_audio(path).duration_ms == 2_000
    assert prepare_audio(str(path)).duration_ms == 2_000
    with open(path, "rb") as fh:
        assert prepare_audio(fh).duration_ms == 2_000


def test_prepared_audio_is_passed_through(audio):
    prepared = PreparedAudio(audio.tone(1.0))
    assert prepare_audio(prepared) is prepared


@pytest.mark.parametrize("value", [b"", bytearray(), io.BytesIO(b"")])
def test_empty_input(value):
    with pytest.raises(ASRError) as exc:
        prepare_audio(value)
    assert exc.value.code == ErrorCode.EMPTY_AUDIO


def test_zero_samples_is_empty():
    with pytest.raises(ASRError) as exc:
        prepare_audio(PreparedAudio(np.zeros(0, dtype=np.float32)))
    assert exc.value.code == ErrorCode.EMPTY_AUDIO


def test_missing_file(tmp_path):
    with pytest.raises(ASRError) as exc:
        prepare_audio(tmp_path / "nope.webm")
    assert exc.value.code == ErrorCode.INVALID_AUDIO


def test_garbage_bytes_are_invalid():
    with pytest.raises(ASRError) as exc:
        prepare_audio(b"this is not audio at all" * 100)
    assert exc.value.code == ErrorCode.INVALID_AUDIO


def test_text_mode_file_is_rejected(tmp_path):
    path = tmp_path / "x.txt"
    path.write_text("hello")
    with open(path, "r") as fh:
        with pytest.raises(ASRError) as exc:
            prepare_audio(fh)
    assert exc.value.code == ErrorCode.INVALID_AUDIO


def test_unsupported_input_type():
    with pytest.raises(ASRError) as exc:
        prepare_audio(12345)
    assert exc.value.code == ErrorCode.INVALID_AUDIO


def test_too_large(monkeypatch, audio):
    monkeypatch.setattr(preprocess, "MAX_INPUT_BYTES", 1_000)
    with pytest.raises(ASRError) as exc:
        prepare_audio(audio.encode(audio.tone(1.0), "wav"))
    assert exc.value.code == ErrorCode.INVALID_AUDIO
    assert "limit" in exc.value.message


def test_headerless_webm_chunk_is_invalid_with_hint(audio):
    """What a MediaRecorder timeslice blob after the first one looks like:
    WebM data without the header. It must fail clearly, not silently."""
    data = audio.encode(audio.tone(6.0), "webm")
    tail = data[len(data) // 2 :]
    with pytest.raises(ASRError) as exc:
        prepare_audio(tail)
    assert exc.value.code == ErrorCode.INVALID_AUDIO
    assert "MediaRecorder" in exc.value.message


def test_silence_is_no_speech(audio):
    with pytest.raises(ASRError) as exc:
        prepare_audio(audio.encode(audio.silence(3.0), "wav"))
    assert exc.value.code == ErrorCode.NO_SPEECH


def test_very_quiet_noise_is_no_speech(audio):
    rng = np.random.default_rng(0)
    noise = (rng.standard_normal(16_000 * 3) * 10 ** (-65 / 20)).astype(np.float32)  # about -65 dBFS
    with pytest.raises(ASRError) as exc:
        prepare_audio(audio.encode(noise, "wav"))
    assert exc.value.code == ErrorCode.NO_SPEECH


def test_short_click_is_no_speech(audio):
    samples = np.concatenate([audio.silence(1.0), audio.tone(0.1), audio.silence(1.0)])
    assert not has_sound(samples)


def test_quiet_speech_level_still_passes(audio):
    # about -35 dBFS RMS: quiet, but clearly audible speech level
    assert has_sound(audio.tone(1.0, amp=0.025))


def test_silence_check_can_be_skipped(audio):
    prepared = prepare_audio(audio.encode(audio.silence(1.0), "wav"), check_silence=False)
    assert prepared.duration_ms == 1_000


def test_wav_roundtrip_and_slice(audio):
    prepared = PreparedAudio(audio.tone(5.0))
    wav = prepared.to_wav_bytes()
    assert wav[:4] == b"RIFF"
    again = prepare_audio(wav)
    assert again.duration_ms == 5_000
    part = prepared.slice_ms(1_000, 3_500)
    assert part.duration_ms == 2_500
