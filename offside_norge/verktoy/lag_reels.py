"""Render @offside_norge-poster som tekst-Reels (1080x1920, 30 fps, MP4) + coverbilde.

Bruk: python3 lag_reels.py poster.json UTMAPPE
poster.json: [{"id": "r001", "palett": "kveld", "tekst": "Linje 1\nLinje 2\n\nPunchline", "bildetekst": "..."}]
- Hver ikke-tomme linje i "tekst" kommer inn for seg (glir opp og tones inn), i rekkefølge.
- Tom linje = luft mellom avsnitt.
- Siste linje holdes ca. 2,8 s før videoen slutter.
Paletter: se PAL i generer.py, eller ["#bakgrunn", "#tekst", "#aksent"].
Skriver <id>.mp4 og <id>_cover.jpg, og skriver varighet (ms) til stdout.
"""
import json, os, subprocess, sys
from PIL import Image, ImageDraw
import generer as g

W, H = 1080, 1920
MARGIN = 96
FPS = 30
TOP_SAFE, BOTTOM_SAFE = 300, 1560   # unngå Instagram-UI øverst/nederst
FADE = 0.22                          # sek per inntoning
SLIDE = 28                           # piksler oppgli


def tekstlag(text, fg, ac):
    """Bygg layout: liste over (bilde-lag, y) per kildelinje + aksentstrek-posisjon."""
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    maxw = W - 2 * MARGIN
    src = text.split("\n")
    for size in range(84, 44, -2):
        f = g.font("SemiBold", size)
        lh, gap = int(size * 1.3), int(size * 0.6)
        units, h = [], 0
        for line in src:
            if not line.strip():
                units.append(None); h += gap; continue
            wl = g.wrap(tmp, line, f, maxw)
            units.append(wl); h += lh * len(wl)
        widest = max((tmp.textlength(w, font=f) for w in text.split()), default=0)
        if h <= (BOTTOM_SAFE - TOP_SAFE) - 140 and widest <= maxw:
            break
    block = 14 + 48 + h
    y0 = TOP_SAFE + ((BOTTOM_SAFE - TOP_SAFE) - block) // 2
    bar_y = y0
    y = y0 + 14 + 48
    layers = []
    for u in units:
        if u is None:
            y += gap; continue
        hh = lh * len(u) + 20
        lay = Image.new("RGBA", (W, hh), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for i, l in enumerate(u):
            d.text((MARGIN, i * lh), l, font=f, fill=fg)
        words = sum(len(l.split()) for l in u)
        layers.append((lay, y, words))
        y += lh * len(u)
    return layers, bar_y


def render(p, out):
    pal = p["palett"]
    bg, fg, ac = tuple(pal) if isinstance(pal, list) else g.PAL[pal]
    base = Image.new("RGBA", (W, H), bg)
    d = ImageDraw.Draw(base)
    hf = g.font("Medium", 30)
    d.text((MARGIN, TOP_SAFE - 90), g.HANDLE, font=hf, fill=fg)
    layers, bar_y = tekstlag(p["tekst"], fg, ac)

    # Tidslinje: strek 0–0.25 s, deretter linjer etter lesetid
    starts, t = [], 0.25
    for i, (_, _, words) in enumerate(layers):
        starts.append(t)
        t += max(0.45, 0.19 * words) if i < len(layers) - 1 else 0
    total = max(4.0, starts[-1] + FADE + 2.4)   # Instagram krever minst 3 s
    nframes = int(total * FPS)

    path = os.path.join(out, p["id"] + ".mp4")
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    static = base.copy()      # bakgrunn + ferdige linjer
    done = 0
    last = None
    for fi in range(nframes):
        tt = fi / FPS
        # bake inn linjer som er ferdig tonet inn
        while done < len(layers) and tt >= starts[done] + FADE:
            lay, y, _ = layers[done]
            static.alpha_composite(lay, (0, y))
            done += 1
        frame = static.copy()
        # aksentstrek vokser inn
        bw = int(110 * min(1.0, tt / 0.25))
        if bw > 0:
            ImageDraw.Draw(frame).rectangle([MARGIN, bar_y, MARGIN + bw, bar_y + 14], fill=ac)
        # linje som er på vei inn
        if done < len(layers) and tt >= starts[done]:
            k = (tt - starts[done]) / FADE
            k = 1 - (1 - k) ** 3
            lay, y, _ = layers[done]
            a = lay.copy()
            a.putalpha(a.getchannel("A").point(lambda v: int(v * k)))
            frame.alpha_composite(a, (0, y + int(SLIDE * (1 - k))))
        rgb = frame.convert("RGB")
        proc.stdin.write(rgb.tobytes())
        last = rgb
    proc.stdin.close()
    proc.wait()
    last.save(os.path.join(out, p["id"] + "_cover.jpg"), quality=90)
    return path, int(total * 1000)


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for p in json.load(open(src)):
        path, ms = render(p, out)
        print(f"{path}\t{ms}")
