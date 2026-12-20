"""Musique de fond originale pour la vidéo ACPO (synthèse, aucun échantillon externe).

110 BPM, la mineur, progression Am – F – C – G (2 mesures par accord).
Structure calée sur le montage : nappe seule (logo), arpège (titre),
basse et grosse caisse (question), charleston (problème), montée avant
les écrans, plein régime, retombée sur la conclusion et fondu final.
"""
import numpy as np
from scipy.signal import butter, sosfilt
import wave, sys

SR = 44100
DUR = 63.0
N = int(SR * DUR)
BPM = 110
BEAT = 60 / BPM
BAR = 4 * BEAT
rng = np.random.default_rng(7)
t_all = np.arange(N) / SR

def midi(n): return 440.0 * 2 ** ((n - 69) / 12)
def env_adsr(n, a, d, s, r, sr=SR):
    a, d, r = int(a*sr), int(d*sr), int(r*sr)
    e = np.full(n, s, float)
    a = min(a, n); e[:a] = np.linspace(0, 1, a, endpoint=False)
    dd = min(d, n - a); e[a:a+dd] = np.linspace(1, s, dd, endpoint=False)
    if r > 0 and n > r: e[-r:] *= np.linspace(1, 0, r)
    return e
def lp(x, fc, order=2): return sosfilt(butter(order, fc, 'low', fs=SR, output='sos'), x)
def hp(x, fc, order=2): return sosfilt(butter(order, fc, 'high', fs=SR, output='sos'), x)
def saw(f, t): return 2 * ((f * t) % 1.0) - 1

L = np.zeros(N); R = np.zeros(N)
def add(sig, start, pan=0.0, gain=1.0):
    i = int(start * SR); j = min(N, i + len(sig))
    if i >= N or j <= i: return
    s = sig[: j - i] * gain
    L[i:j] += s * np.sqrt((1 - pan) / 2); R[i:j] += s * np.sqrt((1 + pan) / 2)

# Accords (la mineur) : Am, F, C, G — notes MIDI
CHORDS = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]
ROOTS = [45, 41, 36, 43]
def chord_at(time): return int(time // (2 * BAR)) % 4

# Repères du montage (secondes)
T_ARP, T_BASS, T_HAT, T_RISE, T_FULL, T_OUTRO = 3.5, 9.0, 14.0, 17.4, 19.6, 57.6

# 1. Nappe : scies désaccordées, filtrées, attaque lente
for k in range(int(DUR // (2 * BAR)) + 1):
    st = k * 2 * BAR; ln = 2 * BAR + 0.6
    n = int(ln * SR); t = np.arange(n) / SR
    for note in CHORDS[k % 4] + [CHORDS[k % 4][0] + 12]:
        for det, pan in ((-0.12, -0.6), (0.12, 0.6)):
            f = midi(note) * 2 ** (det / 12)
            v = saw(f, t) * env_adsr(n, 0.8, 0.5, 0.8, 0.8)
            add(lp(v, 1100, 4), st, pan, 0.05)

# 2. Arpège « pluck » en doubles croches
step = BEAT / 4
pattern = [0, 1, 2, 3, 2, 1, 0, 2]
tt = T_ARP; i = 0
while tt < T_OUTRO + 2 * BAR:
    c = CHORDS[chord_at(tt)]
    notes = c + [c[0] + 12]
    note = notes[pattern[i % 8]] + 12
    n = int(0.35 * SR); t = np.arange(n) / SR
    v = (np.sin(2*np.pi*midi(note)*t) + 0.3*np.sin(2*np.pi*2*midi(note)*t)) * np.exp(-t * 11)
    g = 0.11 if tt < T_FULL else 0.14
    if tt > T_OUTRO: g *= max(0.0, 1 - (tt - T_OUTRO) / (2 * BAR))
    add(v, tt, 0.35 * np.sin(i * 0.7), g)
    tt += step; i += 1

# 3. Basse en croches, effet de compression (ducking) sur chaque temps
tt = T_BASS
while tt < T_OUTRO:
    r = ROOTS[chord_at(tt)]
    n = int(BEAT / 2 * SR); t = np.arange(n) / SR
    f = midi(r)
    v = (np.sin(2*np.pi*f*t) + 0.25*lp(saw(f, t), 600)) * env_adsr(n, 0.005, 0.08, 0.7, 0.04)
    v *= np.minimum(1, t / 0.06 + 0.25)  # creux à l'attaque = respiration
    add(v, tt, 0.0, 0.20)
    tt += BEAT / 2

# 4. Grosse caisse sur les temps
def kick():
    n = int(0.35 * SR); t = np.arange(n) / SR
    f = 50 + 90 * np.exp(-t * 30)
    return np.sin(2*np.pi*np.cumsum(f)/SR) * np.exp(-t * 9)
K = kick(); tt = T_BASS
while tt < T_OUTRO:
    add(K, tt, 0, 0.42 if tt >= T_FULL else 0.30); tt += BEAT

# 5. Charleston sur les contretemps, claquement sur 2 et 4
def hat():
    n = int(0.06 * SR); t = np.arange(n) / SR
    return hp(rng.standard_normal(n), 7000) * np.exp(-t * 70)
def clap():
    n = int(0.25 * SR); t = np.arange(n) / SR
    return lp(hp(rng.standard_normal(n), 1200), 5000) * np.exp(-t * 18)
tt = T_HAT + BEAT / 2
while tt < T_OUTRO:
    add(hat(), tt, 0.3, 0.07); tt += BEAT
tt = T_FULL + BEAT; b = 0
while tt < T_OUTRO:
    add(clap(), tt, -0.1, 0.10); tt += 2 * BEAT

# 6. Montée (bruit filtré qui s'ouvre) avant les écrans, et impact
n = int((T_FULL - T_RISE) * SR); t = np.arange(n) / SR
noise = rng.standard_normal(n)
rise = np.zeros(n)
for a in range(0, n, 2048):
    seg = noise[a:a+2048]; fc = 400 + 7000 * (a / n) ** 2
    rise[a:a+2048] = lp(seg, fc)
add(rise * (t / t[-1]) ** 2, T_RISE, 0, 0.16)
n = int(2.0 * SR); t = np.arange(n) / SR
boom = np.sin(2*np.pi*(45 + 40*np.exp(-t*6))*t) * np.exp(-t * 2.2)
add(boom, T_FULL, 0, 0.35)

# 7. Cloche douce à la conclusion
n = int(4 * SR); t = np.arange(n) / SR
bell = sum(np.sin(2*np.pi*midi(m)*t) for m in (69, 76, 81)) * np.exp(-t * 1.1)
add(bell, T_OUTRO, 0, 0.06)

# Mixage : fondu d'entrée et de sortie, normalisation, limiteur doux
fade = np.ones(N)
fi = int(1.0 * SR); fo = int(4.0 * SR)
fade[:fi] = np.linspace(0, 1, fi); fade[-fo:] = np.linspace(1, 0, fo) ** 1.5
L *= fade; R *= fade
st = np.stack([L, R], 1)
st = hp(st.T, 30).T
st = np.tanh(st * 1.4) / np.tanh(1.4)
st *= 0.70 / np.max(np.abs(st))          # crête à -3 dBFS
pcm = (st * 32767).astype(np.int16)
with wave.open(sys.argv[1], 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
print("ok", pcm.shape[0] / SR, "s")
