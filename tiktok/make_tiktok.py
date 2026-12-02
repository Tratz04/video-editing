"""Build the 'skeeyee' TikTok edit.

Video: football clip screen recording (YouTube player area only, scoreboard logo removed),
reframed to 9:16 with a panning crop that follows the play over a blurred background.
Audio: "Who's got the best celly?" at the start -> beat drop, beat plays, cuts out right before
the jump, 'SKEEYEE' on its own exactly on the jump (with a zoom punch), then the beat comes back.

Usage: python3 make_tiktok.py <video_clip.mp4> <audio_clip.mp4> <out.mp4>
"""
import subprocess
import sys
import wave

import cv2
import numpy as np

VIDEO_IN, AUDIO_IN, OUT = sys.argv[1:4]
TMP_WAV = OUT + ".audio.wav"

FPS = 60
SR = 44100
OUT_W, OUT_H = 1080, 1920
FG_W, FG_H = 1080, 1350           # 4:5 foreground
SRC_W, SRC_H = 828, 458           # YouTube player area inside the screen recording
SRC_Y = 96
CROP_W = round(SRC_H * FG_W / FG_H)  # 366 px wide source window

JUMP_T = 11.15                    # takeoff moment in the video
DURATION = 13.70

# ---------------------------------------------------------------- audio
def load_audio(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", str(SR),
         "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def seg(a, t0, t1):
    return a[int(t0 * SR):int(t1 * SR)]


src = load_audio(AUDIO_IN)
n_out = int(DURATION * SR)

# Beat loop: from one 808 hit to the next (7.115s -> 11.095s in the sound clip)
LOOP_A, LOOP_B = 7.115, 11.095
loop = seg(src, LOOP_A, LOOP_B)
L = len(loop)
jump_i = int(JUMP_T * SR)
fade = int(0.02 * SR)
mix = np.zeros((n_out, 2), np.float32)

# 1) "Who's got the best celly?" (4.08s -> 5.44s in the sound clip) right at the start
intro = seg(src, 4.08, 5.44).copy()
intro[-fade:] *= np.linspace(1, 0, fade)[:, None]
i0 = int(0.15 * SR)
mix[i0:i0 + len(intro)] += intro * 1.4

# 2) beat drops straight after the line
drop_i = i0 + len(intro) + int(0.15 * SR)

# 3) beat plays from the drop, then cuts out just before the jump
n = jump_i - drop_i
pre = loop[np.arange(n) % L] * 0.8
t = np.arange(n) / SR
cut0, cut1 = n / SR - 0.5, n / SR - 0.15
g = np.clip((cut1 - t) / (cut1 - cut0), 0, 1)
mix[drop_i:jump_i] += pre * g[:, None]

# 4) on the jump: "SKEEYEE" (2.78s -> 3.72s in the sound clip) ON ITS OWN, loud,
#    starting just as he leaves the ground; the beat slams back in when it ends
vocal = seg(src, 2.78, 3.72).copy()
vocal[-fade:] *= np.linspace(1, 0, fade)[:, None]
v0 = jump_i - int(0.05 * SR)
mix[v0:v0 + len(vocal)] += vocal * 2.0
back_i = v0 + len(vocal)
mix[back_i:] += loop[np.arange(n_out - back_i) % L] * 0.8

# Fade in/out, soft-limit
fi, fo = int(0.05 * SR), int(0.5 * SR)
mix[:fi] *= np.linspace(0, 1, fi)[:, None]
mix[-fo:] *= np.linspace(1, 0, fo)[:, None]
mix = np.tanh(mix * 1.2) / np.tanh(1.2)
mix = np.clip(mix / max(1e-6, np.abs(mix).max()) * 0.95, -1, 1)

with wave.open(TMP_WAV, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())

# ---------------------------------------------------------------- camera path
# (time, x-centre of the action in the 828px-wide source), picked by hand from the footage
KEYS = [(0, 400), (0.5, 410), (1.0, 420), (1.5, 370), (2.0, 300), (2.5, 315), (3.0, 300),
        (3.5, 320), (4.0, 440), (4.5, 430), (5.0, 390), (5.5, 350), (6.0, 340), (6.5, 420),
        (7.0, 430), (7.5, 340), (8.0, 380), (8.5, 380), (9.0, 380), (9.5, 400), (10.0, 400),
        (10.5, 350), (11.0, 310), (11.5, 260), (12.0, 200), (12.5, 200), (13.0, 210),
        (13.7, 220)]
n_frames = int(DURATION * FPS)
ft = np.arange(n_frames) / FPS
kt, kx = zip(*KEYS)
cx = np.interp(ft, kt, kx)
sig = 0.3 * FPS
k = np.exp(-0.5 * (np.arange(-3 * sig, 3 * sig + 1) / sig) ** 2)
k /= k.sum()
pad = len(k) // 2
cx = np.convolve(np.pad(cx, pad, mode="edge"), k, mode="valid")[:n_frames]


def zoom_at(t):
    if t < JUMP_T - 0.03:
        return 1.0
    if t < JUMP_T + 0.04:                      # quick punch in
        return 1.0 + 0.22 * (t - (JUMP_T - 0.03)) / 0.07
    d = (t - (JUMP_T + 0.04)) / 0.75             # ease back out
    return 1.0 + 0.22 * (1 - min(1, d)) ** 2


def shake_at(t):
    d = t - JUMP_T
    if d < 0 or d > 0.5:
        return 0.0, 0.0
    a = 7 * (1 - d / 0.5)
    return a * np.sin(d * 85), a * np.cos(d * 63)


def flash_at(t):
    d = t - JUMP_T
    return 0.0 if d < 0 or d > 0.18 else 0.35 * (1 - d / 0.18)


# ---------------------------------------------------------------- video
dec = subprocess.Popen(
    ["ffmpeg", "-v", "error", "-i", VIDEO_IN, "-t", str(DURATION),
     "-vf", f"crop={SRC_W}:{SRC_H}:0:{SRC_Y},delogo=x=8:y=15:w=170:h=70,fps={FPS}",
     "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
enc = subprocess.Popen(
    ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
     "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-", "-i", TMP_WAV,
     "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p",
     "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", OUT],
    stdin=subprocess.PIPE)

fsize = SRC_W * SRC_H * 3
fy = (OUT_H - FG_H) // 2
for i in range(n_frames):
    buf = dec.stdout.read(fsize)
    if len(buf) < fsize:
        break
    frame = np.frombuffer(buf, np.uint8).reshape(SRC_H, SRC_W, 3)
    t = i / FPS
    z = zoom_at(t)
    sx, sy = shake_at(t)

    # foreground: panning 4:5 window with zoom punch
    w, h = CROP_W / z, SRC_H / z
    x0 = np.clip(cx[i] + sx - w / 2, 0, SRC_W - w)
    y0 = np.clip((SRC_H - h) * 0.1 + sy, 0, SRC_H - h)   # zoom anchored near the top so the jumper stays in frame
    M = np.float32([[FG_W / w, 0, -x0 * FG_W / w], [0, FG_H / h, -y0 * FG_H / h]])
    fg = cv2.warpAffine(frame, M, (FG_W, FG_H), flags=cv2.INTER_LANCZOS4,
                        borderMode=cv2.BORDER_REPLICATE)
    blur = cv2.GaussianBlur(fg, (0, 0), 1.2)
    fg = cv2.addWeighted(fg, 1.35, blur, -0.35, 0)   # light sharpen

    # background: same moment, zoomed + blurred + darkened
    bw = SRC_H * OUT_W / OUT_H
    bx = np.clip(cx[i] - bw / 2, 0, SRC_W - bw)
    bg = frame[:, int(bx):int(bx + bw)]
    bg = cv2.resize(bg, (108, 192), interpolation=cv2.INTER_AREA)
    bg = cv2.GaussianBlur(bg, (0, 0), 4)
    bg = cv2.resize(bg, (OUT_W, OUT_H), interpolation=cv2.INTER_CUBIC)
    out = (bg.astype(np.float32) * 0.5)
    out[fy:fy + FG_H] = fg

    # soft shadow edge between fg and bg
    for j, a in enumerate(np.linspace(0.5, 0.0, 24)):
        out[fy - 1 - j] *= 1 - a
        out[fy + FG_H + j] *= 1 - a

    f = flash_at(t)
    if f:
        out = out * (1 - f) + 255 * f
    enc.stdin.write(np.clip(out, 0, 255).astype(np.uint8).tobytes())

enc.stdin.close()
enc.wait()
dec.wait()
print("wrote", OUT)
