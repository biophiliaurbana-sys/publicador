"""Cámara rápida: acelera tramos de un video sin cortar nada (imagen y sonido juntos).
El arreglo se escribe como texto: "0:41-0:47 x3" (de 0:41 a 0:47, 3 veces más rápido); varios tramos, separados por ";"."""
import re, shutil, subprocess


def _segundos(t):
    total = 0.0
    for parte in t.split(":"):
        total = total * 60 + float(parte)
    return total


def leer(texto):
    """'0:41-0:47 x3; 1:02-1:05 x2' → [(41.0, 47.0, 3.0), (62.0, 65.0, 2.0)]"""
    tramos = []
    for trozo in filter(None, (t.strip() for t in texto.split(";"))):
        m = re.fullmatch(r"(\d+(?::\d+)*(?:\.\d+)?)\s*-\s*(\d+(?::\d+)*(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)", trozo, re.I)
        if not m:
            raise ValueError(f"no entiendo el arreglo '{trozo}' (va así: 0:41-0:47 x3)")
        desde, hasta, veces = _segundos(m.group(1)), _segundos(m.group(2)), float(m.group(3))
        if hasta <= desde or not 1 < veces <= 10:
            raise ValueError(f"el arreglo '{trozo}' no calza (el fin va después del inicio y la velocidad entre 1 y 10)")
        tramos.append((desde, hasta, veces))
    tramos.sort()
    if any(b[0] < a[1] for a, b in zip(tramos, tramos[1:])):
        raise ValueError("los tramos del arreglo se cruzan")
    return tramos


def _dato(video, *args):
    r = subprocess.run(["ffprobe", "-v", "error", *args, "-of", "csv=p=0", video], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def acelerar(video, texto, salida):
    """Escribe en `salida` el video con los tramos acelerados. Lo que queda fuera de los tramos sigue igual."""
    tramos = leer(texto)
    if not shutil.which("ffmpeg"):
        subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg > /dev/null", shell=True, check=True)
    dura = float(_dato(video, "-show_entries", "format=duration"))
    fps = _dato(video, "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate").strip(",")
    sonido = bool(_dato(video, "-select_streams", "a:0", "-show_entries", "stream=index"))
    if not tramos or tramos[-1][1] > dura + 0.5:
        raise ValueError(f"el arreglo '{texto}' se pasa del largo del video ({dura:.0f} s)")
    partes, t = [], 0.0
    for desde, hasta, veces in tramos:
        if desde > t:
            partes.append((t, desde, 1))
        partes.append((desde, hasta, veces))
        t = hasta
    if dura - t > 0.05:
        partes.append((t, None, 1))
    filtro, nombres = [], ""
    for i, (a, b, v) in enumerate(partes):
        corte = f"start={a}" + (f":end={b}" if b is not None else "")
        filtro.append(f"[0:v]trim={corte},setpts=(PTS-STARTPTS)/{v}[v{i}]")
        nombres += f"[v{i}]"
        if sonido:
            filtro.append(f"[0:a]atrim={corte},asetpts=PTS-STARTPTS" + (f",atempo={v}" if v != 1 else "") + f"[a{i}]")
            nombres += f"[a{i}]"
    filtro.append(f"{nombres}concat=n={len(partes)}:v=1:a={int(sonido)}[v0x]" + ("[a]" if sonido else ""))
    filtro.append(f"[v0x]fps={fps}[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-filter_complex", ";".join(filtro), "-map", "[v]",
                    *(["-map", "[a]", "-c:a", "aac", "-b:a", "192k"] if sonido else []),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-map_chapters", "-1", "-movflags", "+faststart", salida], check=True)
    return salida
