"""Mesures audio sur un extrait MP3 de 30 s (Simple API Deezer) : LUFS, bandes, 808, tempo."""
import re
import subprocess

import numpy as np

SR = 22050


def loudness(url):
    err = subprocess.run(['ffmpeg', '-nostats', '-i', url, '-filter_complex', 'ebur128', '-f', 'null', '-'],
                         capture_output=True, text=True, timeout=60).stderr
    summary = err[err.rfind('Summary:'):]
    return {k: float(re.search(p + r':\s+(-?[\d.]+)', summary).group(1)) for k, p in (('lufs', 'I'), ('lra', 'LRA'))}


def decode(url):
    raw = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', url, '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'],
                         capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(raw, dtype=np.float32)


def measure(url):
    x = decode(url)
    n, hop = 4096, 256
    mag = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * np.hanning(n), axis=1)) ** 2
    f = np.fft.rfftfreq(n, 1 / SR)
    total = mag.sum() + 1e-12
    band = lambda a, b: float(mag[:, (f >= a) & (f < b)].sum() / total)
    sub = mag[:, (f >= 30) & (f < 100)].sum(1)
    db = 10 * np.log10(sub + 1e-12)
    fps = SR / hop
    floor, peaks, last = np.percentile(db, 30), [], -999
    for i in range(1, len(db) - 1):  # frappes du sub espacées d'au moins 120 ms
        if db[i] > db[i - 1] and db[i] >= db[i + 1] and db[i] > floor + 12 and i - last > 0.12 * fps:
            peaks.append(i); last = i
    holds = []
    for p in peaks:  # tenue : temps pour perdre 12 dB après la frappe
        j = p
        while j < len(db) - 1 and db[j] > db[p] - 12 and j - p < 2 * fps:
            j += 1
        holds.append((j - p) / fps)
    flux = np.maximum(np.diff(mag, axis=0), 0).sum(1)
    flux = flux - flux.mean()
    ac = np.correlate(flux, flux, 'full')[len(flux) - 1:]
    lags = np.arange(int(fps * 60 / 180), int(fps * 60 / 70))
    # shortcut: tempo par autocorrélation, se trompe parfois du simple au double ; librosa si besoin de mieux
    tempo = 60 * fps / lags[np.argmax(ac[lags])]
    return {**loudness(url), 'sub_pct': round(100 * band(30, 100), 1), 'mediums_pct': round(100 * band(250, 2000), 1),
            'aigus_pct': round(100 * band(4000, 11000), 1), 'tenue_808_s': round(float(np.median(holds)) if holds else 0.0, 2),
            'tempo_bpm': round(float(tempo))}
