"""ENCOLAR · sube un video a tu Drive (privado) y lo anota en la planilla de la cola para que salga solo a su hora.
  python encolar.py --pagina mi-gimnasio --video ruta/video.mp4 --hora "2026-10-28 20:00" --texto "Texto…"
  (--texto-archivo texto.txt en vez de --texto; --portada portada.jpg es opcional)
  Biophilia Urbana va aparte: --pestana cola-biophilia --carpeta 11rD0jvTIdwtO6m8eZVWsrNsIGinh9_0E
  (y opcional --prueba auto|manual = Reel de prueba en Instagram, --redes "instagram, facebook")
La hora es la local de la planilla. Lo puede usar una persona, un agente (DeepSeek Harness, Antigravity…) o el repo privado de
una página desde GitHub Actions. Necesita, como variables o en un archivo .env al lado de este script:
GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH, HOJA_COLA y CARPETA_VIDEOS (ID de la carpeta de Drive)."""
import argparse, datetime, os, re, sys
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from redes import google


def cargar_env():
    ruta = os.path.join(AQUI, ".env")
    if os.path.exists(ruta):
        for linea in open(ruta, encoding="utf-8"):
            if "=" in linea and not linea.strip().startswith("#"):
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def main():
    ap = argparse.ArgumentParser(description="Deja un video en la cola del publicador.")
    ap.add_argument("--pagina", required=True, help="nombre del archivo en paginas/ (columna A de la pestaña paginas)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--hora", required=True, help='hora local, "AAAA-MM-DD HH:MM"')
    ap.add_argument("--texto", default="")
    ap.add_argument("--texto-archivo")
    ap.add_argument("--portada")
    ap.add_argument("--pestana", default="cola", help='pestaña de la cola (ej. "cola-biophilia")')
    ap.add_argument("--carpeta", help="ID de la carpeta de Drive (si no, la variable CARPETA_VIDEOS)")
    ap.add_argument("--prueba", choices=["auto", "manual"], help="Reel de prueba en Instagram")
    ap.add_argument("--redes", default="", help='solo estas redes, ej. "instagram, facebook"')
    ap.add_argument("--salida", help="archivo donde anotar el link del video en Drive (para avisos y frenar.py)")
    a = ap.parse_args()
    cargar_env()
    falta = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH", "HOJA_COLA") if not os.environ.get(k)]
    if falta:
        sys.exit("Faltan estas claves: " + ", ".join(falta))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}", a.hora.strip()):
        sys.exit('La hora va así: "2026-10-28 20:00".')
    cuando = datetime.datetime.strptime(a.hora.strip(), "%Y-%m-%d %H:%M")
    if not os.path.exists(a.video):
        sys.exit(f"No encuentro el video {a.video}")
    texto = open(a.texto_archivo, encoding="utf-8").read() if a.texto_archivo else a.texto

    token = google.acceso(os.environ["GOOGLE_CLIENT_ID"], os.environ["GOOGLE_CLIENT_SECRET"], os.environ["GOOGLE_REFRESH"])
    carpeta = a.carpeta or os.environ.get("CARPETA_VIDEOS", "")
    base = f"{a.pagina}_{cuando:%Y-%m-%d_%H%M}"
    link = google.subir(token, a.video, carpeta, f"{base}.mp4")
    portada = google.subir(token, a.portada, carpeta, f"{base}_portada.jpg", "image/jpeg") if a.portada else ""
    google.agregar(token, os.environ["HOJA_COLA"], f"'{a.pestana}'!A:J",
                   [[a.pagina, f"{cuando:%Y-%m-%d}", f"{cuando:%H:%M}", link, texto, portada, "", "",
                     a.prueba or "", a.redes]])
    if a.salida:
        open(a.salida, "w", encoding="utf-8").write(link)
    print(f"En la cola: {a.pagina} el {cuando:%d/%m} a las {cuando:%H:%M} (video en tu Drive: {link})")


if __name__ == "__main__":
    main()
