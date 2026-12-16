"""Casillero: un bucket PRIVADO de Google Cloud Storage para pasarle videos a Instagram por enlace.

Instagram solo respeta el Reel de prueba (trial_params) si recibe el video por enlace (video_url), y ese enlace
tiene que ser público y NO de Meta (los enlaces fbcdn los rechaza). El casillero sube el video, crea un enlace
firmado que vence solo (1 hora) y después borra el archivo. El bucket además borra todo lo que tenga más de 1 día.

Se entra a Google Cloud sin llave: GitHub Actions usa Workload Identity Federation (paso "Entrar al casillero"
de publicar.yml). Variables del repo: CASILLERO (nombre del bucket), CASILLERO_PROVEEDOR, CASILLERO_CUENTA.
"""
import os, subprocess, time


class SinCasillero(Exception):
    pass


def disponible():
    return bool(os.environ.get("CASILLERO") and os.environ.get("CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE"))


def _gcloud(*args):
    r = subprocess.run(["gcloud", *args], capture_output=True, text=True)
    if r.returncode:
        raise SinCasillero(f"gcloud {args[1] if len(args) > 1 else ''} falló: {' '.join((r.stderr or r.stdout).split())[:300]}")
    return r.stdout


def subir(video):
    """Sube el video al casillero y devuelve (enlace que vence en 1 hora, ruta gs:// para borrarlo después)."""
    if not disponible():
        raise SinCasillero("El casillero de Google Cloud no está configurado o no se pudo entrar (variables CASILLERO*).")
    ruta = f"gs://{os.environ['CASILLERO']}/{int(time.time())}-{os.path.basename(video)}"
    _gcloud("storage", "cp", video, ruta, "--quiet")
    try:
        # --region: la cuenta solo maneja archivos (no puede leer los datos del bucket para adivinar la región)
        salida = _gcloud("storage", "sign-url", ruta, "--duration=1h", "--http-verb=GET", "--format=value(signed_url)",
                         f"--region={os.environ.get('CASILLERO_REGION') or 'us-central1'}",
                         f"--impersonate-service-account={os.environ.get('CASILLERO_CUENTA', '')}")
    except SinCasillero:
        borrar(ruta)
        raise
    enlace = salida.strip().splitlines()[-1].strip()
    if not enlace.startswith("https://"):
        raise SinCasillero(f"gcloud no devolvió un enlace firmado ({salida[:200]})")
    print("Instagram: video en el casillero (enlace de 1 hora)")
    return enlace, ruta


def borrar(ruta):
    try:
        _gcloud("storage", "rm", ruta, "--quiet")
    except SinCasillero as e:   # igual se borra solo al día siguiente
        print(f"aviso: no pude borrar {ruta} del casillero ({e})")
