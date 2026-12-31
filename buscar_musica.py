"""Busca canciones en el catálogo oficial de música de Instagram. SOLO MIRA: no publica ni cambia nada.
Uso: python buscar_musica.py "Artista - Canción; Otra canción"
La llave de Meta de la página va en la variable LLAVE_META (en GitHub: Actions → Buscar música).
Muestra audio_id, título, artista y duración. El audio_id es lo que pide Instagram para poner esa canción en un Reel."""
import os, sys, urllib.parse

from redes import meta


def limpio(ex, token):
    return " ".join(str(ex).split()).replace(token, "***")[:300]


def buscar(token, ig, texto, cuantas=8):
    q = urllib.parse.urlencode({"audio_type": "music", "user_id": ig, "search_query": texto, "access_token": token})
    r = meta.pedir("GET", f"{meta.API}/ig_audio?{q}")
    return (r.get("audio") or r.get("data") or [])[:cuantas]


def main(canciones):
    token = os.environ.get("LLAVE_META", "").strip()
    if not token:
        raise SystemExit("Falta la llave de Meta: revisa el nombre del secreto (ej. META_MI_PAGINA).")
    try:
        ig = (meta.cuenta(token).get("instagram_business_account") or {}).get("id")
    except Exception as ex:
        raise SystemExit(f"La llave de Meta no funciona: {limpio(ex, token)}")
    if not ig:
        raise SystemExit("La página no tiene un Instagram profesional conectado.")
    fallas = 0
    for texto in canciones:
        print(f"\n== {texto}")
        try:
            hallados = buscar(token, ig, texto)
        except Exception as ex:
            fallas += 1
            print(f"  error: {limpio(ex, token)}")
            continue
        for a in hallados:
            seg = int(a.get("duration_in_ms") or 0) // 1000
            print(f"  {a.get('audio_id')} · {a.get('title')} · {a.get('display_artist')} · {seg // 60}:{seg % 60:02d}")
        if not hallados:
            print("  no está en el catálogo con esa búsqueda")
    if fallas:
        raise SystemExit(1)


if __name__ == "__main__":
    lista = [c.strip() for c in " ".join(sys.argv[1:]).split(";") if c.strip()]
    if not lista:
        raise SystemExit("Escribe al menos una canción.")
    main(lista)
