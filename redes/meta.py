"""Facebook e Instagram (Reels) con el token de la página. El token de página no caduca.
Se sube el archivo directo a Meta (subida "resumable"): el video no tiene que estar en una URL pública."""
import json, os, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

from redes import casillero

API = "https://graph.facebook.com/v26.0"


class NoQuedoDePrueba(Exception):
    """Instagram publicó como Reel NORMAL algo que se pidió como Reel de prueba; el publicador ya lo borró. No reintentar."""


class ErrorMeta(Exception):
    def __init__(self, mensaje, codigo=None):
        super().__init__(mensaje)
        self.codigo = codigo   # código HTTP (400, 500…) si vino de una respuesta de Meta


def pedir(metodo, url, datos=None, cabeceras=None, cuerpo=None):
    if datos is not None:
        cuerpo = urllib.parse.urlencode(datos).encode()
    r = urllib.request.Request(url, data=cuerpo, method=metodo, headers=cabeceras or {})
    try:
        return json.load(urllib.request.urlopen(r, timeout=600))
    except urllib.error.HTTPError as e:
        raise ErrorMeta(f"Meta respondió error {e.code}: {e.read()[:400].decode(errors='replace')}", e.code)


def cuenta(token):
    """Página e Instagram conectados a este token."""
    return pedir("GET", f"{API}/me?fields=id,name,instagram_business_account{{id,username}}&access_token={token}")


def vence(token):
    """Cuándo vence este token (fecha en segundos desde 1970), o 0 si no vence. Un token se puede revisar a sí mismo."""
    datos = pedir("GET", f"{API}/debug_token?input_token={token}&access_token={token}").get("data", {})
    return datos.get("expires_at") or 0


def subir(url, token, video):
    cuerpo = open(video, "rb").read()
    return pedir("POST", url, cuerpo=cuerpo, cabeceras={"Authorization": f"OAuth {token}", "offset": "0",
                                                         "file_size": str(len(cuerpo))})


def bajar_video(token, video_id, destino):
    """Baja un video ya publicado en la página (el archivo original que guarda Facebook)."""
    fuente = pedir("GET", f"{API}/{video_id}?fields=source&access_token={token}").get("source")
    if not fuente:
        raise ErrorMeta("Facebook no entregó el archivo de ese video")
    with urllib.request.urlopen(fuente, timeout=600) as r, open(destino, "wb") as f:
        f.write(r.read())
    return destino


def version_ligera(video, tope="3500k"):
    """Copia más liviana (mismo formato, 1080x1920, 30 cuadros) para Instagram, que a ratos se atraganta con los
    videos pesados (error 2207076). Se usa desde el primer intento con tope de 3,5 Mbps; en los reintentos baja a 2,5."""
    ligero = video.rsplit(".", 1)[0] + f"_ligero{tope}.mp4"
    if not os.path.exists(ligero):
        if not shutil.which("ffmpeg"):
            subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg > /dev/null", shell=True, check=True)
        buf = f"{int(tope[:-1]) * 2}k"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.2",
                        "-pix_fmt", "yuv420p", "-crf", "23", "-maxrate", tope, "-bufsize", buf, "-g", "60", "-r", "30",
                        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", ligero], check=True)
        print(f"Instagram: versión liviana ({os.path.getsize(video) // 1000000} MB → {os.path.getsize(ligero) // 1000000} MB)")
    return ligero


def es_horizontal(video):
    """True si el video es más ancho que alto (videos largos de YouTube). Si no se puede medir, se trata como Reel."""
    try:
        if not shutil.which("ffprobe"):
            subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg > /dev/null", shell=True, check=True)
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", video], capture_output=True, text=True, check=True)
        ancho, alto = map(int, r.stdout.strip().split(",")[:2])
        return ancho > alto
    except Exception as e:
        print(f"aviso: no pude medir el video ({e}); va como Reel")
        return False


def facebook_video(token, video, texto, portada=None):
    """Video normal (horizontal, largo) en la página: los Reels solo aceptan verticales."""
    yo = cuenta(token)
    limite = "----publicador" + str(int(time.time()))
    titulo = texto.strip().splitlines()[0][:250] if texto.strip() else ""
    partes = b""
    for k, v in (("description", texto), ("title", titulo), ("published", "true")):
        partes += f"--{limite}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for campo, archivo, tipo in (("source", video, "video/mp4"), ("thumb", portada, "image/jpeg")):
        if archivo:
            partes += (f"--{limite}\r\nContent-Disposition: form-data; name=\"{campo}\"; filename=\"{os.path.basename(archivo)}\"\r\n"
                       f"Content-Type: {tipo}\r\n\r\n").encode() + open(archivo, "rb").read() + b"\r\n"
    partes += f"--{limite}--\r\n".encode()
    r = pedir("POST", f"{API.replace('graph.', 'graph-video.')}/{yo['id']}/videos?access_token={token}", cuerpo=partes,
              cabeceras={"Content-Type": f"multipart/form-data; boundary={limite}"})
    if not r.get("id"):
        raise ErrorMeta(f"Facebook respondió: {r}")
    return r["id"]


def facebook(token, video, texto, portada=None):
    if es_horizontal(video):
        return facebook_video(token, video, texto, portada)
    yo = cuenta(token)
    c = pedir("POST", f"{API}/{yo['id']}/video_reels", {"upload_phase": "start", "access_token": token})
    subir(c["upload_url"], token, video)
    r = pedir("POST", f"{API}/{yo['id']}/video_reels", {"upload_phase": "finish", "video_id": c["video_id"],
                                                        "video_state": "PUBLISHED", "description": texto,
                                                        "access_token": token})
    if not r.get("success"):
        raise ErrorMeta(f"Facebook respondió: {r}")
    if portada:
        poner_portada(token, c["video_id"], portada)
    return c["video_id"]


def poner_portada(token, video_id, archivo):
    """Miniatura del reel de Facebook. Si falla, el video ya está arriba: solo se avisa en el registro."""
    limite = "----publicador" + str(int(time.time()))
    cuerpo = (f"--{limite}\r\nContent-Disposition: form-data; name=\"is_preferred\"\r\n\r\ntrue\r\n"
              f"--{limite}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"portada.jpg\"\r\n"
              f"Content-Type: image/jpeg\r\n\r\n").encode() + open(archivo, "rb").read() + f"\r\n--{limite}--\r\n".encode()
    error = ""
    for _ in range(4):   # el reel recién publicado tarda un poco en existir
        time.sleep(30)
        try:
            urllib.request.urlopen(urllib.request.Request(f"{API}/{video_id}/thumbnails?access_token={token}", data=cuerpo,
                                   method="POST", headers={"Content-Type": f"multipart/form-data; boundary={limite}"}), timeout=120)
            return
        except urllib.error.HTTPError as e:
            error = f"{e.code}: {e.read()[:200]}"
    print(f"aviso: Facebook no aceptó la portada ({error})")


def enlace_oculto(token, video):
    """Sube el video a la página de Facebook SIN publicarlo (nadie lo ve) y devuelve su enlace directo al mp4."""
    yo = cuenta(token)
    limite = "----publicador" + str(int(time.time()))
    cuerpo = (f"--{limite}\r\nContent-Disposition: form-data; name=\"published\"\r\n\r\nfalse\r\n"
              f"--{limite}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"video.mp4\"\r\n"
              f"Content-Type: video/mp4\r\n\r\n").encode() + open(video, "rb").read() + f"\r\n--{limite}--\r\n".encode()
    v = pedir("POST", f"https://graph-video.facebook.com/v26.0/{yo['id']}/videos?access_token={token}", cuerpo=cuerpo,
              cabeceras={"Content-Type": f"multipart/form-data; boundary={limite}"})
    for _ in range(30):   # Facebook tarda un poco en dejar listo el enlace
        time.sleep(10)
        fuente = pedir("GET", f"{API}/{v['id']}?fields=source&access_token={token}").get("source")
        if fuente:
            print("aviso: Instagram recibe el video por enlace")
            return fuente
    raise ErrorMeta("Facebook no entregó el enlace del video oculto para Instagram.")


def enlace_portada(token, archivo):
    """Instagram pide la portada como enlace: se sube como foto OCULTA (sin publicar) a la página y se usa su enlace."""
    yo = cuenta(token)
    limite = "----publicador" + str(int(time.time()))
    cuerpo = (f"--{limite}\r\nContent-Disposition: form-data; name=\"published\"\r\n\r\nfalse\r\n"
              f"--{limite}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"portada.jpg\"\r\n"
              f"Content-Type: image/jpeg\r\n\r\n").encode() + open(archivo, "rb").read() + f"\r\n--{limite}--\r\n".encode()
    f = pedir("POST", f"{API}/{yo['id']}/photos?access_token={token}", cuerpo=cuerpo,
              cabeceras={"Content-Type": f"multipart/form-data; boundary={limite}"})
    imagenes = pedir("GET", f"{API}/{f['id']}?fields=images&access_token={token}").get("images") or []
    return max(imagenes, key=lambda i: i.get("width", 0))["source"]


def instagram(token, video, texto, ligero=False, portada=None, prueba=None):
    """prueba = "auto" o "manual": Reel de prueba (Trial Reel). Instagram lo muestra solo a gente que no te sigue;
    con "auto" lo comparte con tus seguidores si le va bien en 72 horas, con "manual" decides tú en la app."""
    ig = (cuenta(token).get("instagram_business_account") or {}).get("id")
    if not ig:
        raise ErrorMeta("La página no tiene un Instagram profesional conectado.")
    try:   # siempre liviano para Instagram (primer intento 3,5 Mbps; reintentos 2,5 Mbps)
        video = version_ligera(video, "2500k" if ligero else "3500k")
    except Exception as e:   # si ffmpeg falla, va el original
        print(f"aviso: no pude hacer la versión liviana ({e}); va el video original")
    extra = {}
    if portada:
        try:
            extra["cover_url"] = enlace_portada(token, portada)
        except Exception as e:   # sin portada igual se publica
            print(f"aviso: no pude preparar la portada para Instagram ({e})")
    feed = {"share_to_feed": "true"}
    if prueba:   # Reel de prueba: sin share_to_feed (con share_to_feed=true Instagram lo publica como Reel normal)
        extra["trial_params"] = json.dumps({"graduation_strategy": "SS_PERFORMANCE" if prueba == "auto" else "MANUAL"})
        feed = {}
        print(f"Instagram: Reel de prueba ({extra['trial_params']})")
    intentos = 8   # Meta rechaza al azar la subida de videos de más de ~15 s (dic 2026: el mismo video cortado a 15 y 40 s
    # entró y a 30 y 50 s no; probado con diagnostico_ig.txt). Cada intento es como tirar una moneda: se insiste varias veces.
    c = None
    if prueba or casillero.disponible():
        # TODO Instagram va por enlace (video_url) desde el casillero de Google Cloud (redes/casillero.py): el bucket
        # privado da un enlace que vence en 1 hora y el video se borra apenas Instagram lo baja.
        # - Reel de prueba: Meta IGNORA trial_params si el video se sube por partes (pasó 15-dic-2026), así que el
        #   Reel de prueba va SIEMPRE por enlace. Meta rechaza sus propios enlaces fbcdn (16-dic: 14 de 14).
        # - Reel normal: si el casillero falla, se usa el método de antes (subida por partes) como respaldo.
        # Con enlace, el rechazo al azar de Meta (2207076) llega al PROCESAR: se reintenta el contenedor entero.
        try:
            c = por_casillero(token, ig, video, texto, {**feed, **extra}, 5 if prueba else 3)
            intentos = 0   # el bucle de abajo (subida por partes) no corre
        except (casillero.SinCasillero, ErrorMeta) as e:
            if prueba:
                raise
            print(f"aviso: el casillero no resultó ({' '.join(str(e).split())[:200]}); va la subida por partes de antes")
    for n in range(intentos):
        c = pedir("POST", f"{API}/{ig}/media", {"media_type": "REELS", "upload_type": "resumable", "caption": texto,
                                               "access_token": token, **feed, **extra})
        try:
            subir(c["uri"], token, video)
            break
        except ErrorMeta as e:
            print(f"aviso: Instagram rechazó la subida ({e})")
            if n == intentos - 1:   # (el plan B del video oculto de Facebook se sacó: Meta rechaza enlaces fbcdn)
                raise
            print(f"reintento {n + 2} de {intentos} en 45 s")
            time.sleep(45)
    if intentos:   # (por el casillero ya se esperó el proceso)
        esperar_proceso(token, c["id"])
    ident = publicar_contenedor(token, ig, c["id"], texto)
    if prueba:
        revisar_prueba(token, ident)
    return ident


def esperar_proceso(token, contenedor):
    for _ in range(60):   # Instagram procesa el video (hasta ~10 min)
        s = pedir("GET", f"{API}/{contenedor}?fields=status_code,status&access_token={token}")
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") == "ERROR":
            raise ErrorMeta(f"Instagram no pudo procesar el video: {s.get('status')}")
        time.sleep(10)
    raise ErrorMeta("Instagram tardó demasiado en procesar el video.")


def por_casillero(token, ig, video, texto, extra, intentos):
    """Sube el video al casillero y crea el contenedor de Instagram con ese enlace; espera que Instagram lo procese."""
    enlace, ruta = casillero.subir(video)
    try:
        for n in range(intentos):   # cada intento puede tardar varios minutos procesando; la corrida tiene 45 min
            try:
                c = pedir("POST", f"{API}/{ig}/media", {"media_type": "REELS", "video_url": enlace, "caption": texto,
                                                       "access_token": token, **extra})
                esperar_proceso(token, c["id"])
                return c
            except ErrorMeta as e:
                if n == intentos - 1:
                    raise
                print(f"aviso: Instagram rechazó el video del casillero ({e}); reintento {n + 2} de {intentos} en 45 s")
                time.sleep(45)
    finally:   # Instagram ya lo bajó (o se rindió): el video sale del casillero
        casillero.borrar(ruta)


def publicar_contenedor(token, ig, contenedor, texto=""):
    """media_publish. Ojo (16-dic): Meta respondió 500 "unexpected error" PERO el Reel sí quedó publicado; la corrida
    siguiente creó otro contenedor y salió REPETIDO. Por eso, ante cualquier error, primero se pregunta si el contenedor
    ya quedó PUBLISHED y, si es así, se busca el id del Reel en vez de volver a publicar."""
    for n in range(3):
        try:
            return pedir("POST", f"{API}/{ig}/media_publish", {"creation_id": contenedor, "access_token": token})["id"]
        except ErrorMeta as e:
            time.sleep(20)
            ya = ya_publicado(token, ig, contenedor, texto)
            if ya:
                print(f"aviso: Meta respondió error al publicar, pero el Reel SÍ quedó publicado ({ya}); no se repite")
                return ya
            if n == 2 or "is_transient\":true" not in str(e).replace(" ", ""):
                raise
            print(f"aviso: Meta falló al publicar ({' '.join(str(e).split())[:150]}); reintento en 30 s")
            time.sleep(30)


def ya_publicado(token, ig, contenedor, texto):
    """Devuelve el id del Reel si el contenedor ya quedó publicado (status_code PUBLISHED), si no None."""
    try:
        s = pedir("GET", f"{API}/{contenedor}?fields=status_code&access_token={token}")
    except ErrorMeta:
        return None
    if s.get("status_code") != "PUBLISHED":
        return None
    try:
        ultimos = pedir("GET", f"{API}/{ig}/media?fields=id,caption&limit=10&access_token={token}").get("data") or []
    except ErrorMeta:
        ultimos = []
    for m in ultimos:
        if (m.get("caption") or "").strip()[:60] == (texto or "").strip()[:60]:
            return m["id"]
    return f"publicado (contenedor {contenedor})"


def revisar_prueba(token, ident):
    """Un Reel de prueba NO se comparte con los seguidores (is_shared_to_feed = false). Si Instagram lo dejó como Reel
    normal (true), se borra al tiro para que no lo vean los seguidores y se avisa con NoQuedoDePrueba."""
    time.sleep(5)
    try:
        en_feed = pedir("GET", f"{API}/{ident}?fields=is_shared_to_feed,media_product_type&access_token={token}")
    except ErrorMeta as e:
        print(f"aviso: no pude revisar si quedó como Reel de prueba ({e})")
        return
    print(f"Instagram: revisión del Reel de prueba → {json.dumps(en_feed)}")
    if en_feed.get("is_shared_to_feed") is not True:
        return
    try:
        pedir("DELETE", f"{API}/{ident}?access_token={token}")
        borrado = "y lo borré al tiro"
    except ErrorMeta as e:
        borrado = f"y NO lo pude borrar ({' '.join(str(e).split())[:150]}): bórralo a mano en la app"
    raise NoQuedoDePrueba(f"Instagram lo publicó como Reel normal (no de prueba) {borrado}. id {ident}")


def diagnostico_instagram(token, video):
    """Sube el video a Instagram como BORRADOR (nunca se publica: no se llama a media_publish) y devuelve qué dice Meta.
    Sirve para saber si Instagram rechaza la cuenta entera o solo ciertos videos (error 2207076)."""
    ig = (cuenta(token).get("instagram_business_account") or {}).get("id")
    if not ig:
        return "la página no tiene Instagram"
    c = pedir("POST", f"{API}/{ig}/media", {"media_type": "REELS", "upload_type": "resumable", "caption": "prueba",
                                           "share_to_feed": "false", "access_token": token})
    try:
        subir(c["uri"], token, video)
    except ErrorMeta as e:
        return f"rechazó la subida al instante ({' '.join(str(e).split())[:200]})"
    for _ in range(60):
        try:   # copyright_check_status: si Meta revisa derechos de autor del audio/video (no siempre existe)
            s = pedir("GET", f"{API}/{c['id']}?fields=status_code,status,copyright_check_status&access_token={token}")
        except ErrorMeta:
            s = pedir("GET", f"{API}/{c['id']}?fields=status_code,status&access_token={token}")
        if s.get("status_code") in ("FINISHED", "ERROR"):
            cc = s.get("copyright_check_status")
            return f"{s.get('status_code')} {s.get('status') or ''}".strip() + (f" · derechos de autor: {json.dumps(cc)}" if cc else "")
        time.sleep(10)
    return "sigue procesando después de 10 min"
