"""Estadísticas de CUENTA de una página (Instagram + Facebook). Solo lee, no publica ni cambia nada.
Uso: META=<llave de página> python cuenta.py > salida.txt
Saca: seguidores, alcance, vistas, interacciones, visitas al perfil, clics al link (por semana, últimas 8),
y cada publicación de las últimas ~10 semanas con sus números."""
import datetime as dt, json, os, urllib.error, urllib.parse, urllib.request

API = "https://graph.facebook.com/v26.0"
TOKEN = os.environ["META"]


def get(ruta, **q):
    q["access_token"] = TOKEN
    try:
        with urllib.request.urlopen(f"{API}/{ruta}?{urllib.parse.urlencode(q)}", timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": e.read()[:300].decode(errors="replace")}


def insights(ident, ruta, metricas, **q):
    """Pide todas juntas; si falla, una por una. Devuelve {métrica: valor} y anota errores."""
    out = {}
    d = get(f"{ident}/{ruta}", metric=",".join(metricas), **q)
    if "data" in d:
        for x in d["data"]:
            out[x["name"]] = x.get("total_value", {}).get("value") if "total_value" in x else \
                (x["values"][0]["value"] if x.get("values") else None)
        return out
    for m in metricas:
        d = get(f"{ident}/{ruta}", metric=m, **q)
        if "data" in d and d["data"]:
            x = d["data"][0]
            out[m] = x.get("total_value", {}).get("value") if "total_value" in x else \
                (x["values"] if q.get("period") == "day" and len(x.get("values", [])) > 1 else
                 (x["values"][0]["value"] if x.get("values") else None))
        else:
            out[m] = "ERR " + str(d.get("error", ""))[:120]
    return out


def ts(d):
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())


hoy = dt.date.today()
yo = get("me", fields="id,name,fan_count,followers_count,instagram_business_account,link")
print("PAGINA", json.dumps(yo, ensure_ascii=False))
ig = (yo.get("instagram_business_account") or {}).get("id")

if ig:
    print("IG_CUENTA", json.dumps(get(ig, fields="username,followers_count,follows_count,media_count,biography,website"),
                                  ensure_ascii=False))
    cuenta = ["reach", "views", "accounts_engaged", "total_interactions", "likes", "comments", "shares", "saves",
              "replies", "profile_views", "website_clicks", "profile_links_taps", "follows_and_unfollows"]
    for s in range(8, 0, -1):   # 8 semanas, de la más antigua a la más nueva
        a, b = hoy - dt.timedelta(days=7 * s), hoy - dt.timedelta(days=7 * (s - 1))
        r = insights(ig, "insights", cuenta, period="day", metric_type="total_value", since=ts(a), until=ts(b))
        print("IG_SEMANA", a, b, json.dumps(r, ensure_ascii=False))
    for desglose in ["follow_type", "media_product_type", "contact_button_type"]:
        r = get(f"{ig}/insights", metric="reach,profile_links_taps,total_interactions,views", period="day",
                metric_type="total_value", breakdown=desglose,
                since=ts(hoy - dt.timedelta(days=28)), until=ts(hoy))
        print("IG_DESGLOSE", desglose, json.dumps(r, ensure_ascii=False)[:3000])
    r = get(f"{ig}/insights", metric="follower_count", period="day",
            since=ts(hoy - dt.timedelta(days=29)), until=ts(hoy))
    print("IG_SEGUIDORES_DIA", json.dumps(r, ensure_ascii=False)[:3000])
    for b in ["city", "age", "gender", "country"]:
        r = get(f"{ig}/insights", metric="follower_demographics,engaged_audience_demographics", period="lifetime",
                metric_type="total_value", timeframe="this_month", breakdown=b)
        print("IG_PUBLICO", b, json.dumps(r, ensure_ascii=False)[:2500])
    url, n = f"{ig}/media", 0
    q = dict(fields="id,caption,timestamp,media_type,media_product_type,like_count,comments_count,permalink", limit=50)
    while url and n < 120:
        d = get(url, **q)
        for m in d.get("data", []):
            n += 1
            if m["timestamp"][:10] < str(hoy - dt.timedelta(days=75)):
                url = None
                break
            met = ["reach", "views", "saved", "shares", "total_interactions", "profile_visits", "follows",
                   "ig_reels_avg_watch_time", "comments", "likes"]
            r = insights(m["id"], "insights", met)
            print("IG_POST", json.dumps({"fecha": m["timestamp"][:16], "tipo": m.get("media_product_type"),
                                          "formato": m.get("media_type"), "texto": (m.get("caption") or "")[:400],
                                          "link": m.get("permalink"), **r}, ensure_ascii=False))
        else:
            nxt = d.get("paging", {}).get("cursors", {}).get("after")
            url = url if nxt and d.get("paging", {}).get("next") else None
            q["after"] = nxt
            continue
        break

# Facebook (página)
pm = ["page_impressions_unique", "page_media_view", "page_total_media_view_unique", "page_post_engagements",
      "page_views_total", "page_follows", "page_daily_follows_unique", "page_daily_unfollows_unique",
      "page_total_actions", "page_video_views"]
for s in range(8, 0, -1):
    a, b = hoy - dt.timedelta(days=7 * s), hoy - dt.timedelta(days=7 * (s - 1))
    r = {}
    for m in pm:
        d = get(f"{yo['id']}/insights", metric=m, period="day", since=ts(a), until=ts(b))
        if d.get("data"):
            vals = [v.get("value") for v in d["data"][0].get("values", [])]
            r[m] = sum(v for v in vals if isinstance(v, (int, float))) if m != "page_follows" else (vals[-1] if vals else None)
        else:
            r[m] = "ERR " + str(d.get("error", ""))[:100]
    print("FB_SEMANA", a, b, json.dumps(r, ensure_ascii=False))

d = get(f"{yo['id']}/posts", fields="id,message,created_time,permalink_url,shares", limit=40,
        since=ts(hoy - dt.timedelta(days=75)))
for p in d.get("data", []):
    r = {}
    for m in ["post_impressions_unique", "post_media_view", "post_clicks", "post_reactions_by_type_total"]:
        x = get(f"{p['id']}/insights", metric=m)
        r[m] = x["data"][0]["values"][0]["value"] if x.get("data") else None
    print("FB_POST", json.dumps({"fecha": p["created_time"][:16], "texto": (p.get("message") or "")[:200],
                                  "link": p.get("permalink_url"), **r}, ensure_ascii=False))
if "error" in d:
    print("FB_POST_ERR", d["error"])
for v in get(f"{yo['id']}/video_reels", fields="id,description,created_time,permalink_url", limit=40).get("data", []):
    r = {}
    for m in ["blue_reels_play_count", "post_impressions_unique", "post_video_avg_time_watched",
              "post_video_followers", "post_video_social_actions"]:
        x = get(f"{v['id']}/video_insights", metric=m)
        r[m] = x["data"][0]["values"][0]["value"] if x.get("data") else None
    print("FB_REEL", json.dumps({"fecha": v["created_time"][:16], "texto": (v.get("description") or "")[:200],
                                  "link": v.get("permalink_url"), **r}, ensure_ascii=False))
