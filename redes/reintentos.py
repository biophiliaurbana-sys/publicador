"""Reintentos cortos para guardar el estado de un video (solo escrituras que se pueden repetir sin hacer nada dos veces)."""
import time, urllib.error

ESPERAS = (2, 5, 15, 30)   # segundos entre intentos: ~1 minuto en total


def _pasajero(ex):
    codigo = getattr(ex, "codigo", None)
    if codigo is not None:
        return codigo == 429 or codigo >= 500
    return isinstance(ex, (urllib.error.URLError, OSError))   # sin conexión, conexión cortada o demora


def insistir(accion):
    """Hace accion(); si el servidor está caído un momento (error 5xx, 429 o sin conexión), la repite."""
    for espera in (*ESPERAS, None):
        try:
            return accion()
        except Exception as ex:
            if espera is None or not _pasajero(ex):
                raise
            print(f"  (no pude guardar: {' '.join(str(ex).split())[:120]}; reintento en {espera} s)")
            time.sleep(espera)
