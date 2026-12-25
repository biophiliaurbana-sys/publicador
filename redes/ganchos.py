"""PRUEBA DE 2 GANCHOS en Facebook: el mismo video con dos comienzos; Facebook muestra cada uno a gente distinta y publica
solo el que gana (API de pruebas A/B de páginas: developers.facebook.com/docs/video-api/ab-testing).
La llave de la página necesita además el permiso pages_manage_engagement.
Aquí solo están las llamadas a Facebook; cuándo se usan está en publicar.py (probar_ganchos)."""
import json, time, urllib.error

from redes import meta

META_PRUEBA = "AVG_TIME_WATCHED"   # gana el que la gente mira más tiempo
PERMISO = "pages_manage_engagement"


def borrador(token, pagina_id, video, texto, portada=None):
    """Sube un Reel SIN publicarlo (nadie lo ve) y espera a que Facebook lo termine de procesar."""
    c = meta.pedir("POST", f"{meta.API}/{pagina_id}/video_reels", {"upload_phase": "start", "access_token": token})
    meta.subir(c["upload_url"], token, video)
    r = meta.pedir("POST", f"{meta.API}/{pagina_id}/video_reels",
                   {"upload_phase": "finish", "video_id": c["video_id"], "video_state": "DRAFT", "description": texto,
                    "access_token": token})
    if not r.get("success"):
        raise meta.ErrorMeta(f"Facebook no guardó el borrador: {r}")
    if portada:
        meta.poner_portada(token, c["video_id"], portada)
    esperar(token, c["video_id"])
    return str(c["video_id"])


def esperar(token, video_id, vueltas=30):
    for _ in range(vueltas):
        estado = meta.pedir("GET", f"{meta.API}/{video_id}?fields=status&access_token={token}").get("status") or {}
        if estado.get("video_status") == "error":
            raise meta.ErrorMeta(f"Facebook no pudo procesar el borrador: {json.dumps(estado)[:200]}")
        if (estado.get("processing_phase") or {}).get("status") == "complete" or estado.get("video_status") == "ready":
            return
        time.sleep(10)
    raise meta.ErrorMeta("Facebook tardó demasiado en procesar el borrador")


def crear(token, pagina_id, nombre, a, b, minutos):
    """Crea la prueba; a (el gancho de siempre) gana si hay empate. Devuelve el id de la prueba."""
    r = meta.pedir("POST", f"{meta.API}/{pagina_id}/ab_tests",
                   {"name": nombre[:100], "description": "Dos comienzos para el mismo video", "optimization_goal": META_PRUEBA,
                    "experiment_video_ids": json.dumps([a, b]), "control_video_id": a, "duration": int(minutos * 60),
                    "access_token": token})
    ident = r.get("id") or r.get("ab_test_id")
    if not ident:
        raise meta.ErrorMeta(f"Facebook no dio el número de la prueba: {json.dumps(r)[:200]}")
    return str(ident)


def buscar(token, pagina_id, a, b):
    """La prueba que ya tiene estos dos videos, o None. Sirve si Facebook la creó pero la respuesta se perdió."""
    r = meta.pedir("GET", f"{meta.API}/{pagina_id}/ab_tests?fields=id,experiment_video_ids&limit=25&access_token={token}")
    for p in r.get("data", []):
        if {a, b} <= {str(v) for v in p.get("experiment_video_ids") or []}:
            return str(p["id"])
    return None


def rechazo_claro(ex):
    """True si Facebook dijo que no (error 4xx): seguro que no hizo nada. Con 5xx o sin conexión no se sabe."""
    return isinstance(ex, meta.ErrorMeta) and 400 <= (getattr(ex, "codigo", None) or 0) < 500


def _encontrar(dato, clave):
    """Busca una clave a cualquier profundidad (la documentación no fija dónde viene cada resultado)."""
    if isinstance(dato, dict):
        if dato.get(clave):
            return dato[clave]
        dato = list(dato.values())
    for v in dato if isinstance(dato, list) else []:
        r = _encontrar(v, clave)
        if r:
            return r
    return None


def _con_id(dato, ident):
    """Lo mismo cuando los videos vienen como lista: el que tiene ese id y trae sus números."""
    if isinstance(dato, dict):
        if str(dato.get("id")) == ident and len(dato) > 1:
            return dato
        dato = list(dato.values())
    return next((r for v in (dato if isinstance(dato, list) else []) if (r := _con_id(v, ident))), None)


def resultado(token, prueba, a, b):
    """(ganador "a"/"b" o None si aún no lo dice, {"a": {"vistas", "segundos"}, "b": {…}})."""
    r = meta.pedir("GET", f"{meta.API}/{prueba}?fields=id,publish_status,test_insights&access_token={token}")
    g = _encontrar(r, "declared_winning_video")
    g = str(g.get("id") if isinstance(g, dict) else g or "")
    numeros = {}
    for letra, vid in (("a", a), ("b", b)):
        d = _encontrar(r, vid) or _con_id(r, vid)
        if isinstance(d, dict):
            numeros[letra] = {"vistas": d.get("plays"), "segundos": d.get("avg_time_watched")}
    return {a: "a", b: "b"}.get(g), numeros


def publicado(token, video_id):
    return meta.pedir("GET", f"{meta.API}/{video_id}?fields=published&access_token={token}").get("published") is True


def publicar_borrador(token, pagina_id, video_id, texto):
    """Publica un borrador ya subido (mismo id: repetirlo no crea otro Reel)."""
    r = meta.pedir("POST", f"{meta.API}/{pagina_id}/video_reels",
                   {"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED", "description": texto,
                    "access_token": token})
    if not r.get("success"):
        raise meta.ErrorMeta(f"Facebook no publicó el borrador: {r}")


def borrar_borrador(token, video_id):
    """Saca un borrador nuestro que quedó sin usar. Nunca toca uno publicado; si falla, da lo mismo: nadie lo ve."""
    try:
        if not publicado(token, video_id):
            meta.pedir("DELETE", f"{meta.API}/{video_id}?access_token={token}")
    except (meta.ErrorMeta, urllib.error.URLError, OSError) as ex:
        print(f"  (quedó un borrador sin borrar en Facebook: {' '.join(str(ex).split())[:120]})")


def tiene_permiso(token):
    datos = meta.pedir("GET", f"{meta.API}/debug_token?input_token={token}&access_token={token}").get("data", {})
    return PERMISO in (datos.get("scopes") or [])
