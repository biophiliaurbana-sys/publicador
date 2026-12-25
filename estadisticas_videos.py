"""Estadísticas por video de UNA página (Reels/videos de Facebook + YouTube) y sus comentarios. Solo lee.
Uso (lo llama publicar.py en "solo probar" de esta rama):
  META=<llave de página> YT=<acceso YouTube> NOMBRE=<página> COM_DESDE=2026-12-08 python estadisticas_videos.py
Salida: una línea JSON por cosa (fb_pagina, fb_reel, fb_comentario, yt_canal, yt_video, yt_curva, yt_comentario, error).
Sin nombres de personas: a los comentarios se les borran las menciones (@nombre / etiquetas)."""
import concurrent.futures as cf, datetime as dt, json, os, re, urllib.error, urllib.parse, urllib.request

API = "https://graph.facebook.com/v26.0"
META = os.environ.get("META", "")
YT = os.environ.get("YT", "")
NOMBRE = os.environ.get("NOMBRE", "")
DESDE = os.environ.get("DESDE", "2026-10-20")            # videos publicados desde esta fecha
RET_DESDE = os.environ.get("RET_DESDE", "2026-11-25")    # curva de retención solo para los más nuevos
COM_DESDE = os.environ.get("COM_DESDE", "2026-10-20")    # comentarios de videos publicados desde esta fecha


def out(tipo, **d):
    print(json.dumps({"tipo": tipo, "pagina": NOMBRE, **d}, ensure_ascii=False), flush=True)


def get(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": e.read()[:400].decode(errors="replace"), "codigo": e.code}
    except Exception as e:
        return {"error": str(e)[:300]}


def meta(ruta, **q):
    q["access_token"] = META
    return get(f"{API}/{ruta}?{urllib.parse.urlencode(q)}")


def sin_nombres(texto, etiquetas=()):
    t = texto or ""
    for e in sorted(etiquetas or [], key=lambda e: -int(e.get("offset", 0))):   # etiquetas de Facebook (personas)
        try:
            o, n = int(e["offset"]), int(e["length"])
            t = t[:o] + "@persona" + t[o + n:]
        except Exception:
            pass
    return re.sub(r"@[\w.\-À-ÿ]+", "@persona", t)


def insights_fb(vid, metricas):
    d = meta(f"{vid}/video_insights", metric=",".join(metricas))
    if "data" in d:
        return {x["name"]: (x.get("values") or [{}])[0].get("value") for x in d["data"]}
    r = {}
    for m in metricas:   # alguna no existe para este video: una por una
        x = meta(f"{vid}/video_insights", metric=m)
        r[m] = (x["data"][0].get("values") or [{}])[0].get("value") if x.get("data") else "ERR " + str(x.get("error", ""))[:120]
    return r


MET_FB = ["blue_reels_play_count", "fb_reels_total_plays", "fb_reels_replay_count", "post_impressions_unique",
          "post_video_avg_time_watched", "post_video_view_time", "post_video_followers", "post_video_social_actions"]


def un_video_fb(v, pagina_id, tipo):
    fecha = v.get("created_time", "")[:16]
    r = insights_fb(v["id"], MET_FB if tipo == "reel" else
                    ["post_video_views", "post_impressions_unique", "post_video_avg_time_watched",
                     "post_video_view_time", "post_video_followers", "post_video_social_actions"])
    curva = None
    if fecha >= RET_DESDE:
        x = meta(f"{v['id']}/video_insights", metric="post_video_retention_graph")
        curva = (x["data"][0].get("values") or [{}])[0].get("value") if x.get("data") else "ERR " + str(x.get("error", ""))[:150]
    out("fb_" + tipo, id=v["id"], fecha=fecha, largo=v.get("length"), texto=(v.get("description") or "")[:300],
        titulo=v.get("title"), link=v.get("permalink_url"),
        n_comentarios=((v.get("comments") or {}).get("summary") or {}).get("total_count"),
        n_megusta=((v.get("likes") or {}).get("summary") or {}).get("total_count"), curva=curva, **r)
    if fecha < COM_DESDE:
        return
    n = ((v.get("comments") or {}).get("summary") or {}).get("total_count")
    if n == 0:
        return
    url = None
    q = dict(fields="message,created_time,like_count,comment_count,from{id},message_tags,parent{id}",
             filter="stream", limit=100, order="chronological")
    for _ in range(5):   # hasta 500 comentarios por video
        d = get(url) if url else meta(f"{v['id']}/comments", **q)
        if "error" in d:
            out("error", donde=f"comentarios FB {fecha}", detalle=d["error"][:300])
            return
        for c in d.get("data", []):
            if c.get("message"):
                out("fb_comentario", video=v["id"], fecha_video=fecha, fecha=c.get("created_time", "")[:16],
                    texto=sin_nombres(c["message"], c.get("message_tags"))[:600], megusta=c.get("like_count"),
                    respuestas=c.get("comment_count"), es_pagina=(c.get("from") or {}).get("id") == pagina_id,
                    es_respuesta=bool(c.get("parent")))
        url = (d.get("paging") or {}).get("next")
        if not url:
            break


def facebook():
    yo = meta("me", fields="id,name,followers_count,fan_count")
    if "error" in yo:
        out("error", donde="facebook me", detalle=yo["error"])
        return
    out("fb_pagina", seguidores=yo.get("followers_count"), fans=yo.get("fan_count"))
    dbg = meta("debug_token", input_token=META)
    if "data" in dbg:
        out("fb_permisos", permisos=dbg["data"].get("scopes"), tipo_llave=dbg["data"].get("type"),
            vence=dbg["data"].get("expires_at"))
    else:
        out("error", donde="debug_token", detalle=str(dbg.get("error"))[:200])
    trabajos = []
    for edge, tipo in (("video_reels", "reel"), ("videos", "video")):
        campos = "id,description,title,created_time,permalink_url,length,comments.limit(0).summary(true),likes.limit(0).summary(true)"
        d = meta(f"{yo['id']}/{edge}", fields=campos, limit=50)
        if "error" in d:   # sin los resúmenes de comentarios/me gusta
            d = meta(f"{yo['id']}/{edge}", fields="id,description,title,created_time,permalink_url,length", limit=50)
        vistos = 0
        while True:
            if "error" in d:
                out("error", donde=f"lista {edge}", detalle=d["error"][:300])
                break
            parar = False
            for v in d.get("data", []):
                if v.get("created_time", "")[:10] < DESDE:
                    parar = True
                    break
                trabajos.append((v, tipo))
                vistos += 1
            nxt = (d.get("paging") or {}).get("next")
            if parar or not nxt or vistos > 400:
                break
            d = get(nxt)
    reels = {v["id"] for v, t in trabajos if t == "reel"}
    trabajos = [(v, t) for v, t in trabajos if t == "reel" or v["id"] not in reels]   # /videos repite los Reels
    with cf.ThreadPoolExecutor(6) as ex:
        for f in [ex.submit(un_video_fb, v, yo["id"], t) for v, t in trabajos]:
            try:
                f.result()
            except Exception as e:
                out("error", donde="video FB", detalle=str(e)[:300])


def yt(ruta, base="https://www.googleapis.com/youtube/v3", **q):
    return get(f"{base}/{ruta}?{urllib.parse.urlencode(q)}", {"Authorization": f"Bearer {YT}"})


def analytics(**q):
    q.setdefault("startDate", "2026-01-01")
    return yt("reports", base="https://youtubeanalytics.googleapis.com/v2", ids="channel==MINE",
              endDate=dt.date.today().isoformat(), **q)


def youtube():
    c = yt("channels", part="statistics,contentDetails", mine="true")
    if "error" in c or not c.get("items"):
        out("error", donde="youtube canal", detalle=str(c.get("error", "sin canal"))[:300])
        return
    canal = c["items"][0]
    out("yt_canal", **canal.get("statistics", {}))
    lista = canal["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, tok = [], None
    while len(ids) < 300:
        q = dict(part="contentDetails", playlistId=lista, maxResults=50)
        if tok:
            q["pageToken"] = tok
        d = yt("playlistItems", **q)
        if "error" in d:
            out("error", donde="youtube lista", detalle=d["error"][:300])
            break
        ids += [i["contentDetails"]["videoId"] for i in d.get("items", [])]
        tok = d.get("nextPageToken")
        if not tok:
            break
    ana = {}
    for metricas in ("views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,shares,comments",
                     "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,shares,comments"):
        a = analytics(dimensions="video", metrics=metricas, sort="-views", maxResults=200)
        if "error" not in a:
            cols = [h["name"] for h in a.get("columnHeaders", [])]
            ana = {r[0]: dict(zip(cols[1:], r[1:])) for r in a.get("rows", [])}
            break
        out("error", donde="youtube analytics", detalle=a["error"][:300])
    videos = []
    for i in range(0, len(ids), 50):
        d = yt("videos", part="snippet,statistics,contentDetails,status", id=",".join(ids[i:i + 50]))
        for v in d.get("items", []):
            s = v.get("statistics", {})
            fecha = v["snippet"]["publishedAt"][:16]
            videos.append((v["id"], fecha, int(s.get("commentCount") or 0)))
            out("yt_video", id=v["id"], fecha=fecha, titulo=v["snippet"]["title"], duracion=v["contentDetails"].get("duration"),
                privacidad=v["status"].get("privacyStatus"), vistas=s.get("viewCount"), megusta=s.get("likeCount"),
                n_comentarios=s.get("commentCount"), analytics=ana.get(v["id"]))

    def curva(vid):
        a = analytics(dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio,relativeRetentionPerformance",
                      filters=f"video=={vid}")
        if "error" in a:
            a = analytics(dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio", filters=f"video=={vid}")
        if "error" in a:
            return out("error", donde=f"youtube curva {vid}", detalle=a["error"][:200])
        out("yt_curva", id=vid, filas=a.get("rows"))

    def comentarios(vid, fecha):
        tok, n = None, 0
        while n < 300:
            q = dict(part="snippet", videoId=vid, maxResults=100, textFormat="plainText", order="time")
            if tok:
                q["pageToken"] = tok
            d = yt("commentThreads", **q)
            if "error" in d:
                if "disabled" not in d["error"].lower():
                    out("error", donde=f"youtube comentarios {vid}", detalle=d["error"][:200])
                return
            for h in d.get("items", []):
                s = h["snippet"]["topLevelComment"]["snippet"]
                n += 1
                out("yt_comentario", video=vid, fecha_video=fecha, fecha=s.get("publishedAt", "")[:16],
                    texto=sin_nombres(s.get("textDisplay", ""))[:600], megusta=s.get("likeCount"),
                    respuestas=h["snippet"].get("totalReplyCount"),
                    es_canal=(s.get("authorChannelId") or {}).get("value") == canal.get("id"))
            tok = d.get("nextPageToken")
            if not tok:
                return

    with cf.ThreadPoolExecutor(6) as ex:
        fs = [ex.submit(curva, vid) for vid, fecha, _ in videos if fecha >= RET_DESDE]
        fs += [ex.submit(comentarios, vid, fecha) for vid, fecha, n in videos if n and fecha >= COM_DESDE]
        for f in fs:
            try:
                f.result()
            except Exception as e:
                out("error", donde="youtube", detalle=str(e)[:300])


def pagina_dia():
    """Totales diarios de la página (últimos 40 días): vistas, seguidores nuevos, interacción."""
    yo = meta("me", fields="id")
    hasta = dt.datetime.now(dt.timezone.utc)
    desde = hasta - dt.timedelta(days=40)
    for m in ("page_media_view", "page_video_views", "page_impressions_unique", "page_post_engagements",
              "page_daily_follows_unique", "page_daily_unfollows_unique", "page_follows", "page_video_view_time"):
        d = meta(f"{yo.get('id')}/insights", metric=m, period="day", since=int(desde.timestamp()), until=int(hasta.timestamp()))
        if d.get("data"):
            out("fb_dia", metrica=m, valores=[(v.get("end_time", "")[:10], v.get("value")) for v in d["data"][0].get("values", [])])
        else:
            out("error", donde=f"fb_dia {m}", detalle=str(d.get("error", ""))[:200])
    if YT:
        a = analytics(dimensions="day", metrics="views,engagedViews,estimatedMinutesWatched,subscribersGained,subscribersLost",
                      startDate=(dt.date.today() - dt.timedelta(days=40)).isoformat())
        if "error" in a:
            a = analytics(dimensions="day", metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost",
                          startDate=(dt.date.today() - dt.timedelta(days=40)).isoformat())
        out("yt_dia", cols=[h["name"] for h in a.get("columnHeaders", [])], filas=a.get("rows"), error=a.get("error"))


def permisos():
    """Solo mira: qué permisos tiene la llave de la página y si responde la lista de pruebas A/B."""
    d = meta("debug_token", input_token=META).get("data", {})
    out("permisos", tipo_llave=d.get("type"), app=d.get("application"), vence=d.get("expires_at"), permisos=d.get("scopes"))
    yo = meta("me", fields="id")
    out("ab", respuesta=meta(f"{yo.get('id')}/ab_tests", limit=5))


if __name__ == "__main__" and os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "solo_permisos.txt")):
    permisos()
    raise SystemExit
if __name__ == "__main__" and os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "solo_pagina.txt")):
    try:
        pagina_dia()
    except Exception as e:
        out("error", donde="pagina_dia", detalle=str(e)[:300])
elif __name__ == "__main__":
    if META:
        try:
            facebook()
        except Exception as e:
            out("error", donde="facebook", detalle=str(e)[:300])
    if YT:
        try:
            youtube()
        except Exception as e:
            out("error", donde="youtube", detalle=str(e)[:300])
    try:
        pagina_dia()
    except Exception as e:
        out("error", donde="pagina_dia", detalle=str(e)[:300])
