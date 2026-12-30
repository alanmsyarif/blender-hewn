#!/usr/bin/env python3
"""
Blender Hewn — Broadcast Audio Pipeline (Three.js Launch Film · v2)
====================================================================
Generates mastered, EBU R128-verified broadcast audio tracks + timing manifest:
  1. explainer/threejs_launch/out/audio_16x9.wav   (exact 72.000 s, 48 kHz stereo)
  2. explainer/threejs_launch/out/audio_9x16.wav   (exact 36.000 s, 48 kHz stereo)
  3. explainer/threejs_launch/out/audio_manifest.json

Aesthetic: Dark, tactile, architectural CG launch film (Polyfjord / Corridor / Apple keynote).
All tonal SFX are tuned to C major / A minor to sit cleanly in key with music_bed.mp3.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np

# ---------------------------------------------------------------------------
# Paths & Broadcast Constants
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
ASSETS_AUDIO_DIR = ROOT_DIR / "assets" / "audio"
OUT_DIR = ROOT_DIR / "out"
CACHE_DIR = OUT_DIR / "vo_cache"

SR = 48000
CHANNELS = 2
VOICE = "en-US-AndrewMultilingualNeural"

# Vocal broadcast EQ & compression chain (required spec)
VO_FILTER_CHAIN = (
    "highpass=f=85,"
    "equalizer=f=240:t=q:w=1.2:g=-2,"
    "equalizer=f=3200:t=q:w=1.5:g=2.5,"
    "acompressor=threshold=-18dB:ratio=3:attack=10:release=120"
)

# Master targets (two-pass loudnorm targeting -14 LUFS and strictly <= -1.0 dBTP)
TARGET_I = -14.0
TARGET_TP = -1.2  # 0.2 dB safety ceiling below -1.0 dBTP after 16-bit PCM quant
TARGET_LRA = 9.0


# ---------------------------------------------------------------------------
# Storyboard Beat Specs (exact timings from explainer/storyboard_v2/STORYBOARD.md)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BeatSpec:
    beat_id: str
    name: str
    start: float
    end: float
    text: str
    lead_in: float = 0.12
    tail_pad: float = 0.25
    prefer_rate: int = 0  # optional starting edge-tts rate%


BEATS_16X9: list[BeatSpec] = [
    BeatSpec(
        "B01", "Scroll-Stop Hook", 0.0, 2.0,
        "Looks like twenty million triangles, right?",
        lead_in=0.06, tail_pad=0.22,
    ),
    BeatSpec(
        "B02", "Instant Wireframe Shock", 2.0, 5.5,
        "Nope. One smooth tube—with a texture you already have.",
        lead_in=0.16, tail_pad=0.26,
    ),
    BeatSpec(
        "B03", "Caught at the Edge", 5.5, 10.5,
        "Fake 3D textures look deep from the front… until you check the edge. Dead smooth.",
        lead_in=0.14, tail_pad=0.28,
    ),
    BeatSpec(
        "B04", "Real Geometry Cost", 10.5, 15.0,
        "Real geometry fixes the edge—at twenty million triangles that crush your PC.",
        lead_in=0.06, tail_pad=0.20,
    ),
    BeatSpec(
        "B05", "Live 3D Slice + Height Map", 15.0, 19.5,
        "Slice it open. Your height map carves inward—white is high, black is deep.",
        lead_in=0.14, tail_pad=0.20,
    ),
    BeatSpec(
        "B06", "Why Usual Shaders Fail", 19.5, 24.0,
        "Usual shaders stop at the smooth shell—painting empty air solid at the edge.",
        lead_in=0.08, tail_pad=0.20,
    ),
    BeatSpec(
        "B07", "The Aha Flip: Slips Past", 24.0, 29.5,
        "Hewn knows the surface curves. When a sight-line misses the rock, it slips past.",
        lead_in=0.14, tail_pad=0.32,
    ),
    BeatSpec(
        "B08", "See-Through to Live 3D", 29.5, 33.5,
        "Those empty pixels turn see-through—letting the background shine right through.",
        lead_in=0.06, tail_pad=0.20,
    ),
    BeatSpec(
        "B09", "Real Blender 5 Proof Wipe", 33.5, 39.5,
        "Next to twenty million real triangles in Blender Cycles—same camera, same light. Spot the tube.",
        lead_in=0.18, tail_pad=0.30,
    ),
    BeatSpec(
        "B10", "2-Tri Floor: Contact & Blend", 39.5, 49.0,
        "Objects on fake floors usually float on a straight seam. Hewn sinks them between the stones, blends grit up their slopes—on a two-triangle floor.",
        lead_in=0.16, tail_pad=0.34,
    ),
    BeatSpec(
        "B11", "Sharp 90° Corners & Any PBR", 49.0, 55.5,
        "Curved columns, sharp ninety-degree corners, stone, bark, or brick—any PBR texture you already own.",
        lead_in=0.15, tail_pad=0.30,
    ),
    BeatSpec(
        "B12", "Honest Catch (Trust Beat)", 55.5, 59.5,
        "Honest catch: carves inward only, and no rigged meshes yet.",
        lead_in=0.18, tail_pad=0.32,
    ),
    BeatSpec(
        "B13", "1-Click Blender 5 Workflow", 59.5, 66.5,
        "Click your colour texture, open the Hewn tab, and hit Generate. EEVEE and Cycles, Blender five and up.",
        lead_in=0.18, tail_pad=0.32,
    ),
    BeatSpec(
        "B14", "Climax Orbit & Free CTA", 66.5, 72.0,
        "Hewn is free, open source, and ready to try in Blender—link below.",
        lead_in=0.22, tail_pad=0.80,
    ),
]

BEATS_9X16: list[BeatSpec] = [
    BeatSpec(
        "S01", "Hook (B01)", 0.0, 1.8,
        "Twenty million triangles, right?",
        lead_in=0.05, tail_pad=0.22,
    ),
    BeatSpec(
        "S02", "Wireframe Shock (B02)", 1.8, 4.8,
        "Nope. One smooth tube—with your own texture.",
        lead_in=0.14, tail_pad=0.26,
    ),
    BeatSpec(
        "S03", "Caught at the Edge (B03)", 4.8, 9.3,
        "Fake 3D looks deep from the front… until the edge goes dead smooth.",
        lead_in=0.12, tail_pad=0.26,
    ),
    BeatSpec(
        "S04", "Vertical Cutaway (B05-B08)", 9.3, 17.3,
        "Usual shaders paint empty air at the edge. Hewn knows the surface curves—so missed rays slip past and turn see-through.",
        lead_in=0.15, tail_pad=0.30,
    ),
    BeatSpec(
        "S05", "Blender 5 Cycles Proof (B09)", 17.3, 22.3,
        "Next to twenty million real triangles in Blender Cycles. Spot the tube.",
        lead_in=0.16, tail_pad=0.28,
    ),
    BeatSpec(
        "S06", "2-Tri Contact & Blend (B10)", 22.3, 30.3,
        "Objects usually float on a flat seam. Hewn sinks them between the stones, blends grit up their slopes—on just two triangles.",
        lead_in=0.14, tail_pad=0.30,
    ),
    BeatSpec(
        "S07", "1-Click Blender 5 (B13)", 30.3, 33.8,
        "Click your texture, hit Generate—done in Blender five.",
        lead_in=0.12, tail_pad=0.26,
    ),
    BeatSpec(
        "S08", "Free CTA + Loop (B14)", 33.8, 36.0,
        "Hewn is free—link in bio.",
        lead_in=0.10, tail_pad=0.36,
    ),
]


# ---------------------------------------------------------------------------
# Audio I/O & DSP Utilities (Pure NumPy + FFmpeg)
# ---------------------------------------------------------------------------
def db_to_lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def lin_to_db(lin: float) -> float:
    return float(20.0 * math.log10(max(lin, 1e-12)))


def load_audio_ffmpeg(path: Path, sr: int = SR, channels: int = 2, af: str | None = None) -> np.ndarray:
    """Decode any audio file via ffmpeg into float32 array of shape (N, channels) or (N,)."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if af:
        cmd += ["-af", af]
    cmd += ["-ar", str(sr), "-ac", str(channels), "-f", "f32le", "-"]
    raw = subprocess.check_output(cmd)
    arr = np.frombuffer(raw, dtype=np.float32).copy()
    if channels > 1:
        return arr.reshape(-1, channels)
    return arr


def write_wav_float32_as_s16(path: Path, stereo: np.ndarray, sr: int = SR) -> None:
    """Write float32 stereo array (-1..1) to 16-bit PCM WAV with gentle TPDF dither."""
    rng = np.random.default_rng(42)
    clipped = np.clip(stereo, -1.0, 1.0)
    # 1-LSB TPDF dither for clean 16-bit export
    dither = (rng.uniform(-0.5, 0.5, clipped.shape) + rng.uniform(-0.5, 0.5, clipped.shape)) / 32768.0
    pcm = np.clip(np.round((clipped + dither) * 32767.0), -32768, 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def write_wav_float32_via_ffmpeg(path: Path, stereo: np.ndarray, sr: int = SR) -> None:
    """Write lossless 32-bit float WAV temporary file for ffmpeg two-pass mastering."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.ascontiguousarray(stereo, dtype=np.float32).tobytes()
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
        "-c:a", "pcm_f32le", str(path),
    ]
    subprocess.run(cmd, input=data, check=True)


def fft_filter(x: np.ndarray, sr: int, low_hz: float | None = None, high_hz: float | None = None, order: int = 4) -> np.ndarray:
    """Zero-phase Butterworth-magnitude frequency-domain filter (works on 1D or 2D (N, C))."""
    is_1d = x.ndim == 1
    arr = x[:, None] if is_1d else x
    n = arr.shape[0]
    nfft = 1 << (n - 1).bit_length()
    if nfft < 1024:
        nfft = 1024
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    mag = np.ones_like(freqs, dtype=np.float64)
    if low_hz is not None and low_hz > 0:
        with np.errstate(divide="ignore"):
            ratio = np.where(freqs > 0, low_hz / np.maximum(freqs, 1e-9), 1e9)
        mag *= 1.0 / np.sqrt(1.0 + np.minimum(ratio, 1e4) ** (2 * order))
        mag[0] = 0.0
    if high_hz is not None and high_hz > 0:
        ratio = freqs / high_hz
        mag *= 1.0 / np.sqrt(1.0 + np.minimum(ratio, 1e4) ** (2 * order))
    spec = np.fft.rfft(arr, n=nfft, axis=0) * mag[:, None]
    out = np.fft.irfft(spec, n=nfft, axis=0)[:n].astype(np.float32)
    return out[:, 0] if is_1d else out


def make_pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """Generate clean normalized 1/f pink noise via FFT spectral shaping."""
    white = rng.standard_normal(n).astype(np.float64)
    nfft = 1 << (n - 1).bit_length()
    spec = np.fft.rfft(white, n=nfft)
    freqs = np.fft.rfftfreq(nfft, 1.0 / SR)
    scale = 1.0 / np.sqrt(np.maximum(freqs, 15.0))
    scale[0] = 0.0
    pink = np.fft.irfft(spec * scale, n=nfft)[:n]
    pink /= np.max(np.abs(pink)) + 1e-12
    return pink.astype(np.float32)


def pan_stereo(mono: np.ndarray, pan: float | np.ndarray) -> np.ndarray:
    """Equal-power stereo panning; pan in [-1.0 (L), +1.0 (R)]."""
    angle = (np.clip(pan, -1.0, 1.0) + 1.0) * (math.pi / 4.0)
    left = mono * np.cos(angle)
    right = mono * np.sin(angle)
    return np.stack([left, right], axis=-1).astype(np.float32)


def apply_fade(buf: np.ndarray, fade_in_s: float = 0.005, fade_out_s: float = 0.010, sr: int = SR) -> np.ndarray:
    """Apply smooth raised-cosine edge fades to avoid any clicks."""
    out = buf.copy()
    n = out.shape[0]
    fi = min(int(round(fade_in_s * sr)), n // 2)
    fo = min(int(round(fade_out_s * sr)), n // 2)
    if fi > 0:
        w = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, fi, dtype=np.float32)))
        out[:fi] *= w[:, None] if out.ndim == 2 else w
    if fo > 0:
        w = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fo, dtype=np.float32)))
        out[-fo:] *= w[:, None] if out.ndim == 2 else w
    return out


def mix_into(bus: np.ndarray, clip: np.ndarray, start_s: float, gain_db: float = 0.0, sr: int = SR) -> None:
    """Add stereo clip into stereo bus at start_s seconds with gain_db."""
    idx = int(round(start_s * sr))
    n = clip.shape[0]
    g = db_to_lin(gain_db)
    src_start = 0
    if idx < 0:
        src_start = -idx
        idx = 0
    end = min(bus.shape[0], idx + (n - src_start))
    if end <= idx:
        return
    seg = clip[src_start : src_start + (end - idx)]
    if seg.ndim == 1:
        seg = np.stack([seg, seg], axis=-1)
    bus[idx:end] += seg * g


def trim_vo_rms(x: np.ndarray, sr: int = SR, thresh_db: float = -42.0, pad_ms: float = 30.0) -> np.ndarray:
    """Trim leading/trailing silence using 10 ms sliding RMS envelope, preserving ~30 ms natural attack/decay."""
    win = int(round(sr * 0.010))
    n = len(x)
    if n <= win:
        return x
    sq = x.astype(np.float64) ** 2
    cs = np.cumsum(np.insert(sq, 0, 0.0))
    rms = np.sqrt(np.maximum(0.0, (cs[win:] - cs[:-win]) / win))
    peak = float(np.max(rms))
    if peak < 1e-8:
        return x
    thr = peak * db_to_lin(thresh_db)
    active = np.where(rms >= thr)[0]
    if len(active) == 0:
        return x
    pad = int(round(sr * pad_ms / 1000.0))
    s0 = max(0, int(active[0]) - pad)
    s1 = min(n, int(active[-1]) + win + pad)
    trimmed = x[s0:s1].copy()
    return apply_fade(trimmed, fade_in_s=0.008, fade_out_s=0.015, sr=sr)


def tighten_internal_pauses(
    x: np.ndarray,
    sr: int = SR,
    thresh_db: float = -38.0,
    min_pause_s: float = 0.24,
    target_pause_s: float = 0.16,
) -> np.ndarray:
    """
    Dialogue-editor pause tightening: compresses overly long TTS dead-air punctuation pauses
    (> min_pause_s) down to a crisp natural breath (target_pause_s) using smooth 20 ms cosine crossfades.
    Preserves every consonant decay and breath onset without speeding up syllables.
    """
    win = int(round(sr * 0.010))
    n = len(x)
    if n <= win * 4:
        return x
    sq = x.astype(np.float64) ** 2
    cs = np.cumsum(np.insert(sq, 0, 0.0))
    rms = np.sqrt(np.maximum(0.0, (cs[win:] - cs[:-win]) / win))
    peak = float(np.max(rms))
    if peak < 1e-8:
        return x
    silent = rms < (peak * db_to_lin(thresh_db))

    # Find contiguous silent spans inside the clip
    min_len = int(round(min_pause_s * sr))
    keep_len = int(round(target_pause_s * sr))
    xfade = int(round(0.020 * sr))

    padded = np.concatenate([[False], silent, [False]])
    changes = np.diff(padded.astype(np.int8))
    starts = np.where(changes == 1)[0]
    ends = np.where(changes == -1)[0]

    spans = []
    for s, e in zip(starts, ends):
        # Map RMS index back to sample span safely inside speech
        s_smp = int(s) + win // 2
        e_smp = int(e) + win // 2
        if s_smp > int(0.08 * sr) and e_smp < n - int(0.08 * sr) and (e_smp - s_smp) > min_len:
            spans.append((s_smp, e_smp))

    if not spans:
        return x

    chunks: list[np.ndarray] = []
    cursor = 0
    for s_smp, e_smp in spans:
        keep_head = keep_len // 2
        keep_tail = keep_len - keep_head
        cut_a = s_smp + keep_head
        cut_b = e_smp - keep_tail
        if cut_b <= cut_a + xfade or cut_a + xfade > n or cut_b + xfade > n:
            continue
        seg = x[cursor : cut_a + xfade].copy()
        chunks.append((seg, cut_b))
        cursor = cut_b

    if not chunks:
        return x

    # Reassemble with smooth 20 ms cosine crossfade across every tightened gap
    out = chunks[0][0]
    w_out = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, xfade, dtype=np.float32)))
    w_in = 1.0 - w_out

    for idx_c in range(len(chunks)):
        _, next_src = chunks[idx_c]
        if idx_c + 1 < len(chunks):
            nxt = chunks[idx_c + 1][0]
        else:
            nxt = x[next_src:].copy()
        if len(out) >= xfade and len(nxt) >= xfade:
            blended = out[-xfade:] * w_out + nxt[:xfade] * w_in
            out = np.concatenate([out[:-xfade], blended, nxt[xfade:]])
        else:
            out = np.concatenate([out, nxt])
    return out.astype(np.float32)


# ---------------------------------------------------------------------------
# Edge-TTS Synthesis with Caching, Concurrency, Retries, Broadcast EQ & Auto-Fit
# ---------------------------------------------------------------------------
TTS_SEM = asyncio.Semaphore(4)


async def synthesize_tts_cached(text: str, rate_pct: int, voice: str = VOICE) -> Path:
    """Synthesize a single line via edge-tts with persistent disk cache, concurrency cap, and retry backoff."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    rate_str = f"{rate_pct:+d}%"
    key = hashlib.sha256(f"{voice}|{rate_str}|{text}".encode("utf-8")).hexdigest()[:16]
    mp3_path = CACHE_DIR / f"{key}_r{rate_pct:+d}.mp3"
    if mp3_path.exists() and mp3_path.stat().st_size > 1024:
        return mp3_path

    last_err: Exception | None = None
    for attempt in range(1, 11):
        tmp_path = mp3_path.with_suffix(f".tmp.{os.getpid()}.{attempt}.mp3")
        try:
            async with TTS_SEM:
                comm = edge_tts.Communicate(text, voice, rate=rate_str)
                await comm.save(str(tmp_path))
            if tmp_path.exists() and tmp_path.stat().st_size > 1024:
                tmp_path.replace(mp3_path)
                return mp3_path
            raise RuntimeError("Empty TTS output")
        except Exception as exc:
            last_err = exc
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            wait = min(6.0, 0.8 * attempt)
            print(f"  [TTS retry {attempt}/10] rate={rate_str} err={type(exc).__name__}; waiting {wait:.1f}s...")
            await asyncio.sleep(wait)
    raise RuntimeError(f"Failed edge-tts synthesis after 10 retries for: {text!r}") from last_err


def decode_and_process_vo(
    mp3_path: Path,
    atempo: float = 1.0,
    tighten_pauses: bool = False,
    target_pause_s: float = 0.16,
) -> np.ndarray:
    """Apply broadcast EQ/compression (+ optional pause tightening / subtle pitch-preserving atempo) and trim RMS silence."""
    filters = [VO_FILTER_CHAIN]
    if abs(atempo - 1.0) > 1e-4:
        filters.append(f"atempo={atempo:.4f}")
    af = ",".join(filters)
    mono = load_audio_ffmpeg(mp3_path, sr=SR, channels=1, af=af)
    trimmed = trim_vo_rms(mono, sr=SR, thresh_db=-42.0, pad_ms=30.0)
    if tighten_pauses:
        trimmed = tighten_internal_pauses(
            trimmed, sr=SR, thresh_db=-38.0, min_pause_s=target_pause_s + 0.05, target_pause_s=target_pause_s
        )
        trimmed = trim_vo_rms(trimmed, sr=SR, thresh_db=-42.0, pad_ms=30.0)

    # Normalize per-beat active speech RMS to consistent -17.5 dBFS (clean broadcast dialogue consistency)
    sq = trimmed.astype(np.float64) ** 2
    win = int(SR * 0.020)
    if len(sq) > win:
        cs = np.cumsum(np.insert(sq, 0, 0.0))
        frm = np.sqrt(np.maximum(0.0, (cs[win:] - cs[:-win]) / win))
        active = frm[frm >= np.max(frm) * db_to_lin(-24.0)]
        active_rms = float(np.sqrt(np.mean(active ** 2))) if len(active) else float(np.sqrt(np.mean(sq)))
    else:
        active_rms = float(np.sqrt(np.mean(sq)))
    target_rms = db_to_lin(-17.5)
    if active_rms > 1e-6:
        gain = min(db_to_lin(8.0), max(db_to_lin(-8.0), target_rms / active_rms))
        trimmed = trimmed * gain
    # Gentle safety ceiling on VO clip at -2.5 dBFS so no raw syllable spikes clip pre-mix
    pk = float(np.max(np.abs(trimmed)))
    ceil = db_to_lin(-2.5)
    if pk > ceil:
        trimmed = trimmed * (ceil / pk)
    return trimmed.astype(np.float32)


async def prepare_beat_vo(beat: BeatSpec) -> tuple[np.ndarray, dict[str, Any]]:
    """Synthesize, trim, dialogue-edit, and fit a beat's VO strictly inside [start + lead_in, end - tail_pad]."""
    beat_dur = beat.end - beat.start
    # Strict requirement: never exceed beat_dur - 0.25s, and respect custom lead_in + tail_pad
    max_dur = min(beat_dur - 0.25, beat_dur - beat.lead_in - beat.tail_pad)
    if max_dur <= 0.4:
        max_dur = beat_dur - 0.25

    # Baseline energetic broadcast keynote pace (+6% default unless overridden)
    base_rate = beat.prefer_rate if beat.prefer_rate != 0 else 6
    rate_pct = base_rate
    mp3_path = await synthesize_tts_cached(beat.text, rate_pct)
    vo = decode_and_process_vo(mp3_path, atempo=1.0, tighten_pauses=False)
    dur = len(vo) / SR
    base_dur = dur
    pauses_tightened = False
    used_atempo = 1.0

    # Step 1: First try tightening overly long internal dead-air pauses without speeding syllables!
    if dur > max_dur:
        vo_t = decode_and_process_vo(mp3_path, atempo=1.0, tighten_pauses=True, target_pause_s=0.17)
        if len(vo_t) / SR <= max_dur:
            vo = vo_t
            dur = len(vo) / SR
            pauses_tightened = True

    # Step 2: If still over max_dur, bump edge-tts --rate cleanly (up to +14%, never robotic)
    if dur > max_dur:
        est_ratio = (len(decode_and_process_vo(mp3_path, atempo=1.0, tighten_pauses=True, target_pause_s=0.16)) / SR) / max_dur
        target_rate = min(14, max(rate_pct + 4, int(math.ceil(base_rate + (est_ratio - 1.0) * 100.0))))
        candidates = [target_rate]
        if target_rate < 14:
            candidates.append(14)

        for cand in candidates:
            rate_pct = cand
            mp3_path = await synthesize_tts_cached(beat.text, rate_pct)
            vo = decode_and_process_vo(mp3_path, atempo=1.0, tighten_pauses=False)
            dur = len(vo) / SR
            pauses_tightened = False
            if dur <= max_dur:
                break
            vo_t = decode_and_process_vo(mp3_path, atempo=1.0, tighten_pauses=True, target_pause_s=0.16)
            if len(vo_t) / SR < dur:
                vo = vo_t
                dur = len(vo) / SR
                pauses_tightened = True
            if dur <= max_dur:
                break

    # Step 3: If still over max_dur even at +14% with tightened pauses, apply pitch-preserving ffmpeg atempo
    if dur > max_dur:
        used_atempo = min(1.25, (dur / max_dur) * 1.012)
        vo = decode_and_process_vo(mp3_path, atempo=used_atempo, tighten_pauses=True, target_pause_s=0.14)
        dur = len(vo) / SR
        pauses_tightened = True
        if dur > max_dur:
            used_atempo = min(1.28, used_atempo * (dur / max_dur) * 1.010)
            vo = decode_and_process_vo(mp3_path, atempo=used_atempo, tighten_pauses=True, target_pause_s=0.13)
            dur = len(vo) / SR

    # Place cleanly inside the beat window
    vo_start = beat.start + beat.lead_in
    vo_end = vo_start + dur
    latest_end = beat.end - beat.tail_pad
    if vo_end > latest_end:
        shift = vo_end - latest_end
        vo_start = max(beat.start + 0.04, vo_start - shift)
        vo_end = vo_start + dur

    assert vo_start >= beat.start, f"{beat.beat_id} VO starts before beat!"
    assert vo_end <= beat.end - 0.14, f"{beat.beat_id} VO crowds beat end ({vo_end:.3f} vs {beat.end:.3f})!"

    info = {
        "beat_id": beat.beat_id,
        "name": beat.name,
        "beat_start": round(beat.start, 3),
        "beat_end": round(beat.end, 3),
        "beat_duration": round(beat_dur, 3),
        "text": beat.text,
        "vo_start": round(vo_start, 3),
        "vo_end": round(vo_end, 3),
        "vo_duration": round(dur, 3),
        "tail_air": round(beat.end - vo_end, 3),
        "base_duration": round(base_dur, 3),
        "edge_tts_rate": f"{rate_pct:+d}%",
        "pauses_tightened": pauses_tightened,
        "atempo": round(used_atempo, 4),
    }
    return vo, info


# ---------------------------------------------------------------------------
# Procedural Stereo Cinema SFX Synthesizers (Tuned to C major / A minor)
# ---------------------------------------------------------------------------
class CinemaSFXBank:
    """Loads repo audio stems once and synthesizes tactile, keynote-grade stereo procedural SFX."""

    def __init__(self, seed: int = 2026) -> None:
        self.rng = np.random.default_rng(seed)
        self.stems: dict[str, np.ndarray] = {}
        for name in ("sfx_boom", "sfx_clock", "sfx_shimmer", "sfx_tick", "sfx_whoosh"):
            p = ASSETS_AUDIO_DIR / f"{name}.mp3"
            if p.exists():
                self.stems[name] = load_audio_ffmpeg(p, sr=SR, channels=2)

    def _fit_stem(self, name: str, dur_s: float) -> np.ndarray:
        n = int(round(dur_s * SR))
        if name not in self.stems:
            return np.zeros((n, 2), dtype=np.float32)
        src = self.stems[name]
        if len(src) >= n:
            return apply_fade(src[:n].copy(), 0.004, min(0.08, dur_s * 0.25))
        out = np.zeros((n, 2), dtype=np.float32)
        out[: len(src)] = src
        return apply_fade(out, 0.004, 0.04)

    def laser_sweep(
        self,
        duration: float = 1.25,
        direction: str = "down",
        pan_start: float = -0.35,
        pan_end: float = 0.35,
        sub_body: bool = True,
    ) -> np.ndarray:
        """Crystalline high-Q harmonic sweep + glassy shimmer (key of C: C/G/D/E harmonics)."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        u = t / max(duration, 1e-6)

        if direction == "down":
            # Scanline descending sweep (B02)
            f_base = 1567.98 * (523.25 / 1567.98) ** (u ** 0.82)  # G6 -> C5
            env = (1.0 - np.exp(-t / 0.018)) * np.exp(-t / (duration * 0.42))
        elif direction == "slice":
            # Crisp glass laser cut (B05)
            f_base = 783.99 * (2093.0 / 783.99) ** (1.0 - np.exp(-u * 4.5))  # G5 -> C7 fast zip
            env = (1.0 - np.exp(-t / 0.006)) * np.exp(-t / (duration * 0.32))
        else:
            # Upward luminous plinth wave (B11b, B14)
            f_base = 523.25 * (1567.98 / 523.25) ** (u ** 0.9)  # C5 -> G6
            env = np.sin(math.pi * np.clip(u, 0.0, 1.0)) ** 0.7 * np.exp(-t / (duration * 0.75))

        # Stereo detuned crystalline harmonic pair (fundamental + fifth + glassy octave)
        ph_l = 2.0 * math.pi * np.cumsum(f_base * 0.997) / SR
        ph_r = 2.0 * math.pi * np.cumsum(f_base * 1.003) / SR
        ph5_l = 2.0 * math.pi * np.cumsum(f_base * 1.500 * 0.9985) / SR
        ph5_r = 2.0 * math.pi * np.cumsum(f_base * 1.500 * 1.0015) / SR
        ph2 = 2.0 * math.pi * np.cumsum(f_base * 2.000) / SR

        harm_l = (0.48 * np.sin(ph_l) + 0.24 * np.sin(ph5_l) + 0.14 * np.sin(ph2)) * env
        harm_r = (0.48 * np.sin(ph_r) + 0.24 * np.sin(ph5_r) + 0.14 * np.sin(ph2)) * env
        tone = np.stack([harm_l, harm_r], axis=-1).astype(np.float32)

        # Quartz attack ping (micro-transient 18 ms)
        ping_env = np.exp(-t / 0.014) * (1.0 - np.exp(-t / 0.0015))
        ping_mono = (
            0.35 * np.sin(2.0 * math.pi * 3135.96 * t)  # G7
            + 0.22 * np.sin(2.0 * math.pi * 4186.01 * t)  # C8
        ) * ping_env
        ping = pan_stereo(ping_mono.astype(np.float32), pan_start)

        # Sweeping glassy air shimmer via dual-band crossfade over pink noise
        noise_l = make_pink_noise(n, self.rng)
        noise_r = make_pink_noise(n, self.rng)
        hi_air = np.stack(
            [fft_filter(noise_l, SR, 3200.0, 9500.0, order=3), fft_filter(noise_r, SR, 3200.0, 9500.0, order=3)],
            axis=-1,
        )
        mid_air = np.stack(
            [fft_filter(noise_l, SR, 1200.0, 3400.0, order=3), fft_filter(noise_r, SR, 1200.0, 3400.0, order=3)],
            axis=-1,
        )
        air_env = (np.sin(math.pi * np.clip(u, 0.0, 1.0)) ** 0.85).astype(np.float32)[:, None]
        air = (hi_air * (0.20 * (1.0 - u)[:, None] + 0.10) + mid_air * 0.18) * air_env

        # Blend subtle high-passed repo sfx_shimmer.mp3
        repo_shimmer = fft_filter(self._fit_stem("sfx_shimmer", duration), SR, low_hz=2600.0, high_hz=11000.0, order=2)
        out = tone * 0.48 + ping * 0.36 + air * 0.34 + repo_shimmer * 0.42

        # Pan sweep subtly across stereo field
        pan_curve = np.linspace(pan_start, pan_end, n, dtype=np.float32)
        angle = (pan_curve + 1.0) * (math.pi / 4.0)
        # Keep stereo width while steering balance gently
        out[:, 0] *= (0.65 + 0.50 * np.cos(angle))
        out[:, 1] *= (0.65 + 0.50 * np.sin(angle))

        # Optional subtle architectural sub-anchor for weight (C2 = 65.4 Hz)
        if sub_body:
            sub_f = 98.0 * (65.41 / 98.0) ** np.clip(t / 0.18, 0.0, 1.0)
            sub_ph = 2.0 * math.pi * np.cumsum(sub_f) / SR
            sub_env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.14)
            sub = (0.22 * np.sin(sub_ph) * sub_env).astype(np.float32)
            out[:, 0] += sub
            out[:, 1] += sub

        pk = float(np.max(np.abs(out))) + 1e-9
        out = out * (0.85 / pk)
        return apply_fade(out, 0.003, min(0.06, duration * 0.15))

    def tap_ray(self, pitch_mult: float = 1.0, pan: float = 0.0, velocity: float = 1.0) -> np.ndarray:
        """Crisp wooden/ceramic damped transient for B06 sight-lines hitting smooth shell."""
        dur = 0.13
        n = int(round(dur * SR))
        t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)

        # Inharmonic dense ceramic/wood modal resonances
        modes = [
            (215.0 * pitch_mult, 0.024, 0.30),  # muted wooden knock body
            (790.0 * pitch_mult, 0.017, 0.45),  # primary ceramic resonance
            (1540.0 * pitch_mult, 0.010, 0.32),  # upper ceramic mode
            (2860.0 * pitch_mult, 0.0055, 0.18),  # tactile edge click
            (4350.0 * pitch_mult, 0.0030, 0.09),  # crisp attack sheen
        ]
        sig = np.zeros(n, dtype=np.float64)
        for freq, tau, amp in modes:
            # Tiny initial pitch drop simulates mallet/ray impact
            f_inst = freq * (1.0 + 0.06 * np.exp(-t / 0.0025))
            ph = 2.0 * math.pi * np.cumsum(f_inst) / SR
            sig += amp * np.sin(ph) * np.exp(-t / tau)

        # 4 ms bandpass wood-contact micro-burst
        burst = self.rng.standard_normal(n).astype(np.float32) * np.exp(-t / 0.0022).astype(np.float32)
        burst = fft_filter(burst, SR, low_hz=900.0, high_hz=4800.0, order=2)
        mono = (sig.astype(np.float32) * 0.78 + burst * 0.35) * (1.0 - np.exp(-t / 0.0007)).astype(np.float32)
        pk = float(np.max(np.abs(mono))) + 1e-9
        mono = mono * (0.85 * velocity / pk)
        out = pan_stereo(mono, pan)
        return apply_fade(out, 0.0008, 0.020)

    def slip_whoosh(
        self,
        duration: float = 0.85,
        pan_start: float = -0.78,
        pan_end: float = 0.78,
        brightness: float = 1.0,
    ) -> np.ndarray:
        """Airy stereo left-to-right harmonic whoosh for sight-lines escaping past curved rock."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        u = t / max(duration, 1e-6)

        # 3-band dynamic crossfade simulating smooth bandpass sweep 450 -> 2600 -> 1100 Hz
        base_n = make_pink_noise(n, self.rng)
        b_lo = fft_filter(base_n, SR, 300.0, 950.0 * brightness, order=3)
        b_mid = fft_filter(base_n, SR, 900.0, 2600.0 * brightness, order=3)
        b_hi = fft_filter(base_n, SR, 2400.0, 6200.0 * brightness, order=3)

        w_lo = np.exp(-((u - 0.24) / 0.22) ** 2)
        w_mid = np.exp(-((u - 0.50) / 0.24) ** 2)
        w_hi = np.exp(-((u - 0.62) / 0.20) ** 2)
        air_mono = (b_lo * w_lo + b_mid * 1.25 * w_mid + b_hi * 0.95 * w_hi).astype(np.float32)

        # Smooth Gaussian-like bell envelope
        bell = (np.sin(math.pi * np.clip(u, 0.0, 1.0)) ** 1.35).astype(np.float32)
        air_mono *= bell

        # Delicate harmonic shimmer (Csus2: C5 + G5 + D6)
        harm_env = (np.exp(-((u - 0.52) / 0.22) ** 2) * bell).astype(np.float64)
        # Subtle upward Doppler glide
        glide = 1.0 + 0.04 * np.sin(math.pi * (u - 0.15))
        harm = np.zeros(n, dtype=np.float64)
        for freq, amp in ((523.25, 0.11), (783.99, 0.14), (1174.66, 0.10), (1567.98, 0.06)):
            ph = 2.0 * math.pi * np.cumsum(freq * glide) / SR
            harm += amp * np.sin(ph) * harm_env

        combined = air_mono * 0.85 + harm.astype(np.float32) * 0.55
        pan_curve = np.linspace(pan_start, pan_end, n, dtype=np.float32)
        stereo = pan_stereo(combined, pan_curve)

        # Add subtle 0.45 ms stereo decorrelation for spacious air
        shift = int(round(0.00045 * SR))
        stereo[shift:, 1] = 0.72 * stereo[shift:, 1] + 0.28 * stereo[:-shift, 0]

        # Tasteful touch of high-passed repo sfx_whoosh.mp3
        repo_w = fft_filter(self._fit_stem("sfx_whoosh", duration), SR, low_hz=280.0, high_hz=6500.0, order=2)
        out = stereo * 0.82 + repo_w * 0.26
        pk = float(np.max(np.abs(out))) + 1e-9
        out = out * (0.82 / pk)
        return apply_fade(out, 0.015, 0.05)

    def gravel_settle(self, duration: float = 1.25, fine_creep: bool = False) -> np.ndarray:
        """Granular filtered pink-noise crunch for wet river pebbles settling under a boulder."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        out = np.zeros((n, 2), dtype=np.float32)

        if not fine_creep:
            # Heavy boulder weight-contact sub-stone thud (72 -> 40 Hz)
            f_thud = 40.0 + 34.0 * np.exp(-t / 0.045)
            ph_thud = 2.0 * math.pi * np.cumsum(f_thud) / SR
            thud_env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.16)
            thud = (0.42 * np.sin(ph_thud) * thud_env).astype(np.float32)
            out[:, 0] += thud
            out[:, 1] += thud

            # Low-mid damp stone friction bed
            bed_l = fft_filter(make_pink_noise(n, self.rng), SR, 240.0, 920.0, order=3)
            bed_r = fft_filter(make_pink_noise(n, self.rng), SR, 240.0, 920.0, order=3)
            bed_env = ((1.0 - np.exp(-t / 0.04)) * np.exp(-t / 0.42)).astype(np.float32)
            out[:, 0] += bed_l * bed_env * 0.26
            out[:, 1] += bed_r * bed_env * 0.26

            num_grains = 62
        else:
            # Fine damp grit creeping gently up boulder slopes (B10c Blend into floor)
            num_grains = 44

        # Generate overlapping individual stone/pebble micro-grains
        for k in range(num_grains):
            # Dense cluster early, sparser tail as pebbles come to rest
            if not fine_creep:
                pos_s = float(self.rng.beta(1.35, 3.2) * (duration * 0.88)) + 0.02
                g_dur = float(self.rng.uniform(0.012, 0.036))
                fc = float(self.rng.uniform(750.0, 3600.0))
                amp = float(self.rng.uniform(0.25, 0.85)) * math.exp(-pos_s / (duration * 0.65))
            else:
                pos_s = float(self.rng.uniform(0.03, duration * 0.85))
                g_dur = float(self.rng.uniform(0.008, 0.022))
                fc = float(self.rng.uniform(1600.0, 5600.0))
                amp = float(self.rng.uniform(0.18, 0.55)) * math.sin(math.pi * pos_s / duration)

            gn = max(64, int(round(g_dur * SR)))
            raw_g = make_pink_noise(gn, self.rng)
            # Narrow stone resonance band
            bw = fc * 0.35
            grain = fft_filter(raw_g, SR, max(200.0, fc - bw), min(11000.0, fc + bw), order=2)
            # Add wet-pebble click transient on ~40% of grains
            if self.rng.random() < 0.42:
                gt = np.linspace(0.0, g_dur, gn, endpoint=False)
                click_f = float(self.rng.uniform(2800.0, 5800.0))
                grain += (0.28 * np.sin(2.0 * math.pi * click_f * gt) * np.exp(-gt / 0.0028)).astype(np.float32)

            win = np.hanning(gn).astype(np.float32)
            grain *= win * amp
            g_stereo = pan_stereo(grain, float(self.rng.uniform(-0.62, 0.62)))
            idx = int(round(pos_s * SR))
            end = min(n, idx + gn)
            if end > idx:
                out[idx:end] += g_stereo[: end - idx]

        pk = float(np.max(np.abs(out))) + 1e-9
        out = out * (0.86 / pk)
        return apply_fade(out, 0.004, 0.08)

    def shutter_lock(self, mode: str = "shutter", pan: float = 0.0) -> np.ndarray:
        """Crisp mechanical camera shutter lock (B09) or precision tactile UI mouse click (B13)."""
        if mode == "shutter":
            dur = 0.22
            n = int(round(dur * SR))
            t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)

            def mech_hit(t0: float, f_body: float, f_hi: float, amp: float) -> np.ndarray:
                dt = np.maximum(0.0, t - t0)
                mask = (t >= t0).astype(np.float64)
                body = np.sin(2.0 * math.pi * f_body * dt) * np.exp(-dt / 0.014)
                ring = np.sin(2.0 * math.pi * f_hi * dt) * np.exp(-dt / 0.0055)
                snap_n = self.rng.standard_normal(n).astype(np.float32) * (np.exp(-dt / 0.0032) * mask).astype(np.float32)
                snap_n = fft_filter(snap_n, SR, 1400.0, 8200.0, order=2)
                return ((0.42 * body + 0.30 * ring) * mask).astype(np.float32) * amp + snap_n * (0.65 * amp)

            # Two-stage Leica/cinema shutter: blade open (0 ms) + precision lock close (38 ms)
            mono = mech_hit(0.000, 320.0, 2150.0, 0.90) + mech_hit(0.038, 220.0, 1680.0, 1.00)
            stereo = pan_stereo(mono, pan)
            # Subtle touch of tight trimmed repo sfx_clock.mp3 for real metallic nuance
            clk = fft_filter(self._fit_stem("sfx_clock", dur), SR, 1200.0, 8000.0, order=2)
            clk_env = np.exp(-t / 0.040).astype(np.float32)[:, None]
            out = stereo * 0.85 + clk * clk_env * 0.25
        else:
            # Precision studio UI mouse click (microswitch press + subtle 40 ms release)
            dur = 0.11
            n = int(round(dur * SR))
            t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)

            def sw_click(t0: float, f1: float, f2: float, amp: float) -> np.ndarray:
                dt = np.maximum(0.0, t - t0)
                mask = (t >= t0).astype(np.float64)
                s = (
                    0.35 * np.sin(2.0 * math.pi * f1 * dt) * np.exp(-dt / 0.0035)
                    + 0.45 * np.sin(2.0 * math.pi * f2 * dt) * np.exp(-dt / 0.0018)
                    + 0.22 * np.sin(2.0 * math.pi * 460.0 * dt) * np.exp(-dt / 0.006)
                ) * mask
                imp = self.rng.standard_normal(n).astype(np.float32) * (np.exp(-dt / 0.0012) * mask).astype(np.float32)
                imp = fft_filter(imp, SR, 1800.0, 9500.0, order=2)
                return s.astype(np.float32) * amp + imp * (0.48 * amp)

            mono = sw_click(0.000, 2650.0, 5600.0, 1.00) + sw_click(0.042, 3150.0, 6200.0, 0.42)
            out = pan_stereo(mono, pan)

        pk = float(np.max(np.abs(out))) + 1e-9
        out = out * (0.85 / pk)
        return apply_fade(out, 0.0005, 0.015)

    def tri_chime(self, root_hz: float = 783.99, duration: float = 1.05, pan: float = 0.0) -> np.ndarray:
        """Minimal glassy architectural harmonic ping (default G5 = 784 Hz in key of C)."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        attack = 1.0 - np.exp(-t / 0.004)

        # Pure open fifth + crystalline octave with subtle stereo chorus width
        partials = [
            (1.000, 0.46, 0.42),   # root
            (1.498, 0.28, 0.32),   # pure fifth
            (2.000, 0.22, 0.24),   # octave
            (3.000, 0.09, 0.14),   # glass twelfth
            (4.000, 0.04, 0.08),   # crisp crystal sheen
        ]
        sig_l = np.zeros(n, dtype=np.float64)
        sig_r = np.zeros(n, dtype=np.float64)
        for mult, amp, tau in partials:
            f = root_hz * mult
            env = attack * np.exp(-t / tau)
            sig_l += amp * np.sin(2.0 * math.pi * (f * 0.9990) * t) * env
            sig_r += amp * np.sin(2.0 * math.pi * (f * 1.0010) * t) * env

        # Microscopic mallet glass tap at t=0
        tap = np.sin(2.0 * math.pi * (root_hz * 5.0) * t) * np.exp(-t / 0.005) * 0.10
        stereo = np.stack([sig_l + tap, sig_r + tap], axis=-1).astype(np.float32)

        # Slight gentle pan positioning
        angle = (pan + 1.0) * (math.pi / 4.0)
        stereo[:, 0] *= float(0.75 + 0.35 * math.cos(angle))
        stereo[:, 1] *= float(0.75 + 0.35 * math.sin(angle))

        pk = float(np.max(np.abs(stereo))) + 1e-9
        stereo = stereo * (0.82 / pk)
        return apply_fade(stereo, 0.002, 0.08)

    def sub_riser(self, duration: float = 1.65) -> np.ndarray:
        """Dark architectural sub-riser + subtle basalt stone air leading into a beat drop."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        u = t / max(duration, 1e-6)

        # Warm dark C1->C2->G2 tension rise
        f = 49.0 * (98.0 / 49.0) ** (u ** 1.6)
        ph = 2.0 * math.pi * np.cumsum(f) / SR
        env = (u ** 1.8) * (1.0 - np.exp(-(duration - t) / 0.025))
        sub = (0.55 * np.sin(ph) + 0.18 * np.sin(2.0 * ph)) * env

        air_l = fft_filter(make_pink_noise(n, self.rng), SR, 180.0, 1400.0, order=2)
        air_r = fft_filter(make_pink_noise(n, self.rng), SR, 180.0, 1400.0, order=2)
        air = np.stack([air_l, air_r], axis=-1) * (env.astype(np.float32)[:, None] * 0.25)

        out = np.stack([sub, sub], axis=-1).astype(np.float32) + air
        pk = float(np.max(np.abs(out))) + 1e-9
        out = out * (0.78 / pk)
        return apply_fade(out, 0.04, 0.02)

    def electronic_stop(self, pan: float = 0.2) -> np.ndarray:
        """Dry crisp architectural lock-stop for B03 orange ruler-straight edge trace."""
        dur = 0.16
        n = int(round(dur * SR))
        t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
        # Pitch-clamped crisp digital detent (C5 -> C4 in 22 ms)
        f = 261.63 + 261.63 * np.exp(-t / 0.016)
        ph = 2.0 * math.pi * np.cumsum(f) / SR
        body = (0.50 * np.sin(ph) * np.exp(-t / 0.028) + 0.22 * np.sin(2.0 * math.pi * 1568.0 * t) * np.exp(-t / 0.008))
        snap = fft_filter(self.rng.standard_normal(n).astype(np.float32) * np.exp(-t / 0.0025).astype(np.float32), SR, 1600.0, 7000.0, order=2)
        mono = body.astype(np.float32) + snap * 0.35
        pk = float(np.max(np.abs(mono))) + 1e-9
        return apply_fade(pan_stereo(mono * (0.80 / pk), pan), 0.001, 0.02)

    def mechanical_rumble(self, duration: float = 3.4) -> np.ndarray:
        """Low heavy dark tension rumble for B04 20M-triangle GPU/RAM weight."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        u = t / max(duration, 1e-6)
        env = np.sin(math.pi * np.clip(u, 0.0, 1.0)) ** 0.65
        # Subtle slow beating between 48 Hz and 50.5 Hz + low-passed stone noise
        drone = (0.45 * np.sin(2.0 * math.pi * 49.0 * t) + 0.35 * np.sin(2.0 * math.pi * 65.41 * t) * (0.7 + 0.3 * np.sin(2.0 * math.pi * 1.4 * t)))
        rum_l = fft_filter(make_pink_noise(n, self.rng), SR, 35.0, 160.0, order=3)
        rum_r = fft_filter(make_pink_noise(n, self.rng), SR, 35.0, 160.0, order=3)
        out = (np.stack([drone, drone], axis=-1).astype(np.float32) * 0.45 + np.stack([rum_l, rum_r], axis=-1) * 0.70) * env.astype(np.float32)[:, None]
        pk = float(np.max(np.abs(out))) + 1e-9
        return apply_fade(out * (0.72 / pk), 0.12, 0.20)

    def stone_carve(self, duration: float = 0.75) -> np.ndarray:
        """Low tactile stone-carving slide for B05 radial height-map inward extrusion."""
        n = int(round(duration * SR))
        t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
        u = t / max(duration, 1e-6)
        env = (np.sin(math.pi * u) ** 0.85).astype(np.float32)[:, None]
        n_l = fft_filter(make_pink_noise(n, self.rng), SR, 140.0, 780.0, order=3)
        n_r = fft_filter(make_pink_noise(n, self.rng), SR, 160.0, 820.0, order=3)
        # Micro-modulation for gritty stone scrape texture
        mod = (0.75 + 0.25 * np.sin(2.0 * math.pi * 28.0 * t)).astype(np.float32)[:, None]
        out = np.stack([n_l, n_r], axis=-1) * env * mod
        pk = float(np.max(np.abs(out))) + 1e-9
        return apply_fade(out * (0.75 / pk), 0.02, 0.08)

    def repo_impact(self, duration: float = 0.85, lowpass_hz: float = 240.0) -> np.ndarray:
        """Clean low-passed sub-impact from repo sfx_boom.mp3 so it adds weight without muddying VO."""
        raw = self._fit_stem("sfx_boom", duration)
        shaped = fft_filter(raw, SR, low_hz=32.0, high_hz=lowpass_hz, order=2)
        pk = float(np.max(np.abs(shaped))) + 1e-9
        return apply_fade(shaped * (0.85 / pk), 0.003, 0.18)

    def repo_whoosh(self, duration: float = 0.55) -> np.ndarray:
        """Clean tightened swish from repo sfx_whoosh.mp3."""
        raw = self._fit_stem("sfx_whoosh", duration)
        shaped = fft_filter(raw, SR, low_hz=180.0, high_hz=5500.0, order=2)
        pk = float(np.max(np.abs(shaped))) + 1e-9
        return apply_fade(shaped * (0.82 / pk), 0.012, 0.08)

    def repo_shimmer(self, duration: float = 1.10) -> np.ndarray:
        """Clean high-passed airy shimmer from repo sfx_shimmer.mp3."""
        raw = self._fit_stem("sfx_shimmer", duration)
        shaped = fft_filter(raw, SR, low_hz=2200.0, high_hz=10500.0, order=2)
        pk = float(np.max(np.abs(shaped))) + 1e-9
        return apply_fade(shaped * (0.80 / pk), 0.04, 0.16)


# ---------------------------------------------------------------------------
# Envelope-Driven VO Ducking (80 ms attack / 280 ms release, zero pumping)
# ---------------------------------------------------------------------------
def build_vo_ducking_curve(
    vo_stereo: np.ndarray,
    duck_db: float = -11.0,
    attack_s: float = 0.080,
    release_s: float = 0.280,
    lookahead_s: float = 0.035,
    hold_s: float = 0.140,
    sr: int = SR,
) -> np.ndarray:
    """
    Compute smooth per-sample linear gain envelope for music bed from actual VO waveform.
    Uses 1 ms control rate with soft-knee RMS detector + inter-word hold bridge + exact
    80 ms attack / 280 ms release exponential follower so speech sits cleanly with zero pumping.
    """
    n_samples = vo_stereo.shape[0]
    mono = 0.5 * (vo_stereo[:, 0] + vo_stereo[:, 1])

    hop = sr // 1000  # 48 samples = 1.0 ms control step
    n_frames = int(math.ceil(n_samples / hop))
    padded = np.zeros(n_frames * hop, dtype=np.float64)
    padded[:n_samples] = mono.astype(np.float64)

    # 20 ms sliding RMS evaluated at 1 ms steps
    frame_pow = np.mean(padded.reshape(n_frames, hop) ** 2, axis=1)
    win_ms = 20
    kernel = np.ones(win_ms, dtype=np.float64) / win_ms
    smooth_pow = np.convolve(frame_pow, kernel, mode="same")
    rms_db = 10.0 * np.log10(np.maximum(smooth_pow, 1e-12))

    # Soft-knee speech activity detector: -46 dBFS -> 0.0, -32 dBFS -> 1.0
    t_norm = np.clip((rms_db - (-46.0)) / ((-32.0) - (-46.0)), 0.0, 1.0)
    det = t_norm * t_norm * (3.0 - 2.0 * t_norm)  # smoothstep

    # Lookahead (anticipate speech transient slightly)
    la_ms = int(round(lookahead_s * 1000.0))
    if la_ms > 0:
        det_la = np.zeros_like(det)
        det_la[:-la_ms] = det[la_ms:]
        det = np.maximum(det, det_la)

    # Short hold bridge across inter-word micro-gaps (prevents ugly pumping inside sentences)
    hold_ms = int(round(hold_s * 1000.0))
    if hold_ms > 1:
        # Running max over [i - hold_ms, i] using sliding window trick
        held = det.copy()
        for shift in (1, 2, 4, 8, 16, 32, 64):
            if shift < hold_ms:
                shifted = np.zeros_like(held)
                shifted[shift:] = held[:-shift]
                held = np.maximum(held, shifted)
        det = held

    # Exact 1-pole exponential follower (80 ms attack, 280 ms release) at dt = 1 ms
    dt = 0.001
    alpha_a = 1.0 - math.exp(-dt / max(attack_s, 1e-4))
    alpha_r = 1.0 - math.exp(-dt / max(release_s, 1e-4))

    env = np.zeros(n_frames, dtype=np.float64)
    val = 0.0
    for i in range(n_frames):
        target = det[i]
        if target > val:
            val += alpha_a * (target - val)
        else:
            val += alpha_r * (target - val)
        env[i] = val

    # Upsample cleanly via linear interpolation to exact 48 kHz sample rate
    x_frames = np.arange(n_frames, dtype=np.float64) * hop + hop * 0.5
    x_samples = np.arange(n_samples, dtype=np.float64)
    env_full = np.interp(x_samples, x_frames, env)
    gain_db = duck_db * env_full
    return (10.0 ** (gain_db / 20.0)).astype(np.float32)


def build_piecewise_gain_db(n_samples: int, keyframes: list[tuple[float, float]], sr: int = SR) -> np.ndarray:
    """Create smooth cosine-interpolated gain curve (in linear units) from (time_s, db) keyframes."""
    kf = sorted(keyframes, key=lambda x: x[0])
    times = np.array([k[0] for k in kf], dtype=np.float64)
    dbs = np.array([k[1] for k in kf], dtype=np.float64)
    t_all = np.arange(n_samples, dtype=np.float64) / sr
    db_curve = np.empty(n_samples, dtype=np.float64)
    db_curve[t_all <= times[0]] = dbs[0]
    db_curve[t_all >= times[-1]] = dbs[-1]
    for i in range(len(times) - 1):
        t0, t1 = times[i], times[i + 1]
        d0, d1 = dbs[i], dbs[i + 1]
        mask = (t_all >= t0) & (t_all <= t1)
        if t1 > t0:
            u = (t_all[mask] - t0) / (t1 - t0)
            # Cosine ease in-out for clickless automation
            s = 0.5 * (1.0 - np.cos(math.pi * u))
            db_curve[mask] = d0 + (d1 - d0) * s
        else:
            db_curve[mask] = d1
    return (10.0 ** (db_curve / 20.0)).astype(np.float32)


# ---------------------------------------------------------------------------
# Musical Bed Arrangement (Shaped to Film Emotional Arc)
# ---------------------------------------------------------------------------
def arrange_music_16x9(music_raw: np.ndarray, total_dur: float = 72.0) -> np.ndarray:
    """
    Arrange music_bed.mp3 to match the exact 72.0 s emotional arc:
      - 0.00–1.95 s: Atmospheric dark tension intro (src 0.50–2.45 s), crisp drop-out right before 2.0 s
      - 2.00–4.30 s: Subtle low air/bed under wireframe scanline peel
      - 4.30–59.50 s: Punchy groove drop aligned to music_bed's real 9.23 s downbeat!
          * Clean brief breath dips right before 29.5 s and 42.0 s
          * Dramatic calm drop during B12 Honest Catch (55.5–59.5 s) with subtle warm low-pass
      - 59.50–71.85 s: Seamless on-beat crossfade to climax section (src 80.195 s -> 92.54 s),
        hitting music_bed's natural final resolve chord at 71.47 s and cleanly resolving to 0 by 71.85 s!
    """
    n = int(round(total_dur * SR))
    out = np.zeros((n, 2), dtype=np.float32)

    def copy_seg(dst_t0: float, src_t0: float, dur_s: float, fi: float = 0.015, fo: float = 0.015) -> None:
        i0 = int(round(dst_t0 * SR))
        s0 = int(round(src_t0 * SR))
        ln = min(int(round(dur_s * SR)), n - i0, len(music_raw) - s0)
        if ln <= 0:
            return
        seg = music_raw[s0 : s0 + ln].copy()
        seg = apply_fade(seg, fi, fo)
        out[i0 : i0 + ln] += seg

    # Segment 1: Low dark tension intro under B01 (0.00 -> 1.96 s), drop-out right before 2.0 s
    copy_seg(0.00, 0.45, 1.96, fi=0.05, fo=0.14)

    # Segment 2: Subtle airy ambient hold during B02 scanline peel (2.10 -> 4.35 s, low intro texture)
    seg2_len = int(round(2.25 * SR))
    s2 = music_raw[int(round(3.20 * SR)) : int(round(3.20 * SR)) + seg2_len].copy()
    s2 = apply_fade(s2, 0.12, 0.08) * db_to_lin(-5.5)
    out[int(round(2.10 * SR)) : int(round(2.10 * SR)) + seg2_len] += s2

    # Segment 3: Punchy return on B02 snap-back (4.30 s -> 59.55 s) aligned to src 9.23 s downbeat
    # Ends smoothly with 0.35 s crossfade at 59.20 -> 59.55 s inside B12->B13 transition
    copy_seg(4.30, 9.23, 55.25, fi=0.012, fo=0.35)

    # Segment 4: Climax lift at B13 (59.20 s -> 71.85 s) aligned so src 80.195 s lands right at t=59.50 s
    # -> src 92.165 s (natural resolve) lands at t=71.47 s!
    copy_seg(59.20, 79.895, 12.65, fi=0.35, fo=0.38)

    # Warm low-pass filter blend during B12 Honest Catch (55.5–59.5 s) so calm drop feels intimate
    b12_i0 = int(round(55.2 * SR))
    b12_i1 = int(round(59.7 * SR))
    lp_seg = fft_filter(out[b12_i0:b12_i1], SR, low_hz=None, high_hz=950.0, order=2)
    t_b12 = np.linspace(0.0, (b12_i1 - b12_i0) / SR, b12_i1 - b12_i0, dtype=np.float32)
    w_lp = np.clip(np.minimum(t_b12 / 0.45, (t_b12[-1] - t_b12) / 0.40), 0.0, 1.0)[:, None]
    out[b12_i0:b12_i1] = out[b12_i0:b12_i1] * (1.0 - 0.72 * w_lp) + lp_seg * (0.72 * w_lp)

    # Subtle macro-arc automation (on top of VO ducking)
    # Note: music_bed intro is ~-23 dB while groove is ~-15.5 dB, so boost intro slightly for dark presence
    arc_kf = [
        (0.00, +1.5),   # dark tension presence in B01
        (1.76, +1.0),
        (1.86, -24.0),  # crisp drop-out right before 0:02.0!
        (2.02, -24.0),
        (2.25, -4.5),   # airy space under scanline peel
        (4.15, -5.5),
        (4.30, +0.5),   # punchy return on B02 snap-back!
        (5.50, 0.0),
        (29.05, 0.0),
        (29.25, -15.0), # crisp pre-drop before 0:29.5
        (29.48, -15.0),
        (29.75, -1.5),
        (31.55, +0.5),  # warm lift on B08 3D return
        (33.50, -0.5),
        (41.65, -0.5),
        (41.82, -16.0), # clean drop right before 0:42.0 Contact ON!
        (42.05, -16.0),
        (42.25, 0.0),   # returns with boulder settle
        (55.25, 0.0),
        (55.65, -9.5),  # dramatic calm drop during B12 Honest Catch (55.5–59.5 s)
        (59.15, -9.5),
        (59.55, +0.5),  # clean lift for B13 1-Click workflow
        (66.40, +0.5),
        (66.75, +1.8),  # subtle warm swell into B14 climax orbit
        (71.25, +2.2),
        (71.62, -6.0),
        (71.82, -48.0), # resolves cleanly by 71.8 s -> zero click at 72.0 s
        (72.00, -80.0),
    ]
    out *= build_piecewise_gain_db(n, arc_kf)[:, None]
    # Hard silence tail 71.86–72.00 s for absolute zero click at cut
    out[int(round(71.86 * SR)) :] = 0.0
    return out


def arrange_music_9x16(music_raw: np.ndarray, total_dur: float = 36.0) -> np.ndarray:
    """
    Arrange music_bed.mp3 to match the 36.0 s Vertical Short arc:
      - 0.00–1.76 s: Dark tension intro, crisp drop-out right before 1.8 s
      - 1.80–3.60 s: Clean air for scanline peel
      - 3.60–30.30 s: Punchy groove return at 3.60 s (src 9.23 s downbeat!) with clean drops at 17.3 s & 24.3 s
      - 30.30–35.88 s: Energetic climax + natural resolve tapering cleanly to zero by 35.90 s (loop-safe!)
    """
    n = int(round(total_dur * SR))
    out = np.zeros((n, 2), dtype=np.float32)

    def copy_seg(dst_t0: float, src_t0: float, dur_s: float, fi: float = 0.015, fo: float = 0.015) -> None:
        i0 = int(round(dst_t0 * SR))
        s0 = int(round(src_t0 * SR))
        ln = min(int(round(dur_s * SR)), n - i0, len(music_raw) - s0)
        if ln <= 0:
            return
        seg = music_raw[s0 : s0 + ln].copy()
        seg = apply_fade(seg, fi, fo)
        out[i0 : i0 + ln] += seg

    # S01 intro (0.00 -> 1.76 s)
    copy_seg(0.00, 0.45, 1.76, fi=0.04, fo=0.12)

    # S02 scanline ambient air (1.88 -> 3.62 s)
    s2_len = int(round(1.74 * SR))
    s2 = music_raw[int(round(3.40 * SR)) : int(round(3.40 * SR)) + s2_len].copy()
    s2 = apply_fade(s2, 0.10, 0.06) * db_to_lin(-5.5)
    out[int(round(1.88 * SR)) : int(round(1.88 * SR)) + s2_len] += s2

    # S02 snap-back -> S06 end (3.60 -> 30.40 s, src 9.23 -> 36.03 s)
    copy_seg(3.60, 9.23, 26.80, fi=0.012, fo=0.25)

    # S07–S08 climax + resolve (30.15 -> 35.88 s): align src 86.50 s -> 92.23 s (hits resolve at 35.5 s!)
    copy_seg(30.15, 86.45, 5.75, fi=0.25, fo=0.35)

    arc_kf = [
        (0.00, +1.5),
        (1.58, +1.0),
        (1.68, -24.0),  # crisp drop-out right before 1.8 s
        (1.82, -24.0),
        (2.00, -4.5),
        (3.48, -5.5),
        (3.60, +0.5),   # punchy drop on S02 snap-back!
        (16.95, 0.0),
        (17.10, -14.0), # crisp pre-drop before S05 Cycles proof
        (17.30, -14.0),
        (17.55, 0.0),
        (24.00, 0.0),
        (24.16, -15.0), # crisp drop before Contact ON settle
        (24.34, -15.0),
        (24.55, +0.2),
        (30.30, +0.8),  # energetic S07 1-Click Blender 5 lift
        (33.80, +1.5),  # warm S08 CTA swell
        (35.40, +1.5),
        (35.72, -12.0),
        (35.88, -50.0),
        (36.00, -80.0),
    ]
    out *= build_piecewise_gain_db(n, arc_kf)[:, None]
    out[int(round(35.90 * SR)) :] = 0.0
    return out


# ---------------------------------------------------------------------------
# Track Assembly (16:9 and 9:16)
# ---------------------------------------------------------------------------
def build_sfx_16x9(sfx: CinemaSFXBank, total_dur: float = 72.0) -> tuple[np.ndarray, list[dict[str, Any]]]:
    n = int(round(total_dur * SR))
    bus = np.zeros((n, 2), dtype=np.float32)
    cues: list[dict[str, Any]] = []

    def add(time_s: float, clip: np.ndarray, gain_db: float, label: str, beat: str) -> None:
        mix_into(bus, clip, time_s, gain_db)
        cues.append({
            "time": round(time_s, 3),
            "duration": round(len(clip) / SR, 3),
            "beat": beat,
            "sfx": label,
            "gain_db": round(gain_db, 1),
        })

    # B01 (0.0–2.0): Subtle dark sub-riser into 2.0 drop-out
    add(0.15, sfx.sub_riser(1.68), -15.5, "sub_riser", "B01")

    # B02 (2.0–5.5): Crystalline downward laser sweep at 2.0 + punchy snap-back impact at 4.3
    add(2.00, sfx.laser_sweep(1.45, direction="down", pan_start=-0.25, pan_end=0.35, sub_body=True), -10.5, "laser_sweep_scanline", "B02")
    add(4.30, sfx.repo_impact(0.75, lowpass_hz=220.0), -11.5, "snapback_impact", "B02")

    # B03 (5.5–10.5): Tight zoom swish + crisp electronic stop on orange straight edge trace (8.5)
    add(5.52, sfx.repo_whoosh(0.45), -15.5, "zoom_swish", "B03")
    add(8.50, sfx.electronic_stop(pan=0.28), -12.0, "electronic_stop_orange_trace", "B03")

    # B04 (10.5–15.0): Whip-orbit + low heavy mechanical rumble + subtle accelerating counter ticks
    add(10.50, sfx.repo_whoosh(0.50), -13.5, "whip_orbit_whoosh", "B04")
    add(10.75, sfx.mechanical_rumble(3.60), -16.5, "mechanical_rumble", "B04")
    # Subtle ticking counter (8,316 -> 20,979,708)
    tick_times = [11.20, 11.48, 11.72, 11.93, 12.11, 12.27, 12.41, 12.54, 12.66, 12.78, 12.90]
    for idx_t, tt in enumerate(tick_times):
        add(tt, sfx.tap_ray(pitch_mult=1.35 + idx_t * 0.03, pan=0.45, velocity=0.65), -20.5, "counter_tick", "B04")

    # B05 (15.0–19.5): Crisp glass-clean laser slice (15.0) + low tactile stone carve (16.45)
    add(15.00, sfx.laser_sweep(0.95, direction="slice", pan_start=-0.50, pan_end=0.50, sub_body=True), -10.5, "laser_sweep_slice", "B05")
    add(16.45, sfx.stone_carve(0.85), -15.0, "stone_carve_extrude", "B05")

    # B06 (19.5–24.0): Rhythmic muted wooden/ceramic tap_ray hits (tap · tap · tap)
    tap_specs = [
        (20.15, 0.96, -0.35, 0.92),
        (20.72, 1.02, -0.18, 0.85),
        (21.30, 0.98, 0.00, 0.95),
        (21.88, 1.04, 0.18, 0.88),
        (22.46, 1.00, 0.35, 0.90),
    ]
    for tt, pm, pn, vel in tap_specs:
        add(tt, sfx.tap_ray(pitch_mult=pm, pan=pn, velocity=vel), -12.5, "tap_ray", "B06")

    # B07 (24.0–29.5): Airy stereo L->R slip_whoosh as hero sight-line clears rock ridge (25.8)
    add(25.80, sfx.slip_whoosh(1.05, pan_start=-0.82, pan_end=0.82, brightness=1.08), -9.5, "slip_whoosh_hero", "B07")

    # B08 (29.5–33.5): Rapid sight-line volley + airy slip_whoosh (30.2) + warm 3D return impact (31.6)
    for k, tt in enumerate((29.65, 29.80, 29.95, 30.10)):
        add(tt, sfx.tap_ray(pitch_mult=1.20 + 0.05 * k, pan=-0.4 + 0.25 * k, velocity=0.65), -17.0, "volley_tick", "B08")
    add(30.20, sfx.slip_whoosh(0.90, pan_start=-0.75, pan_end=0.80, brightness=1.15), -10.0, "slip_whoosh_volley", "B08")
    add(31.60, sfx.repo_impact(0.75, lowpass_hz=200.0), -13.5, "return_3d_impact", "B08")

    # B09 (33.5–39.5): Mechanical camera shutter lock (33.5) + subtle horizontal wipe air
    add(33.50, sfx.shutter_lock(mode="shutter", pan=0.0), -9.5, "shutter_lock_cycles", "B09")
    add(35.65, sfx.slip_whoosh(0.65, pan_start=-0.30, pan_end=0.30, brightness=0.85), -18.5, "wipe_air_down", "B09")
    add(37.55, sfx.slip_whoosh(0.65, pan_start=0.30, pan_end=-0.30, brightness=0.85), -18.5, "wipe_air_up", "B09")

    # B10 (39.5–49.0): Dry snap off (39.6) -> gravel_settle crunch (42.2) -> fine grit blend (46.2) -> tri_chime 2-tri flash (48.1)
    add(39.60, sfx.electronic_stop(pan=-0.20), -15.5, "contact_off_snap", "B10")
    add(42.20, sfx.gravel_settle(1.30, fine_creep=False), -9.5, "gravel_settle_boulder", "B10")
    add(46.20, sfx.gravel_settle(1.10, fine_creep=True), -15.0, "gravel_blend_creep", "B10")
    add(48.10, sfx.tri_chime(root_hz=783.99, duration=1.05, pan=0.10), -11.5, "tri_chime_2tri", "B10")

    # B11 (49.0–55.5): tri_chime 12-tri corner (51.6) + material wave laser_sweeps (53.0, 54.2)
    add(51.60, sfx.tri_chime(root_hz=1046.50, duration=0.95, pan=-0.12), -11.5, "tri_chime_12tri", "B11")
    add(53.00, sfx.laser_sweep(0.62, direction="up", pan_start=-0.45, pan_end=0.45, sub_body=False), -11.5, "laser_sweep_mat1", "B11")
    add(53.02, sfx.tap_ray(pitch_mult=0.85, pan=-0.10, velocity=0.80), -15.5, "mat_swap_perc1", "B11")
    add(54.20, sfx.laser_sweep(0.62, direction="up", pan_start=0.45, pan_end=-0.45, sub_body=False), -11.5, "laser_sweep_mat2", "B11")
    add(54.22, sfx.tap_ray(pitch_mult=1.05, pan=0.10, velocity=0.80), -15.5, "mat_swap_perc2", "B11")

    # B12 (55.5–59.5): Minimal understated pill ticks in calm drop
    add(56.20, sfx.tap_ray(pitch_mult=0.88, pan=-0.20, velocity=0.55), -18.5, "pill_tick_1", "B12")
    add(57.70, sfx.tap_ray(pitch_mult=0.94, pan=0.20, velocity=0.55), -18.5, "pill_tick_2", "B12")

    # B13 (59.5–66.5): 3 tactile UI mouse clicks (hero Generate click at 61.8) + bake shimmer + viewport pop
    add(60.35, sfx.shutter_lock(mode="click", pan=-0.22), -14.0, "ui_click_texture", "B13")
    add(61.10, sfx.shutter_lock(mode="click", pan=0.15), -14.0, "ui_click_tab", "B13")
    add(61.80, sfx.shutter_lock(mode="click", pan=0.22), -10.0, "ui_click_generate", "B13")
    add(62.45, sfx.repo_shimmer(1.10), -16.0, "bake_shimmer", "B13")
    add(63.80, sfx.repo_impact(0.65, lowpass_hz=210.0), -14.0, "viewport_pop_swell", "B13")
    add(63.82, sfx.tri_chime(root_hz=783.99, duration=0.80, pan=0.0), -16.5, "viewport_pop_sparkle", "B13")

    # B14 (66.5–72.0): Wide luminous sky-blue plinth wave (68.5)
    add(68.50, sfx.laser_sweep(1.45, direction="up", pan_start=-0.65, pan_end=0.65, sub_body=True), -10.5, "laser_sweep_plinth", "B14")

    # Ensure zero sound past 71.85 s
    bus[int(round(71.85 * SR)) :] = 0.0
    return bus, sorted(cues, key=lambda c: c["time"])


def build_sfx_9x16(sfx: CinemaSFXBank, total_dur: float = 36.0) -> tuple[np.ndarray, list[dict[str, Any]]]:
    n = int(round(total_dur * SR))
    bus = np.zeros((n, 2), dtype=np.float32)
    cues: list[dict[str, Any]] = []

    def add(time_s: float, clip: np.ndarray, gain_db: float, label: str, beat: str) -> None:
        mix_into(bus, clip, time_s, gain_db)
        cues.append({
            "time": round(time_s, 3),
            "duration": round(len(clip) / SR, 3),
            "beat": beat,
            "sfx": label,
            "gain_db": round(gain_db, 1),
        })

    # S01 (0.0–1.8): Subtle dark sub-riser into 1.8 drop-out
    add(0.10, sfx.sub_riser(1.52), -15.5, "sub_riser", "S01")

    # S02 (1.8–4.8): Wireframe scanline sweep (1.8) + snap-back impact (3.6)
    add(1.80, sfx.laser_sweep(1.30, direction="down", pan_start=-0.25, pan_end=0.30, sub_body=True), -10.5, "laser_sweep_scanline", "S02")
    add(3.60, sfx.repo_impact(0.70, lowpass_hz=220.0), -11.5, "snapback_impact", "S02")

    # S03 (4.8–9.3): Tight zoom swish + crisp electronic stop on orange straight rim trace
    add(4.85, sfx.repo_whoosh(0.42), -15.0, "zoom_swish", "S03")
    add(7.40, sfx.electronic_stop(pan=0.25), -12.0, "electronic_stop_orange_trace", "S03")

    # S04 (9.3–17.3): Slice (9.3) -> 4 tap_ray hits -> upward slip_whoosh (12.4) -> reassembly volley + impact
    add(9.30, sfx.laser_sweep(0.85, direction="slice", pan_start=-0.45, pan_end=0.45, sub_body=True), -11.0, "laser_sweep_slice", "S04")
    for idx, (tt, pn) in enumerate(((9.80, -0.30), (10.28, -0.10), (10.76, 0.10), (11.24, 0.30))):
        add(tt, sfx.tap_ray(pitch_mult=0.96 + 0.025 * idx, pan=pn, velocity=0.88), -13.0, "tap_ray", "S04")
    add(12.40, sfx.slip_whoosh(1.00, pan_start=-0.80, pan_end=0.80, brightness=1.10), -9.5, "slip_whoosh_hero", "S04")
    add(14.85, sfx.slip_whoosh(0.80, pan_start=-0.65, pan_end=0.70, brightness=1.12), -11.0, "slip_whoosh_volley", "S04")
    add(15.55, sfx.repo_impact(0.65, lowpass_hz=200.0), -13.5, "return_3d_impact", "S04")

    # S05 (17.3–22.3): Mechanical Cycles shutter lock (17.3) + subtle horizontal wipe air
    add(17.30, sfx.shutter_lock(mode="shutter", pan=0.0), -9.5, "shutter_lock_cycles", "S05")
    add(19.35, sfx.slip_whoosh(0.60, pan_start=-0.25, pan_end=0.25, brightness=0.85), -18.5, "wipe_air_down", "S05")
    add(20.85, sfx.slip_whoosh(0.60, pan_start=0.25, pan_end=-0.25, brightness=0.85), -18.5, "wipe_air_up", "S05")

    # S06 (22.3–30.3): Contact off snap (22.4) -> gravel_settle (24.5) -> grit creep (27.5) -> 2-tri chime (29.4)
    add(22.40, sfx.electronic_stop(pan=-0.20), -15.5, "contact_off_snap", "S06")
    add(24.50, sfx.gravel_settle(1.25, fine_creep=False), -9.5, "gravel_settle_boulder", "S06")
    add(27.50, sfx.gravel_settle(1.00, fine_creep=True), -15.0, "gravel_blend_creep", "S06")
    add(29.40, sfx.tri_chime(root_hz=783.99, duration=0.95, pan=0.10), -11.5, "tri_chime_2tri", "S06")

    # S07 (30.3–33.8): 3 tactile UI clicks + viewport pop swell
    add(30.80, sfx.shutter_lock(mode="click", pan=-0.20), -14.0, "ui_click_texture", "S07")
    add(31.40, sfx.shutter_lock(mode="click", pan=0.12), -14.0, "ui_click_tab", "S07")
    add(31.95, sfx.shutter_lock(mode="click", pan=0.20), -10.0, "ui_click_generate", "S07")
    add(32.75, sfx.repo_impact(0.55, lowpass_hz=210.0), -14.0, "viewport_pop_swell", "S07")
    add(32.77, sfx.tri_chime(root_hz=783.99, duration=0.70, pan=0.0), -16.5, "viewport_pop_sparkle", "S07")

    # S08 (33.8–36.0): Plinth wave resolving cleanly before loop cut
    add(34.15, sfx.laser_sweep(1.25, direction="up", pan_start=-0.55, pan_end=0.55, sub_body=True), -11.0, "laser_sweep_plinth", "S08")

    bus[int(round(35.88 * SR)) :] = 0.0
    return bus, sorted(cues, key=lambda c: c["time"])


# ---------------------------------------------------------------------------
# Two-Pass FFmpeg Loudnorm Mastering & EBU R128 Verification
# ---------------------------------------------------------------------------
def master_and_verify(
    pre_mix: np.ndarray,
    out_wav: Path,
    exact_dur: float,
    label: str,
) -> dict[str, Any]:
    """
    Two-pass ffmpeg loudnorm targeting I=-14 LUFS, TP<=-1.0 dBTP, LRA=9,
    preserving exact sample count, then verifying via ffmpeg ebur128=peak=true.
    """
    exact_samples = int(round(exact_dur * SR))
    assert pre_mix.shape == (exact_samples, 2), f"Unexpected pre-mix shape {pre_mix.shape}"

    # Normalize pre-mix headroom safely around -3 dBFS peak before loudnorm so pass-1 has clean headroom
    pk = float(np.max(np.abs(pre_mix))) + 1e-9
    pre_scaled = pre_mix * (db_to_lin(-3.0) / pk)

    with tempfile.TemporaryDirectory() as td:
        pre_path = Path(td) / "pre_master.wav"
        write_wav_float32_via_ffmpeg(pre_path, pre_scaled, sr=SR)

        # Pass 1: Measure loudness statistics
        p1_cmd = [
            "ffmpeg", "-v", "info", "-i", str(pre_path),
            "-af", f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json",
            "-f", "null", "-",
        ]
        p1 = subprocess.run(p1_cmd, capture_output=True, text=True, check=True)
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p1.stderr, re.DOTALL)
        if not m:
            raise RuntimeError(f"Could not parse loudnorm pass-1 JSON:\n{p1.stderr[-1000:]}")
        stats = json.loads(m.group(0))

        # Pass 2: Apply exact linear loudnorm + exact sample-accurate 48 kHz output
        ln2 = (
            f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:"
            f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true:print_format=json,"
            f"aresample={SR},apad,atrim=start_sample=0:end_sample={exact_samples}"
        )
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        p2_cmd = [
            "ffmpeg", "-v", "info", "-y", "-i", str(pre_path),
            "-af", ln2,
            "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ]
        p2 = subprocess.run(p2_cmd, capture_output=True, text=True, check=True)
        m2 = re.search(r"\{[^{}]*\"output_i\"[^{}]*\}", p2.stderr, re.DOTALL)
        ln_out = json.loads(m2.group(0)) if m2 else {}

    # Independent verification via ffmpeg ebur128=peak=true + ffprobe
    ebur_cmd = [
        "ffmpeg", "-v", "info", "-i", str(out_wav),
        "-af", "ebur128=peak=true",
        "-f", "null", "-",
    ]
    ebur = subprocess.run(ebur_cmd, capture_output=True, text=True, check=True)
    # Parse final Summary block
    summary_idx = ebur.stderr.rfind("Summary:")
    summary_txt = ebur.stderr[summary_idx:] if summary_idx >= 0 else ebur.stderr

    def grab(pattern: str) -> float:
        mm = re.search(pattern, summary_txt)
        if not mm:
            raise RuntimeError(f"Failed to parse {pattern} from ebur128 summary:\n{summary_txt}")
        return float(mm.group(1))

    measured_i = grab(r"Integrated loudness:\s*\n\s*I:\s*([-0-9.]+)\s*LUFS")
    measured_lra = grab(r"Loudness range:\s*\n\s*LRA:\s*([-0-9.]+)\s*LU")
    measured_tp = grab(r"True peak:\s*\n\s*Peak:\s*([-0-9.]+)\s*dBFS")

    # Verify exact duration, sample rate, channels, sample count via ffprobe
    probe_cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "stream=sample_rate,channels,duration,duration_ts,codec_name",
        "-of", "json", str(out_wav),
    ]
    probe = json.loads(subprocess.check_output(probe_cmd, text=True))["streams"][0]
    actual_dur = float(probe["duration"])
    actual_samples = int(probe["duration_ts"])
    actual_sr = int(probe["sample_rate"])
    actual_ch = int(probe["channels"])

    print(
        f"[{label}] Verified {out_wav.name}: "
        f"dur={actual_dur:.3f}s ({actual_samples} smp, {actual_sr} Hz, {actual_ch}ch) | "
        f"I={measured_i:.2f} LUFS | TP={measured_tp:.2f} dBTP | LRA={measured_lra:.2f} LU"
    )

    assert actual_samples == exact_samples, f"Sample mismatch: {actual_samples} != {exact_samples}"
    assert actual_sr == SR and actual_ch == 2, f"Format mismatch: {actual_sr} Hz, {actual_ch}ch"
    assert abs(measured_i - TARGET_I) <= 0.4, f"Integrated loudness out of spec: {measured_i} LUFS"
    assert measured_tp <= -1.0, f"True peak exceeds -1.0 dBTP: {measured_tp} dBTP"

    return {
        "file": str(out_wav.relative_to(ROOT_DIR.parent.parent)),
        "duration_s": round(actual_dur, 6),
        "samples": actual_samples,
        "sample_rate": actual_sr,
        "channels": actual_ch,
        "codec": probe["codec_name"],
        "integrated_lufs": round(measured_i, 2),
        "true_peak_dbtp": round(measured_tp, 2),
        "loudness_range_lu": round(measured_lra, 2),
        "loudnorm_normalization_type": ln_out.get("normalization_type", "unknown"),
    }


async def build_track(
    label: str,
    beats: list[BeatSpec],
    total_dur: float,
    music_raw: np.ndarray,
    sfx_bank: CinemaSFXBank,
    is_16x9: bool,
    out_wav: Path,
) -> dict[str, Any]:
    print(f"\n=== Building {label} ({total_dur:.3f} s) ===")
    n = int(round(total_dur * SR))

    # 1. Synthesize, trim, EQ/compress, and place every beat's VO (concurrently cached)
    vo_bus = np.zeros((n, 2), dtype=np.float32)
    beat_records: list[dict[str, Any]] = []
    results = await asyncio.gather(*(prepare_beat_vo(b) for b in beats))
    for vo_mono, info in results:
        mix_into(vo_bus, np.stack([vo_mono, vo_mono], axis=-1), info["vo_start"], gain_db=0.0)
        beat_records.append(info)
        print(
            f"  {info['beat_id']} [{info['beat_start']:4.1f}-{info['beat_end']:4.1f}s] "
            f"VO {info['vo_start']:5.2f}-{info['vo_end']:5.2f}s (dur={info['vo_duration']:.2f}s, "
            f"air={info['tail_air']:.2f}s, rate={info['edge_tts_rate']}, "
            f"tight={info['pauses_tightened']}, atempo={info['atempo']:.3f})"
        )

    # Verify zero VO overlap between consecutive beats
    for a, b in zip(beat_records, beat_records[1:]):
        gap = b["vo_start"] - a["vo_end"]
        assert gap >= 0.12, f"VO gap too tight between {a['beat_id']} and {b['beat_id']}: {gap:.3f}s"

    # 2. Arrange & duck music bed (-11 dB under VO with 80 ms attack / 280 ms release)
    music_shaped = arrange_music_16x9(music_raw, total_dur) if is_16x9 else arrange_music_9x16(music_raw, total_dur)
    duck_gain = build_vo_ducking_curve(
        vo_bus,
        duck_db=-11.0,
        attack_s=0.080,
        release_s=0.280,
        lookahead_s=0.035,
        hold_s=0.140,
        sr=SR,
    )
    music_ducked = music_shaped * duck_gain[:, None]

    # 3. Synthesize & place stereo tactile cinema SFX
    sfx_bus, sfx_cues = (
        build_sfx_16x9(sfx_bank, total_dur) if is_16x9 else build_sfx_9x16(sfx_bank, total_dur)
    )

    # 4. Stem balance (studio broadcast mix):
    #    - VO sits front & center (0 dB reference, ~-17.5 dBFS active RMS)
    #    - Music bed sits cleanly underneath (-5.5 dB nominal when un-ducked, -16.5 dB under VO!)
    #    - SFX crisp & tactile (-1.5 dB bus trim, individual cues already level-staged)
    pre_mix = (
        vo_bus * db_to_lin(0.0)
        + music_ducked * db_to_lin(-5.5)
        + sfx_bus * db_to_lin(-1.5)
    )

    # Gentle master bus soft-clip / safety catch only above -1.5 dBFS before loudnorm
    pre_mix = np.tanh(pre_mix * 0.92).astype(np.float32) / 0.92

    # Clean micro-fade at extreme edges (0..5 ms and final 20 ms inside already-silent tail)
    pre_mix = apply_fade(pre_mix, fade_in_s=0.005, fade_out_s=0.020, sr=SR)

    # 5. Two-pass loudnorm mastering & EBU R128 verification
    loudness = master_and_verify(pre_mix, out_wav, exact_dur=total_dur, label=label)

    # Compute stem RMS diagnostics for manifest transparency
    def bus_rms_db(arr: np.ndarray) -> float:
        return round(lin_to_db(float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))), 2)

    return {
        "format": "16:9 Flagship" if is_16x9 else "9:16 Vertical Short",
        "voice": VOICE,
        "ducking": {
            "depth_db": -11.0,
            "attack_ms": 80,
            "release_ms": 280,
            "lookahead_ms": 35,
            "hold_ms": 140,
        },
        "stem_rms_dbfs": {
            "vo": bus_rms_db(vo_bus),
            "music_ducked": bus_rms_db(music_ducked * db_to_lin(-5.5)),
            "sfx": bus_rms_db(sfx_bus * db_to_lin(-1.5)),
        },
        "master": loudness,
        "beats": beat_records,
        "sfx_cues": sfx_cues,
    }


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    music_path = ASSETS_AUDIO_DIR / "music_bed.mp3"
    if not music_path.exists():
        raise FileNotFoundError(f"Missing music bed: {music_path}")

    print(f"Loading music bed from {music_path}...")
    music_raw = load_audio_ffmpeg(music_path, sr=SR, channels=2)
    sfx_bank = CinemaSFXBank(seed=2026)

    res_16x9 = await build_track(
        label="16:9",
        beats=BEATS_16X9,
        total_dur=72.0,
        music_raw=music_raw,
        sfx_bank=sfx_bank,
        is_16x9=True,
        out_wav=OUT_DIR / "audio_16x9.wav",
    )

    res_9x16 = await build_track(
        label="9:16",
        beats=BEATS_9X16,
        total_dur=36.0,
        music_raw=music_raw,
        sfx_bank=sfx_bank,
        is_16x9=False,
        out_wav=OUT_DIR / "audio_9x16.wav",
    )

    manifest = {
        "pipeline": "explainer/threejs_launch/build_audio.py",
        "voice": VOICE,
        "vo_filter_chain": VO_FILTER_CHAIN,
        "target_loudness": {
            "integrated_lufs": TARGET_I,
            "true_peak_ceiling_dbtp": -1.0,
            "loudnorm_tp_target_dbtp": TARGET_TP,
            "lra_lu": TARGET_LRA,
        },
        "tracks": {
            "16x9": res_16x9,
            "9x16": res_9x16,
        },
    }

    manifest_path = OUT_DIR / "audio_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote manifest: {manifest_path}")
    print("DONE — Both mastered broadcast tracks passed all EBU R128 & duration gates.")


if __name__ == "__main__":
    asyncio.run(main())
