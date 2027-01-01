"""PUBLICADOR · revisa la cola y sube a su hora lo que toca (lo corre .github/workflows/publicar.yml cada hora).
  python publicar.py            → publica lo que ya le tocó
  python publicar.py --prueba   → muestra la cola y revisa las claves, sin publicar nada

La cola es una planilla de Google tuya (variable HOJA_COLA), pestaña "cola", una fila por video:
  A página · B fecha · C hora · D video (link de Drive) · E texto · F portada (link, opcional)
  G estado y H detalle → los escribe el sistema; no los toques. I prueba (auto/manual), J redes y K cámara rápida
  (ej. "0:41-0:47 x3"), opcionales.
  Además de "cola" se lee "cola-biophilia" (misma forma), para que Biophilia tenga su cola aparte (ver COLAS).
Las páginas se configuran en la pestaña "paginas" de esa misma planilla (ver config.py). Los videos quedan
privados en tu Drive: nadie más los ve. Además revisa los *releases* de los repos privados de las páginas que
arman su contenido solas (columna "repo" de la pestaña paginas, secreto LLAVE_REPOS; ver redes/github.py).
Cada red se anota antes de subir y se marca apenas sale, así un reintento nunca la repite (ver aclarar_a_medias). Si una red falla, las otras salen igual y la
que falló se reintenta cada hora con una versión más liviana; a la 3.ª vuelta llega un aviso y a las 24 h se deja.
Las claves vienen todas juntas en la variable SECRETOS (JSON); cada página dice en su archivo cuál usa."""
import datetime, json, os, re, shutil, sys, time, urllib.request
from zoneinfo import ZoneInfo
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from redes import ganchos, google, meta, rapido, youtube
from redes import github as gh_repos
import config, metricas, resumen

ZONA = ZoneInfo(os.environ.get("ZONA_HORARIA") or "America/Santiago")   # la hora de la planilla es de esta zona
VENCE_HORAS = 24
# YouTube por adelantado: lo que sale en las próximas YT_ANTES_HORAS se sube antes, privado y con la hora de
# publicación puesta (YouTube lo publica solo). Así no depende de que la llave siga viva a esa hora y el video ya no
# queda solo en Drive/GitHub. Máximo YT_ANTES_POR_VUELTA en la primera corrida de cada hora, para no gastar de golpe el cupo diario de subidas.
# YT_ANTES_HORAS=0 lo apaga. Una página puede pedir más anticipación en la columna K de la pestaña "paginas".
YT_ANTES_HORAS = float(os.environ.get("YT_ANTES_HORAS") or 72)
YT_ANTES_POR_VUELTA = int(os.environ.get("YT_ANTES_POR_VUELTA") or 1)
_yt_antes = {"hechos": 0}
GANCHO_B = "gancho-b.mp4"   # segundo comienzo del mismo video, adjunto al release: solo Facebook lo usa (ver probar_ganchos)
GANCHOS_MINUTOS = float(os.environ.get("GANCHOS_MINUTOS") or 120)   # cuánto dura la prueba (Facebook acepta de 30 min a 7 días)
REPO = os.environ.get("GITHUB_REPOSITORY", "")
TOKEN_GH = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN", "")
SECRETOS = {k: v.strip() if isinstance(v, str) else v for k, v in json.loads(os.environ.get("SECRETOS") or "{}").items()}  # sin espacios pegados por error
HOJA = os.environ.get("HOJA_COLA", "").strip()
PRUEBA = "--prueba" in sys.argv
COLA = "cola"
# Pestañas de cola: "cola" (videojuegos y el resto) y una por página que la quiera aparte (mismas columnas A-I + J redes).
# Una pestaña que no existe se salta sin error.
COLAS = ["cola", "cola-biophilia"]
PAGINAS, REPOS, OTROS = {}, [], []   # se llenan en main() con config.cargar()


def gh(metodo, ruta, datos=None):
    r = urllib.request.Request(f"https://api.github.com/repos/{REPO}{ruta}", method=metodo,
                               data=json.dumps(datos).encode() if datos is not None else None,
                               headers={"Authorization": f"Bearer {TOKEN_GH}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(r, timeout=60) as resp:
        return json.loads(resp.read() or b"null")


def avisar(titulo, texto):
    """Un aviso (issue) en este repo: llega al celular por la app de GitHub."""
    if not PRUEBA:
        gh("POST", "/issues", {"title": titulo, "body": texto})


def pagina(nombre):
    return PAGINAS.get(nombre.strip().lower())


def cargar_config(token=None):
    global PAGINAS, REPOS, OTROS
    leer = (lambda rango: google.leer(token, HOJA, rango)) if token and HOJA else None
    PAGINAS, REPOS, OTROS = config.cargar(leer)


def cuando(fecha, hora):
    """Fecha y hora de la planilla → momento en la zona horaria (ZONA_HORARIA). Acepta 2026-10-28, 28-10-2026, 28/10/2026 o 28/10."""
    f = fecha.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", f)
    if m:
        a, me, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?", f)
        if not m:
            raise ValueError(f"no entiendo la fecha '{fecha}'")
        d, me = int(m.group(1)), int(m.group(2))
        a = int(m.group(3) or datetime.date.today().year)
        a += 2000 if a < 100 else 0
    h = re.match(r"(\d{1,2})[:.](\d{2})", hora.strip())
    if not h:
        raise ValueError(f"no entiendo la hora '{hora}'")
    return datetime.datetime(a, me, d, int(h.group(1)), int(h.group(2)), tzinfo=ZONA)


def acceso_google(secreto="GOOGLE_REFRESH"):
    # YouTube puede usar otro proyecto de Google (uno ya aprobado por YouTube, así los videos salen públicos):
    # YT_CLIENT_ID / YT_CLIENT_SECRET. Si no están, usa el mismo cliente que Drive y la planilla.
    cliente = "YT_CLIENT" if secreto.startswith("YT_") and SECRETOS.get("YT_CLIENT_ID") else "GOOGLE_CLIENT"
    if not (SECRETOS.get(f"{cliente}_ID") and SECRETOS.get(secreto)):
        raise RuntimeError(f"Falta conectar Google ({cliente}_ID, {cliente}_SECRET y {secreto}).")
    return google.acceso(SECRETOS[f"{cliente}_ID"], SECRETOS[f"{cliente}_SECRET"], SECRETOS[secreto])


def publicar_en(red, pag, video, texto, portada, ligero, prueba=None, yt=None, publicar_el=None):
    if red in ("facebook", "instagram"):
        token = SECRETOS.get(pag["meta"])
        if not token:
            raise RuntimeError(f"Falta la clave {pag['meta']} en los secretos del repo.")
        if red == "facebook":
            return meta.facebook(token, video, texto, portada)
        return meta.instagram(token, video, texto, ligero, portada, prueba)
    if red == "youtube":
        titulo = texto.strip().splitlines()[0] if texto.strip() else pag["nombre"]
        yt = yt or {}   # opcional en la marca: "youtube": {"titulo", "descripcion", "etiquetas"} solo para YouTube
        titulo, texto = yt.get("titulo") or titulo, yt.get("descripcion") or texto
        acceso = acceso_google(pag["youtube"])
        ident = youtube.subir(acceso, video, titulo, texto, pag.get("youtube_privacidad", "public"), yt.get("etiquetas"),
                              publicar_el=publicar_el)
        if portada:   # 18-nov: antes YouTube quedaba con la miniatura automática aunque el video trajera portada
            try:
                youtube.poner_portada(acceso, ident, portada)
            except Exception as ex:   # el video ya está arriba: solo se avisa (p. ej. canal sin verificar con teléfono)
                print(f"  ⚠ youtube: no pude poner la portada ({' '.join(str(ex).split())[:150]})")
        return ident
    raise RuntimeError(f"No conozco la red '{red}'.")


class Fila:
    """Un video de la planilla (cola hecha a mano). n = número de fila (la 1 son los títulos)."""
    def __init__(self, token, n, fila, pestana=COLA):
        fila = (fila + [""] * 11)[:11]
        self.token, self.n, self.pestana = token, n, pestana
        self.nombre, self.fecha, self.hora, self.video, self.texto, self.portada, self.resumen, self.detalle, prueba, redes, arreglo = fila
        # columna I (opcional): "auto" o "manual" = Reel de prueba en Instagram (solo lo ven no seguidores)
        self.prueba = prueba.strip().lower() if prueba.strip().lower() in ("auto", "manual") else None
        # columna J (opcional): solo algunas redes de la página, separadas por coma (ej. "instagram")
        self.redes = [r.strip().lower() for r in redes.split(",") if r.strip()] or None
        # columna K (opcional): cámara rápida, ej. "0:41-0:47 x3"; se le hace al video de Drive antes de publicarlo (ver arreglar)
        self.arreglo = arreglo.strip()
        self.etiqueta = f"fila {n}" if pestana == COLA else f"{pestana} fila {n}"
        self.vacia = not self.nombre.strip() or not self.video.strip()
        self.estado = json.loads(self.detalle) if self.detalle.strip().startswith("{") else {}

    def guardar(self, resumen):
        nuevo = json.dumps(self.estado, ensure_ascii=False)
        if (resumen, nuevo) != (self.resumen, self.detalle or "{}"):   # solo si cambió algo
            google.escribir(self.token, HOJA, f"'{self.pestana}'!G{self.n}:H{self.n}", [[resumen, nuevo]])
            self.resumen, self.detalle = resumen, nuevo

    def bajar(self, carpeta):
        archivo = os.path.join(carpeta, "video.mp4")
        if not os.path.exists(archivo):
            google.bajar(self.token, google.id_drive(self.video), archivo)
        portada = None
        if self.portada.strip():
            portada = google.bajar(self.token, google.id_drive(self.portada), os.path.join(carpeta, "portada.jpg"))
        return archivo, portada

    def limpiar(self):
        # ya salió en todas sus redes: el video (y su portada) van a la papelera de Drive para no llenarlo
        for link in (self.video, self.portada):
            if link.strip():
                google.a_papelera(self.token, google.id_drive(link))


class Lanzamiento:
    """Un video guardado como release en el repo privado de una página (contenido que se arma solo; sin Drive)."""
    def __init__(self, llave, repo, rel):
        self.llave, self.repo, self.id = llave, repo, rel["id"]
        self.marca, self.texto = gh_repos.leer_marca(rel.get("body"))
        self.vacia = self.marca is None or rel.get("draft")
        m = self.marca or {}
        self.nombre, self.fecha, self.hora = m.get("pagina", ""), m.get("fecha", ""), m.get("hora", "")
        self.estado = m.get("estado") or {}
        self.prueba = m.get("prueba")   # opcional: "auto" o "manual" = Reel de prueba en Instagram (solo lo ven no seguidores)
        self.youtube = m.get("youtube")   # opcional: {"titulo", "descripcion", "etiquetas"} distintos para YouTube
        self.redes = m.get("redes")   # opcional: solo algunas redes de la página (p. ej. ["youtube"] para videos que ya salieron en Facebook)
        self.resumen = rel.get("name") or ""
        self.titulo = m.get("titulo") or f"{self.nombre} · {self.fecha} {self.hora}"
        self.etiqueta = f"{repo.split('/')[-1]} {rel.get('tag_name')}"
        self.archivos = rel.get("assets") or []
        # 2 ganchos: solo si el release trae el segundo video; "ganchos": {"a", "b"} en la marca dice qué frase abre cada uno
        self.ganchos = (m.get("ganchos") or {}) if any(a["name"] == GANCHO_B for a in self.archivos) else None
        self.cuerpo = rel.get("body") or ""

    def guardar(self, resumen):
        nombre = f"{resumen} · {self.titulo}"[:250]
        cuerpo = gh_repos.poner_marca(self.texto, {**self.marca, "estado": self.estado})
        if (nombre, cuerpo) != (self.resumen, self.cuerpo):   # solo si cambió algo
            gh_repos.editar(self.llave, self.repo, self.id, name=nombre, body=cuerpo)
            self.resumen, self.cuerpo = nombre, cuerpo

    def _archivo(self, *extensiones):
        return next((a for a in self.archivos if a["name"].lower().endswith(extensiones) and a["name"] != GANCHO_B), None)

    def bajar_gancho_b(self, carpeta):
        """El mismo video con el segundo gancho, o None si el release no lo trae."""
        otro = next((a for a in self.archivos if a["name"] == GANCHO_B), None)
        return gh_repos.bajar(self.llave, self.repo, otro["id"], os.path.join(carpeta, GANCHO_B)) if otro else None

    def bajar(self, carpeta):
        video = self._archivo(".mp4", ".mov")
        if not video:
            raise RuntimeError("el release no tiene video (.mp4)")
        archivo = os.path.join(carpeta, "video.mp4")
        if not os.path.exists(archivo):
            gh_repos.bajar(self.llave, self.repo, video["id"], archivo)
        portada = self._archivo(".jpg", ".jpeg", ".png")
        if portada:
            portada = gh_repos.bajar(self.llave, self.repo, portada["id"], os.path.join(carpeta, "portada.jpg"))
        return archivo, portada

    def limpiar(self):
        # ya salió: se borra el video adjunto para no llenar GitHub (el release queda como registro, con su texto)
        for a in self.archivos:
            gh_repos.borrar_archivo(self.llave, self.repo, a["id"])


def dias_en_pausa():
    """Fechas de pausa.txt (AAAA-MM-DD): esos días no se publica nada."""
    try:
        with open(os.path.join(AQUI, "pausa.txt"), encoding="utf-8") as f:
            return {l.split("#")[0].strip() for l in f if l.split("#")[0].strip()}
    except FileNotFoundError:
        return set()


PAUSA = dias_en_pausa()


def revisar(item, ahora):
    """Un video de la cola (Fila o Lanzamiento): lo publica si ya le tocó y anota cómo le fue."""
    if item.vacia or item.estado.get("listo") or item.estado.get("vencido"):
        return
    if item.resumen.strip().startswith("⛔"):   # frenado (a mano o con "frenar" en el aviso): no se publica
        print(f"· {item.etiqueta}: frenado, no se publica")
        sacar_de_youtube(item)
        return
    estado = item.estado
    guardar = (lambda resumen: None) if PRUEBA else item.guardar

    pag = pagina(item.nombre)
    if pag and getattr(item, "redes", None):
        if isinstance(item, Fila):   # columna J manda: puede pedir una red que la página no tiene encendida (ej. instagram)
            pag = {**pag, "redes": [x for x in item.redes if x in ("facebook", "instagram", "youtube")]}
        else:
            pag = {**pag, "redes": [x for x in pag["redes"] if x in item.redes]}
    try:
        momento = cuando(item.fecha, item.hora)
    except ValueError as e:
        print(f"· {item.etiqueta}: {e}")
        guardar(f"⚠️ {e}")
        return
    if not pag:
        print(f"· {item.etiqueta}: no existe la página '{item.nombre}'")
        guardar(f"⚠️ no existe la página '{item.nombre}'")
        return
    if f"{momento:%Y-%m-%d}" in PAUSA:
        print(f"· {item.etiqueta}: el {momento:%d/%m} es día de pausa (pausa.txt), no se publica")
        guardar(f"⏸️ no sale: el {momento:%d/%m} es día de pausa (cámbiale la fecha si quieres que salga)")
        return
    aclarar_a_medias(item, pag, guardar)
    hechas = set(estado.get("hechas", []))
    faltan = [r for r in pag["redes"] if r not in hechas]
    print(f"· {item.etiqueta}: {item.nombre} {momento:%d/%m %H:%M} · falta: {', '.join(faltan)}")
    if ahora < momento:
        mover_en_youtube(item, pag, momento, ahora)
        if "youtube" in faltan and not PRUEBA and pag.get("youtube") and YT_ANTES_HORAS > 0 \
                and momento - ahora <= datetime.timedelta(hours=pag.get("yt_antes_horas", YT_ANTES_HORAS)) \
                and momento - ahora > datetime.timedelta(minutes=20) and _yt_antes["hechos"] < YT_ANTES_POR_VUELTA and ahora.minute < 15:   # 1 vuelta por hora
            youtube_antes(item, pag, momento, guardar)
            hechas = set(estado.get("hechas", []))
            if set(pag["redes"]) <= hechas:   # solo iba a YouTube: ya quedó listo allá
                estado["listo"] = True
                guardar(f"✅ subido a YouTube, sale solo el {momento:%d/%m} a las {momento:%H:%M}")
                try:
                    item.limpiar()
                except Exception as ex:
                    print(f"  (no se pudo borrar el video ya subido: {' '.join(str(ex).split())[:150]})")
                return
        extra = " (YouTube ya programado)" if estado.get("yt_programado") else ""
        guardar(f"🕒 en cola para el {momento:%d/%m} a las {momento:%H:%M}{extra}")
        return
    prueba_ab = estado.get("ab") or {}
    if "facebook" in faltan and prueba_ab.get("id") and not PRUEBA:   # hay una prueba de 2 ganchos andando
        faltan = [r for r in faltan if r != "facebook"]
        if terminar_ganchos(item, pag, prueba_ab, ahora):
            hechas.add("facebook")
            estado["hechas"] = sorted(hechas)
            estado.pop("error", None)
        if not faltan:
            cerrar(item, pag, hechas, ahora, guardar)
            return
    if ahora > momento + datetime.timedelta(hours=VENCE_HORAS):
        estado["vencido"] = True
        avisar(f"⚠️ {pag['nombre']}: no salió en {', '.join(faltan)}",
               f"El video ({item.etiqueta}, {momento:%d/%m %H:%M}) no se pudo subir a {', '.join(faltan)} en 24 horas; "
               f"ya no lo intento.\n\nÚltimo error: `{estado.get('error', 'sin detalle')}`")
        guardar(f"⚠️ no salió en {', '.join(faltan)}" + (f" (sí en {', '.join(sorted(hechas))})" if hechas else ""))
        return
    if PRUEBA:
        print(f"  (prueba) ahora se publicaría en: {', '.join(faltan)}")
        return
    carpeta = os.path.join(AQUI, "bajados", re.sub(r"[^\w.-]", "_", item.etiqueta))
    os.makedirs(carpeta, exist_ok=True)
    archivo, portada_archivo = item.bajar(carpeta)
    for red in faltan:
        if red == "facebook" and probar_ganchos(item, pag, archivo, portada_archivo, carpeta, ahora, guardar):
            continue   # Facebook está probando los 2 ganchos y publica el ganador
        estado["subiendo"] = red
        guardar("⏳ subiendo…")   # se anota ANTES de subir: si no se puede guardar, tampoco se publica
        try:
            ident = publicar_en(red, pag, archivo, item.texto, portada_archivo, ligero=estado.get("intentos", 0) > 0,
                                prueba=getattr(item, "prueba", None), yt=getattr(item, "youtube", None))
            hechas.add(red)
            estado.setdefault("ids", {})[red] = str(ident)   # sirve para cambiarle la portada después (portadas.json)
            print(f"  ✅ {red}: publicado ({ident})")
        except meta.NoQuedoDePrueba as ex:   # no se reintenta: volvería a salir como Reel normal
            estado["error"] = f"{red}: {ex}"
            estado["vencido"] = True
            estado.pop("subiendo", None)
            print(f"  ⛔ {estado['error']}")
            avisar(f"⛔ {pag['nombre']}: el Reel de prueba salió como Reel normal", f"{item.etiqueta}: {ex}")
            estado["hechas"] = sorted(hechas)
            guardar(f"⛔ no quedó como Reel de prueba ({ex})"[:200])
            return
        except Exception as ex:
            estado["error"] = f"{red}: {' '.join(str(ex).split())[:300]}"
            print(f"  ⏳ {estado['error']}")
        estado["hechas"] = sorted(hechas)
        estado.pop("subiendo", None)
        guardar("⏳ subiendo…")   # se guarda red por red: si algo se corta, lo que ya salió no se repite
    cerrar(item, pag, hechas, ahora, guardar)


def cerrar(item, pag, hechas, ahora, guardar):
    """Después de intentar cada red: ✅ si ya salió en todas, 🧪 si Facebook aún prueba los ganchos, ⏳ si algo falló."""
    estado = item.estado
    if set(pag["redes"]) <= hechas:
        estado["listo"] = True
        dudas = estado.get("dudas", [])
        guardar(f"✅ publicado en {', '.join(pag['redes'])} ({ahora:%d/%m %H:%M})" + ganador_txt(estado)
                + (f" · revisa si salió en {', '.join(dudas)}" if dudas else ""))
        if dudas:   # no se sabe si salió: se conserva el video por si hay que subirlo a mano
            return
        try:
            item.limpiar()
        except Exception as ex:
            print(f"  (no se pudo borrar el video ya publicado: {' '.join(str(ex).split())[:150]})")
    elif probando_ganchos(estado) and set(pag["redes"]) - hechas == {"facebook"}:
        fin = datetime.datetime.fromtimestamp(estado["ab"]["fin"], ZONA)
        guardar(f"🧪 Facebook prueba 2 ganchos hasta las {fin:%H:%M}"
                + (f" · ya salió en {', '.join(sorted(hechas))}" if hechas else ""))
    else:
        estado["intentos"] = estado.get("intentos", 0) + 1
        if estado["intentos"] == 3:
            avisar(f"⏳ {pag['nombre']}: problemas para subir un video ({item.etiqueta})",
                   f"Lo sigo intentando solo cada hora; no tienes que hacer nada.\n\nError: `{estado.get('error')}`")
        guardar(f"⏳ reintento cada hora ({estado.get('error', '')[:80]})"
                + (f" · ya salió en {', '.join(sorted(hechas))}" if hechas else ""))


def probando_ganchos(estado):
    ab = estado.get("ab") or {}
    return bool(ab.get("id")) and not ab.get("ganador")


def ganador_txt(estado):
    ab = estado.get("ab") or {}
    return f" · ganó el gancho {ab['ganador'].upper()}" if ab.get("ganador") else ""


def probar_ganchos(item, pag, video, portada, carpeta, ahora, guardar):
    """Si el release trae un segundo gancho, sube los 2 videos a Facebook como borrador y crea la prueba A/B. Devuelve
    True si la prueba quedó andando. Si algo falla devuelve False y el video sale normal, con el gancho de siempre."""
    estado = item.estado
    if getattr(item, "ganchos", None) is None or es_descartada(estado):
        return False
    token = SECRETOS.get(pag["meta"])
    ab = estado.setdefault("ab", {})
    try:
        if not token or not ganchos.tiene_permiso(token):
            raise RuntimeError(f"a la llave le falta el permiso {ganchos.PERMISO}")
        yo = meta.cuenta(token)["id"]
        if not ab.get("b"):
            segundo = item.bajar_gancho_b(carpeta)
            ab["a"] = ganchos.borrador(token, yo, video, item.texto, portada)
            ab["b"] = ganchos.borrador(token, yo, segundo, item.texto, portada)
            guardar("🧪 preparando la prueba de 2 ganchos…")   # si la corrida se corta, la siguiente sigue con estos mismos
        else:   # la vuelta anterior se cortó: puede que la prueba ya exista
            ab["id"] = ganchos.buscar(token, yo, ab["a"], ab["b"])
        if not ab.get("id"):
            try:
                ab["id"] = ganchos.crear(token, yo, item.titulo, ab["a"], ab["b"], GANCHOS_MINUTOS)
            except Exception as ex:
                if ganchos.rechazo_claro(ex):
                    raise
                print(f"  (Facebook no contestó bien al crear la prueba: {' '.join(str(ex).split())[:150]})")
                time.sleep(20)
                try:
                    ab["id"] = ganchos.buscar(token, yo, ab["a"], ab["b"])   # ¿la creó igual?
                except Exception:
                    ab["id"] = None
                if not ab["id"]:
                    ab["dudosas"] = ab.get("dudosas", 0) + 1
                    if ab["dudosas"] >= 3:
                        raise
                    # no se sabe si existe: publicar ahora podría dejar el video dos veces. La vuelta siguiente la busca otra vez
                    estado["error"] = "facebook: no contestó bien al crear la prueba de ganchos"
                    return True
    except Exception as ex:
        ab.pop("id", None)
        ab["fallo"] = " ".join(str(ex).split())[:200]
        print(f"  (sin prueba de ganchos, sale normal: {ab['fallo']})")
        for letra in ("a", "b"):
            if ab.get(letra):
                ganchos.borrar_borrador(token, ab[letra])
        return False
    ab["fin"] = int(ahora.timestamp() + GANCHOS_MINUTOS * 60)
    print("  🧪 facebook: prueba de 2 ganchos andando")
    guardar("🧪 Facebook está probando 2 ganchos")
    return True


def es_descartada(estado):
    return bool((estado.get("ab") or {}).get("fallo"))


def terminar_ganchos(item, pag, ab, ahora):
    """Mira cómo va la prueba. True cuando el ganador ya está publicado. Facebook lo publica solo al terminar; si una hora
    después no lo hizo, se publica desde aquí el mismo borrador (no sale repetido)."""
    if ahora.timestamp() < ab["fin"]:
        return False
    token = SECRETOS.get(pag["meta"])
    try:
        gana, numeros = ganchos.resultado(token, ab["id"], ab["a"], ab["b"])
        pasada = ahora.timestamp() > ab["fin"] + 3600
        if not gana and not pasada:
            return False
        gana = gana or "a"   # Facebook no declaró ganador: queda el de siempre
        if not ganchos.publicado(token, ab[gana]):
            if not pasada:
                return False
            ganchos.publicar_borrador(token, meta.cuenta(token)["id"], ab[gana], item.texto)
    except Exception as ex:
        item.estado["error"] = f"facebook (prueba de ganchos): {' '.join(str(ex).split())[:250]}"
        print(f"  ⏳ {item.estado['error']}")
        if ahora.timestamp() < ab["fin"] + 3 * 3600:
            return False
        item.estado["dudas"] = sorted(set(item.estado.get("dudas", [])) | {"facebook"})   # no se insiste más: podría repetirse
        avisar(f"⚠️ {pag['nombre']}: revisa si salió en facebook ({item.etiqueta})",
               "Terminó la prueba de 2 ganchos y no pude saber si Facebook publicó el ganador. Si no está en la página, "
               f"publícalo desde los borradores. El video sigue guardado en la cola.\n\nError: `{item.estado['error']}`")
        return True
    ab["ganador"], ab["numeros"] = gana, numeros
    item.estado.setdefault("ids", {})["facebook"] = ab[gana]
    print(f"  ✅ facebook: ganó el gancho {gana.upper()} ({ab[gana]}) · {json.dumps(numeros)}")
    return True


def aclarar_a_medias(item, pag, guardar):
    """La corrida anterior anotó que iba a subir a una red y nunca pudo guardar cómo le fue (GitHub o Google caídos, o
    corrida cortada). Puede que ya haya salido: no se sube otra vez, se avisa para revisarlo a mano."""
    estado = item.estado
    red = estado.get("subiendo")
    if not red:
        return
    print(f"· {item.etiqueta}: {red} quedó a medias en la corrida anterior; no se repite")
    if PRUEBA:
        return
    avisar(f"⚠️ {pag['nombre']}: revisa si salió en {red} ({item.etiqueta})",
           f"Al subir este video a {red} no pude guardar si salió o no. Para no publicarlo dos veces, no lo subo de nuevo.\n\n"
           f"- Si está en {red}: no hay que hacer nada.\n"
           f"- Si no está: súbelo a mano. El video sigue guardado en la cola.")
    estado.pop("subiendo")
    estado["hechas"] = sorted(set(estado.get("hechas", [])) | {red})
    estado["dudas"] = sorted(set(estado.get("dudas", [])) | {red})
    guardar(f"⚠️ revisa si salió en {red}")


def arreglar(item):
    """Cámara rápida (columna K de la planilla): cambia el video de Drive por el arreglado, apenas se pide, para poder
    verlo antes de que salga. Devuelve False si falta hacerlo: así nunca se publica el video sin el arreglo."""
    texto, estado = getattr(item, "arreglo", ""), item.estado
    if not texto or item.vacia or estado.get("arreglado") == texto or estado.get("listo") or estado.get("vencido") \
            or estado.get("hechas") or item.resumen.strip().startswith("⛔"):
        return True
    if PRUEBA:
        print(f"· {item.etiqueta}: (prueba) falta la cámara rápida {texto}")
        return True
    if estado.get("arreglo_fallas", 0) >= 3:   # ya se avisó: espera a que alguien corrija la columna K o la borre
        return False
    carpeta = os.path.join(AQUI, "bajados", "arreglos")
    os.makedirs(carpeta, exist_ok=True)
    original, nuevo = os.path.join(carpeta, "original.mp4"), os.path.join(carpeta, "nuevo.mp4")
    try:
        ident = google.id_drive(item.video)
        if google.arreglo_hecho(item.token, ident) != texto:
            google.bajar(item.token, ident, original)
            rapido.acelerar(original, texto, nuevo)
            google.reemplazar(item.token, ident, nuevo, texto)
        estado["arreglado"] = texto
        estado.pop("arreglo_fallas", None)
        print(f"· {item.etiqueta}: cámara rápida lista ({texto})")
        item.guardar("✂️ cámara rápida lista")
        return True
    except Exception as ex:
        error = " ".join(str(ex).split())[:200]
        estado["arreglo_fallas"] = estado.get("arreglo_fallas", 0) + 1
        print(f"· {item.etiqueta}: no pude hacer la cámara rápida: {error}")
        if estado["arreglo_fallas"] == 3:
            avisar(f"⚠️ {item.nombre}: no pude hacer la cámara rápida ({item.etiqueta})",
                   f"El video no sale hasta arreglarlo. Pedido: `{texto}`\n\nError: `{error}`")
        item.guardar(f"⚠️ no pude hacer la cámara rápida ({error[:80]})")
        return False
    finally:
        for f in (original, nuevo):
            if os.path.exists(f):
                os.remove(f)


def youtube_antes(item, pag, momento, guardar):
    """Sube a YouTube antes de la hora, privado y programado para esa hora. Si falla, se reintenta en la vuelta
    siguiente (sin contar como intento fallido); a la hora de verdad se sube como siempre."""
    _yt_antes["hechos"] += 1
    estado = item.estado
    carpeta = os.path.join(AQUI, "bajados", re.sub(r"[^\w.-]", "_", item.etiqueta))
    os.makedirs(carpeta, exist_ok=True)
    try:
        archivo, portada = item.bajar(carpeta)
        estado["subiendo"] = "youtube"
        guardar("⏳ subiendo a YouTube por adelantado…")   # antes de subir: ver aclarar_a_medias
        ident = publicar_en("youtube", pag, archivo, item.texto, portada, ligero=False,
                            yt=getattr(item, "youtube", None), publicar_el=momento)
    except Exception as ex:
        estado.pop("subiendo", None)
        print(f"  (youtube por adelantado no resultó, se reintenta: {' '.join(str(ex).split())[:200]})")
        return
    estado["hechas"] = sorted(set(estado.get("hechas", [])) | {"youtube"})
    estado.setdefault("ids", {})["youtube"] = str(ident)
    estado.pop("subiendo", None)
    estado["yt_programado"] = f"{momento:%Y-%m-%d %H:%M}"
    print(f"  ✅ youtube: subido por adelantado ({ident}), sale solo el {momento:%d/%m %H:%M}")
    guardar(f"🕒 en cola para el {momento:%d/%m} a las {momento:%H:%M} (YouTube ya programado)")


def mover_en_youtube(item, pag, momento, ahora):
    """Si a un video ya programado en YouTube le cambiaron la fecha o la hora en la cola, se cambia también allá."""
    estado = item.estado
    vid = (estado.get("ids") or {}).get("youtube")
    nueva = f"{momento:%Y-%m-%d %H:%M}"
    if PRUEBA or not vid or not estado.get("yt_programado") or estado["yt_programado"] == nueva:
        return
    if cuando(*estado["yt_programado"].split()) <= ahora:   # ya salió en YouTube: no se toca
        return
    try:
        youtube.programar(acceso_google(pag["youtube"]), vid, momento)
        estado["yt_programado"] = nueva   # se guarda junto con el "🕒 en cola…" de revisar()
        print(f"  ✅ youtube: {vid} cambiado al {momento:%d/%m %H:%M}")
    except Exception as ex:
        print(f"  (no pude cambiar la hora en YouTube de {vid}, se reintenta: {' '.join(str(ex).split())[:150]})")


def sacar_de_youtube(item):
    """Un video frenado que ya estaba programado en YouTube: se deja privado allá para que no salga."""
    estado = item.estado
    vid = (estado.get("ids") or {}).get("youtube")
    if PRUEBA or not estado.get("yt_programado") or estado.get("yt_frenado") or not vid:
        return
    pag = pagina(item.nombre)
    try:
        youtube.dejar_privado(acceso_google(pag["youtube"]), vid)
        estado["yt_frenado"] = True
        print(f"  ⛔ youtube: {vid} quedó privado (no se publicará)")
        item.guardar("⛔ frenado (en YouTube quedó privado)")
    except Exception as ex:
        print(f"  (no pude dejar privado el video de YouTube {vid}: {' '.join(str(ex).split())[:150]})")


def probar_claves():
    """Revisa la llave de Meta y de YouTube de cada página. Devuelve las que no funcionan (para el resumen del día)."""
    malas = []
    for nombre, pag in sorted(PAGINAS.items()):
        if {"facebook", "instagram"} & set(pag["redes"]):
            token = SECRETOS.get(pag.get("meta", ""))
            if not token:
                print(f"{nombre}: falta el secreto {pag.get('meta')}")
                malas.append(f"{pag['nombre']} · Facebook/Instagram: falta el secreto {pag.get('meta')}")
            else:
                try:
                    yo = meta.cuenta(token)
                    ig = (yo.get("instagram_business_account") or {}).get("username", "sin Instagram")
                    print(f"{nombre}: clave de Meta OK · Facebook '{yo['name']}' · Instagram @{ig}")
                    try:
                        print(f"{nombre}: prueba de 2 ganchos en Facebook: "
                              + ("la llave puede" if ganchos.tiene_permiso(token) else f"a la llave le falta {ganchos.PERMISO}"))
                    except Exception as ex:
                        print(f"{nombre}: no pude ver los permisos de la llave ({' '.join(str(ex).split())[:150]})")
                    try:   # una llave de Meta mal sacada dura 1 hora: se avisa antes de que venza
                        fin = meta.vence(token)
                        if fin:
                            fin = datetime.datetime.fromtimestamp(fin, ZONA)
                            print(f"{nombre}: OJO, la clave de Meta vence el {fin:%d/%m %H:%M}")
                            if fin - datetime.datetime.now(ZONA) < datetime.timedelta(days=7):
                                malas.append(f"{pag['nombre']} · Facebook/Instagram: la llave {pag['meta']} vence el {fin:%d/%m a las %H:%M} "
                                             "(hay que sacar una que no venza: extenderla antes de pedir me/accounts)")
                        else:
                            print(f"{nombre}: la clave de Meta no vence")
                    except Exception as ex:
                        print(f"{nombre}: no pude ver cuándo vence la clave de Meta ({' '.join(str(ex).split())[:150]})")
                except Exception as ex:
                    print(f"{nombre}: la clave de Meta NO funciona ({ex})")
                    vencida = "expired" in str(ex) or "Session has" in str(ex)
                    malas.append(f"{pag['nombre']} · Facebook/Instagram: la llave {pag['meta']} "
                                 + ("venció" if vencida else f"no funciona (`{' '.join(str(ex).split())[:150]}`)"))
        if "youtube" in pag["redes"]:
            try:
                acceso = acceso_google(pag["youtube"])
                try:   # con el permiso de solo lectura (2-nov) también se ve a qué canal va y sus números
                    titulo, subs, vistas, videos = youtube.canal(acceso)
                    print(f"{nombre}: YouTube OK · canal '{titulo}' · {subs} suscriptores · {vistas} vistas · {videos} videos")
                except Exception:
                    print(f"{nombre}: YouTube OK (esta llave no tiene permiso para ver estadísticas: sácala de nuevo con autorizar_google.py --youtube)")
            except Exception as ex:
                print(f"{nombre}: YouTube NO funciona ({ex})")
                malas.append(f"{pag['nombre']} · YouTube: la llave {pag['youtube']} no funciona (`{' '.join(str(ex).split())[:150]}`)")
    return malas


def diagnostico_ig():
    """diagnostico_ig.txt, una línea por prueba (en "solo probar"; todo va a Instagram como BORRADOR, nunca se publica):
      mi-pagina                          → video de prueba de 5 s (¿falla la cuenta o el video?)
      mi-pagina dueño/repo etiqueta 15,30 → ese video cortado a 15 s, 30 s… (¿desde qué duración falla?)
      mi-pagina dueño/repo etiqueta      → el video de ese release en 4 versiones: tal cual (liviano), cortado a 59 s, con su imagen
                                           pero SIN sonido, y con su sonido pero imagen de prueba (¿es el audio o la imagen?)"""
    import subprocess
    archivo = os.path.join(AQUI, "diagnostico_ig.txt")
    if not os.path.exists(archivo):
        return
    carpeta = os.path.join(AQUI, "bajados", "diagnostico-ig")
    os.makedirs(carpeta, exist_ok=True)
    if not shutil.which("ffmpeg"):
        subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg > /dev/null", shell=True, check=True)

    def ff(*args):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)

    comun = ["-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", "30", "-maxrate", "3500k",
             "-bufsize", "7000k", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart"]
    for linea in [l.strip() for l in open(archivo, encoding="utf-8") if l.strip() and not l.startswith("#")]:
        nombre, *release = linea.split()
        pag = PAGINAS.get(nombre)
        if not pag or "instagram" not in pag["redes"]:
            print(f"diagnóstico IG {nombre}: no es una página con Instagram")
            continue
        pruebas = []
        try:
            if not release:
                v = os.path.join(carpeta, "prueba-5s.mp4")
                ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=5", "-f", "lavfi", "-i", "sine=f=440:r=48000:d=5", *comun, v)
                pruebas.append(("video de prueba 5 s", v))
            else:
                repo, etiqueta, *largos = release
                rel = gh_repos.pedir(SECRETOS.get("LLAVE_REPOS"), "GET", f"/repos/{repo}/releases/tags/{etiqueta}")
                mp4 = next((a for a in rel.get("assets", []) if a["name"].lower().endswith((".mp4", ".mov"))), None)
                if not mp4:
                    print(f"diagnóstico IG {etiqueta}: el release ya no tiene video")
                    continue
                orig = gh_repos.bajar(SECRETOS.get("LLAVE_REPOS"), repo, mp4["id"], os.path.join(carpeta, f"{etiqueta}.mp4"))
                base = os.path.join(carpeta, etiqueta)
                if largos:   # ej. "15,30,45": el video cortado a esos segundos (¿desde qué duración falla?)
                    for seg in largos[0].split(","):
                        ff("-i", orig, "-t", seg, *comun, f"{base}-{seg}s.mp4")
                        pruebas.append((f"{etiqueta} cortado a {seg} s", f"{base}-{seg}s.mp4"))
                else:
                    ff("-i", orig, *comun, f"{base}-tal-cual.mp4")
                    ff("-i", orig, "-t", "59", *comun, f"{base}-59s.mp4")
                    ff("-i", orig, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-shortest",
                       *comun, f"{base}-sin-sonido.mp4")
                    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30", "-i", orig, "-map", "0:v", "-map", "1:a", "-shortest",
                       *comun, f"{base}-solo-sonido.mp4")
                    pruebas += [(f"{etiqueta} tal cual", f"{base}-tal-cual.mp4"),
                                (f"{etiqueta} cortado a 59 s", f"{base}-59s.mp4"),
                                (f"{etiqueta} SIN sonido", f"{base}-sin-sonido.mp4"),
                                (f"{etiqueta} solo su sonido (imagen de prueba)", f"{base}-solo-sonido.mp4")]
        except Exception as ex:
            print(f"diagnóstico IG {nombre}: no pude preparar la prueba ({' '.join(str(ex).split())[:300]})")
            continue
        for titulo, v in pruebas:
            try:
                print(f"diagnóstico IG {nombre} ({titulo}, borrador sin publicar): "
                      f"{meta.diagnostico_instagram(SECRETOS[pag['meta']], v)}")
            except Exception as ex:
                print(f"diagnóstico IG {nombre} ({titulo}): error ({' '.join(str(ex).split())[:300]})")


def prueba_youtube():
    """Sube a cada canal un video de 3 s PRIVADO, con el nombre de la página en el título: así se ve en YouTube Studio
    que cada llave sube al canal correcto. No publica nada visible."""
    import subprocess
    video = os.path.join(AQUI, "bajados", "prueba-youtube.mp4")
    os.makedirs(os.path.dirname(video), exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x1b3a4b:s=1080x1920:d=3",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", video], check=True)
    cargar_config(acceso_google() if HOJA else None)
    for nombre, pag in sorted(PAGINAS.items()):
        if "youtube" not in pag["redes"]:
            continue
        try:
            ident = youtube.subir(acceso_google(pag["youtube"]), video, f"Prueba del publicador · {pag['nombre']} (bórralo)",
                                  "Video de prueba privado. Se puede borrar.", "private")
            print(f"{nombre}: ✅ subido PRIVADO → https://studio.youtube.com/video/{ident}/edit")
        except Exception as ex:
            print(f"{nombre}: ❌ YouTube no lo aceptó ({' '.join(str(ex).split())[:300]})")


def cambiar_portadas(llave, repo, items):
    """portadas.json en el repo de la página: lista de {"release": etiqueta, "imagen": ruta en el repo}.
    Si el video ya salió, cambia la portada en Facebook y YouTube (Instagram no deja cambiarla por API).
    Si aún no sale, reemplaza la portada adjunta al release. Opcional: "facebook"/"youtube" con el id del video
    (si el release no los tiene anotados). Cada entrada hecha queda con "hecho" y el resultado."""
    datos, sha = gh_repos.leer_archivo(llave, repo, "portadas.json")
    if not datos:
        return
    lista = json.loads(datos)
    cambio = False
    for e in lista:
        if e.get("hecho"):
            continue
        item = next((i for i in items if isinstance(i, Lanzamiento) and i.repo == repo
                     and i.etiqueta.split(" ", 1)[1] == e["release"]), None)
        if not item:
            e["hecho"], e["resultado"] = True, "no encontré ese release"
            cambio = True
            continue
        imagen = os.path.join(AQUI, "bajados", re.sub(r"[^\w.-]", "_", e["release"]) + "-portada-nueva.jpg")
        os.makedirs(os.path.dirname(imagen), exist_ok=True)
        open(imagen, "wb").write(gh_repos.leer_archivo(llave, repo, e["imagen"])[0])
        pag, ids, res = pagina(item.nombre), item.estado.get("ids", {}), []
        if not item.estado.get("hechas"):   # aún no sale: se cambia la portada adjunta
            for a in item.archivos:
                if a["name"].lower().endswith((".jpg", ".jpeg", ".png")):
                    gh_repos.borrar_archivo(llave, repo, a["id"])
            gh_repos.subir_archivo(llave, repo, item.id, "portada.jpg", imagen, "image/jpeg")
            res.append("portada del release cambiada")
        for red in [r for r in ("facebook", "youtube") if r in item.estado.get("hechas", [])]:
            vid = e.get(red) or ids.get(red)
            try:
                if not vid:
                    raise RuntimeError("no sé el id del video")
                if red == "facebook":
                    meta.poner_portada(SECRETOS[pag["meta"]], vid, imagen)
                else:
                    youtube.poner_portada(acceso_google(pag["youtube"]), vid, imagen)
                res.append(f"{red} OK")
            except Exception as ex:
                res.append(f"{red} falló: {' '.join(str(ex).split())[:150]}")
        e["hecho"], e["resultado"] = True, "; ".join(res)
        print(f"· portada {e['release']}: {e['resultado']}")
        cambio = True
    if cambio and not PRUEBA:
        gh_repos.escribir_archivo(llave, repo, "portadas.json",
                                  (json.dumps(lista, ensure_ascii=False, indent=2) + "\n").encode(), sha,
                                  "Portadas cambiadas (publicador)")


def recuperar_videos(llave, repo, items):
    """recuperar.json en el repo de la página: lista de {"release": etiqueta}. Vuelve a adjuntar al release el video
    que ya salió (lo baja de Facebook), porque al publicarlo se borra el adjunto. Sirve para armar recopilaciones
    (ej. un "top" con los videos más vistos). Cada entrada hecha queda con "hecho" y el resultado."""
    datos, sha = gh_repos.leer_archivo(llave, repo, "recuperar.json")
    if not datos:
        return
    lista = json.loads(datos)
    cambio = False
    for e in lista:
        if e.get("hecho"):
            continue
        item = next((i for i in items if isinstance(i, Lanzamiento) and i.repo == repo
                     and i.etiqueta.split(" ", 1)[1] == e["release"]), None)
        try:
            if not item:
                raise RuntimeError("no encontré ese release")
            if any(a["name"].lower().endswith(".mp4") for a in item.archivos):
                res = "ya tenía su video"
            else:
                vid = e.get("facebook") or item.estado.get("ids", {}).get("facebook")
                if not vid:
                    raise RuntimeError("no sé el id del video en Facebook")
                archivo = os.path.join(AQUI, "bajados", re.sub(r"[^\w.-]", "_", e["release"]) + "-recuperado.mp4")
                os.makedirs(os.path.dirname(archivo), exist_ok=True)
                meta.bajar_video(SECRETOS[pagina(item.nombre)["meta"]], vid, archivo)
                if PRUEBA:
                    print(f"· recuperar {e['release']}: lo bajé de Facebook (prueba: no lo adjunto)")
                    continue
                gh_repos.subir_archivo(llave, repo, item.id, "video.mp4", archivo, "video/mp4")
                res = f"video adjuntado ({os.path.getsize(archivo) // 1000000} MB, desde Facebook)"
        except Exception as ex:
            res = f"falló: {' '.join(str(ex).split())[:150]}"
        e["hecho"], e["resultado"] = True, res
        print(f"· recuperar {e['release']}: {res}")
        cambio = True
    if cambio and not PRUEBA:
        gh_repos.escribir_archivo(llave, repo, "recuperar.json",
                                  (json.dumps(lista, ensure_ascii=False, indent=2) + "\n").encode(), sha,
                                  "Videos recuperados (publicador)")


def estadisticas_cifradas():
    """RAMA TEMPORAL: estadísticas por video (estadisticas_videos.py) de las páginas que se arman solas, CIFRADAS
    porque el repo es público (la llave privada no está aquí). No publica ni cambia nada."""
    import base64, collections, subprocess, tempfile
    cargar_config(acceso_google())
    d = tempfile.mkdtemp()
    with open(f"{d}/out.txt", "w") as f:
        for clave, pag in PAGINAS.items():
            if not pag or not pag.get("armar"):
                continue
            if "entrenando" not in (clave + pag.get("nombre", "")).lower():   # esta vez solo Entrenando Mentes
                continue
            env = {**os.environ, "NOMBRE": pag.get("nombre", clave), "META": SECRETOS.get(pag.get("meta", ""), "") or "", "YT": "",
                   "DESDE": "2026-12-08", "RET_DESDE": "2026-12-08", "COM_DESDE": "2026-12-20"}
            if "youtube" in pag.get("redes", []) and pag.get("youtube"):
                try:
                    env["YT"] = acceso_google(pag["youtube"])
                except Exception as ex:
                    f.write(json.dumps({"tipo": "error", "pagina": env["NOMBRE"], "donde": "llave YouTube",
                                        "detalle": " ".join(str(ex).split())[:200]}) + "\n")
            f.flush()
            subprocess.run([sys.executable, os.path.join(AQUI, "estadisticas_videos.py")], env=env, stdout=f, stderr=f,
                           timeout=1500, cwd=AQUI)
    cuenta = collections.Counter()
    for linea in open(f"{d}/out.txt", encoding="utf-8", errors="replace"):
        try:
            cuenta[json.loads(linea).get("tipo")] += 1
        except ValueError:
            cuenta["otra línea"] += 1
    print("Filas por tipo:", dict(cuenta))
    subprocess.run(f"openssl rand -out {d}/k 32 && openssl enc -aes-256-cbc -pbkdf2 -salt -pass file:{d}/k -in {d}/out.txt"
                   f" -out {d}/o.enc && openssl pkeyutl -encrypt -pubin -inkey {AQUI}/llave_estadisticas.pem -in {d}/k"
                   f" -out {d}/k.enc", shell=True, check=True)
    for n in ("k.enc", "o.enc"):
        b = base64.b64encode(open(f"{d}/{n}", "rb").read()).decode()
        for i in range(0, len(b), 3000):
            print(f"CIFRADO {n} {b[i:i + 3000]}")


def main():
    if PRUEBA and os.path.exists(os.path.join(AQUI, "llave_estadisticas.pem")):   # solo en la rama temporal
        return estadisticas_cifradas()
    if "--prueba-youtube" in sys.argv:
        return prueba_youtube()
    ahora = datetime.datetime.now(ZONA)
    print(f"Hora local: {ahora:%Y-%m-%d %H:%M}")
    if f"{ahora:%Y-%m-%d}" in PAUSA and not PRUEBA:
        print("Hoy es día de pausa (pausa.txt): no se publica nada ni se manda a armar videos.")
        return
    items, token = [], None
    if HOJA:   # 1) la planilla (videos hechos a mano, en Drive)
        token = acceso_google()
        for pestana in COLAS:
            try:
                filas = google.leer(token, HOJA, f"'{pestana}'!A2:{'K' if pestana == COLA else 'J'}")   # las otras pestañas tienen 10 columnas: pedir K da error
            except Exception as ex:
                if pestana == COLA:
                    raise
                print(f"(no pude leer la pestaña {pestana}: {' '.join(str(ex).split())[:120]})")
                continue
            items += [Fila(token, i, f, pestana) for i, f in enumerate(filas, start=2)]
    else:
        print("(sin planilla: falta la variable HOJA_COLA)")
    cargar_config(token)
    if PRUEBA:
        probar_claves()
        diagnostico_ig()
    llave = SECRETOS.get("LLAVE_REPOS")
    gh_repos.LLAVES = {k[6:].lower(): v for k, v in SECRETOS.items()   # LLAVE_<DUEÑO>: ver redes/github.py
                       if k.startswith("LLAVE_") and k != "LLAVE_REPOS" and v}
    llave = llave or next(iter(gh_repos.LLAVES.values()), None)
    for repo in REPOS:   # 2) los releases de los repos privados de las páginas (videos que se arman solos)
        if not llave:
            print(f"{repo}: falta el secreto LLAVE_REPOS (llave de GitHub para leer los repos privados)")
            break
        try:
            items += [Lanzamiento(llave, repo, r) for r in gh_repos.releases(llave, repo)]
            if PRUEBA:
                print(f"{repo}: llave de GitHub OK")
        except Exception as ex:
            print(f"{repo}: no pude leer sus videos ({ex})")
    for repo in REPOS if llave else []:
        try:
            cambiar_portadas(llave, repo, items)
        except Exception as ex:
            print(f"{repo}: no pude cambiar portadas ({' '.join(str(ex).split())[:200]})")
        try:
            recuperar_videos(llave, repo, items)
        except Exception as ex:
            print(f"{repo}: no pude recuperar videos ({' '.join(str(ex).split())[:200]})")
    for item in items:
        try:
            if arreglar(item):
                revisar(item, ahora)
        except Exception as ex:   # un video malo no frena a los demás
            print(f"· {item.etiqueta}: error inesperado: {ex}")
    if PRUEBA:   # "solo probar" también muestra las reproducciones de cada página (metricas.py)
        try:
            metricas.mostrar(PAGINAS, SECRETOS, acceso_google, items)
        except Exception as ex:
            print(f"(no pude leer las reproducciones: {' '.join(str(ex).split())[:200]})")
    try:   # avisos del día en la app de GitHub: faltan videos (9:30) y resumen (22:30); ver resumen.py
        resumen.PRUEBA = PRUEBA
        resumen.revisar(gh, items, PAGINAS, OTROS, ahora, cuando, llave, gh_repos, probar_claves, SECRETOS)
    except Exception as ex:
        print(f"(no pude armar el resumen del día: {' '.join(str(ex).split())[:200]})")


def en_simple(ex):
    """El error explicado sin palabras técnicas, y si se arregla solo."""
    t = str(ex)
    if any(c in t for c in (" 500", " 502", " 503", " 504", "internal_failure", "timed out", "Temporary failure",
                            "Connection reset", "Remote end closed")):
        return ("Un servicio de afuera (Google, Meta o GitHub) falló un momento de su lado. No es culpa tuya ni del "
                "programa. Casi siempre se arregla solo en la vuelta siguiente (15 min).")
    if "invalid_grant" in t or " 401" in t or "expired" in t.lower():
        return ("Una llave venció o fue cambiada. Esto NO se arregla solo: hay que rehacer esa llave "
                "(ver AGENTS.md → Arreglar errores).")
    if " 403" in t or " 404" in t:
        return ("A una llave le falta permiso o no encuentra algo (la planilla, un repo o un video). Revisa que no "
                "se haya movido o borrado nada. Si en la vuelta siguiente sigue igual, hay que revisarlo.")
    return ("Error del programa no conocido. Si en la vuelta siguiente sigue igual, pídele a una IA que lo revise "
            "con este detalle (ver AGENTS.md).")


ETIQUETA_ERROR = "error"


def avisar_error(ex):
    """Si una vuelta falla, deja UN aviso (issue 'error'; llega por correo/app). Si ya hay uno abierto, suma un comentario."""
    detalle = " ".join(str(ex).split())[:400]
    abiertos = gh("GET", f"/issues?labels={ETIQUETA_ERROR}&state=open&per_page=5") or []
    hora = f"{datetime.datetime.now(ZONA):%d-%m %H:%M}"
    texto = f"**Qué pasó ({hora}):** {en_simple(ex)}\n\n**Detalle técnico:** `{type(ex).__name__}: {detalle}`"
    if abiertos:
        gh("POST", f"/issues/{abiertos[0]['number']}/comments", {"body": "Sigue fallando.\n\n" + texto})
        return
    try:
        gh("POST", "/labels", {"name": ETIQUETA_ERROR, "color": "D93F0B"})
    except Exception:
        pass
    gh("POST", "/issues", {"title": f"⚠️ El publicador falló ({hora})", "labels": [ETIQUETA_ERROR],
                           "body": texto + "\n\nCuando la siguiente vuelta salga bien, te aviso aquí y cierro este aviso."})


def cerrar_errores():
    """Vuelta OK: si había un aviso de error abierto, dice que se solucionó y lo cierra."""
    for a in gh("GET", f"/issues?labels={ETIQUETA_ERROR}&state=open&per_page=5") or []:
        gh("POST", f"/issues/{a['number']}/comments",
           {"body": f"✅ Solucionado: la vuelta de las {datetime.datetime.now(ZONA):%H:%M} salió bien. No tienes que hacer nada."})
        gh("PATCH", f"/issues/{a['number']}", {"state": "closed", "state_reason": "completed"})


if __name__ == "__main__":
    try:
        main()
    except Exception as ex:
        if PRUEBA or "--prueba-youtube" in sys.argv:
            raise
        import traceback
        traceback.print_exc()
        try:
            avisar_error(ex)   # ya avisado en palabras simples: no hace falta el correo genérico de "falló"
        except Exception:
            raise ex
    if not PRUEBA and "--prueba-youtube" not in sys.argv:
        try:
            cerrar_errores()
        except Exception as ex:
            print(f"(no pude revisar avisos de error: {ex})")
