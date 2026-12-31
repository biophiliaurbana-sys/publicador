# Instrucciones para cualquier IA (Claude, Codex, Gemini, DeepSeek, una IA local…)

Este repo publica videos en Instagram, Facebook y YouTube a su hora. Lee README.md primero.
El repo es **público**: nunca escribas aquí nombres de páginas, IDs de planillas, correos ni llaves.
Todo lo del dueño vive en su planilla (pestañas `cola`, `paginas`, `otros`) y en los *secrets* del repo.

Pedidos típicos:
- "Sube el video X a la página Y a tal hora" → `python encolar.py --pagina Y --video X --hora "AAAA-MM-DD HH:MM" --texto "..."`.
  Las páginas válidas son las de la columna A de la pestaña `paginas`. Varios videos → un `encolar.py` por video.
- "¿Qué hay en la cola?" → pestaña `cola`; la columna G dice el estado de cada video.
- "Saca/cambia un video" → borra o edita su fila, solo si la columna G no dice ✅.
- "Frena tal video" → `python frenar.py <link de Drive>` (pone ⛔ en la columna G; no borra nada).
- "Pon cámara rápida del minuto A al B" → columna K de su fila: `0:41-0:47 x3` (varios tramos, separados por `;`). En la
  siguiente vuelta el publicador cambia el video de Drive por el arreglado (mismo link) y recién después lo publica.
- "Agrega una página" → una fila nueva en la pestaña `paginas` + sus secretos `META_...`/`YT_...` (los guarda el dueño).
- Páginas que se arman solas (columna "repo"): su cola son los *releases* de ese repo privado, con una marca oculta
  (ver `redes/github.py`); frenar = poner ⛔ al inicio del título del release. `"redes": ["youtube"]` en la marca
  publica solo en esas redes. `"prueba": "auto"` (o `"manual"`) sube a Instagram como Reel de prueba (Trial Reel):
  solo lo ven no seguidores; con "auto" Instagram lo comparte a tus seguidores si le va bien en 72 h.
- **YouTube por adelantado**: todo lo que sale en las próximas 72 h (YT_ANTES_HORAS) se sube antes a YouTube, privado y
  con la hora de publicación puesta (1 por hora, YT_ANTES_POR_VUELTA, para no gastar el cupo de golpe). El estado
  guarda `"yt_programado"`. La columna K de `paginas` da más días de anticipación a una página (ej. 30). Si cambias la
  fecha u hora en la cola, también se cambia en YouTube; el texto o el video ya subidos, no. Si después se frena (⛔), el video se deja privado en YouTube y no sale.
  `"youtube": {"titulo": "...", "descripcion": "...", "etiquetas": ["..."]}` en la marca cambia título, descripción
  y etiquetas solo en YouTube (cada campo es opcional; si falta, usa la primera línea y el texto de siempre).
- "¿Por qué no salió?" → columna G de su fila, los avisos (issues con etiqueta `resumen`) y la última corrida de
  *Actions → Publicar*.

Cómo se despierta: una tarea de cron-job.org (cuenta del dueño) lanza *Publicar* cada 15 min con una llave de
GitHub que solo puede correr Actions. Si nada sale en horas, revisa primero esa tarea.

Secretos (solo nombres, nunca valores): `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH` (Drive y planilla);
opcional `YT_CLIENT_ID`, `YT_CLIENT_SECRET` (otro proyecto de Google solo para YouTube); uno `META_...` y/o `YT_...` por
página (sus nombres están en la pestaña `paginas`); `LLAVE_REPOS` (lee los repos privados de las páginas que se arman
solas; con permiso Actions para relanzarlas; si un repo es de otra cuenta u organización, una llave aparte
en el secreto `LLAVE_<DUEÑO>`, ej. `LLAVE_MI_ORG` para github.com/mi-org/...). Variable: `HOJA_COLA` (ID de la planilla).

Reglas:
- Nunca publiques al instante: todo va a la cola con fecha y hora.
- Nunca escribas llaves en archivos que se suban a GitHub ni en mensajes; viven en `.env` (ignorado por git) y en los
  *secrets*. No le pidas llaves al dueño en el chat: dile en qué secreto guardarlas.
- Los videos ya publicados (✅) se borran solos (Drive → papelera; releases → se quita el .mp4). Nada más se borra sin preguntar.
- Pide confirmación antes de encolar si la página, la hora o el texto no están claros.
- Prueba los cambios con *Run workflow* → "Solo probar" antes de darlos por buenos.
- Un cambio hecho por una IA a `.github/workflows/` en un repo público queda "action_required" hasta que el dueño lo
  apruebe en la web: evita tocar los workflows.

Arreglar errores:
- Mira la corrida de *Actions → Publicar* que falló y el aviso (issue) que abrió. "Solo probar" revisa llaves y cola;
  "prueba_youtube" sube un video privado de 3 s a cada canal.
- `invalid_grant` en YouTube = la llave venció (si la app de Google está en modo "Prueba", cada 7 días):
  `python autorizar_google.py --youtube` en el PC y el dueño la pega en su secreto `YT_...`.
- Llave de Meta inválida o vencida: sacar otra de página que no venza (Explorador de la API Graph) y guardarla en su `META_...`.

## Cambiar la portada de un video (páginas que se arman solas)
En el repo de la página, sube la imagen (jpg 1080x1920, menos de 2 MB) y agrega a `portadas.json`
`{"release": "<etiqueta del release>", "imagen": "portadas/<archivo>.jpg"}`. En la siguiente vuelta el publicador:
si el video ya salió, cambia la portada en Facebook y YouTube (Instagram no se puede por API); si aún no sale,
reemplaza la portada del release. Marca la entrada con `"hecho": true` y el resultado.

## Para que un video no salga dos veces
Antes de subir a cada red se anota `"subiendo": "<red>"` en el estado del video (release o columna H) y al terminar se cambia por
`hechas`. Guardar se reintenta ~1 minuto si GitHub o Google fallan (`redes/reintentos.py`). Si no se puede anotar, no se sube. Si una
corrida encuentra `subiendo` de la anterior, no sabe si salió: no lo repite, lo pone en `dudas`, avisa para revisarlo a mano y conserva el video.

## Probar 2 ganchos en Facebook (prueba A/B)
Si un release trae, además del video, un `gancho-b.mp4` (el mismo video con otro comienzo), a su hora el publicador sube los dos a
Facebook como borrador y crea una prueba A/B (`redes/ganchos.py`): Facebook muestra cada uno a gente distinta durante 2 horas
(`GANCHOS_MINUTOS`), gana el que la gente mira más tiempo y solo ese queda publicado en la página. El título del release dice
"🧪 Facebook prueba 2 ganchos" y después "ganó el gancho A" o "B"; los números quedan en `"ab"` dentro del estado.
- YouTube e Instagram reciben siempre el video de siempre (gancho A).
- La llave `META_...` de la página necesita el permiso `pages_manage_engagement`. "Solo probar" dice si lo tiene.
- Si falta el permiso o Facebook no acepta la prueba, el video sale normal con el gancho A y el motivo queda en `ab.fallo`.
- Con pocas vistas el ganador es solo una pista: compara varias pruebas antes de cambiar la forma de escribir.

## Volver a tener el video de algo ya publicado (para recopilaciones)
Al publicar, el publicador borra el video adjunto del release (para no llenar GitHub). Si la página lo necesita de nuevo
(ej. un video "top" que junta los más vistos), agrega en su repo un `recuperar.json` con `[{"release": "<etiqueta>"}, …]`.
En la siguiente vuelta el publicador baja cada video desde Facebook (con la llave de la página) y lo adjunta de nuevo a su
release como `video.mp4`. Marca cada entrada con `"hecho": true` y el resultado.

## Instagram por el casillero de Google Cloud (todas las páginas)
Desde el 16-dic-2026 TODO video de Instagram (todas las páginas, Reel normal o de prueba) va por el casillero: video → bucket privado → enlace de 1 hora → Instagram lo baja (`video_url`) → se borra. Si el casillero falla en un Reel normal, se usa la subida por partes de antes como respaldo. Si Meta responde 500 "is_transient" al publicar, se reintenta el mismo contenedor (no duplica).

### Reels de prueba
Instagram solo deja el Reel como "de prueba" si recibe el video **por enlace** (`video_url`). Si se sube por partes, lo publica como Reel normal. Además, Meta rechaza los enlaces de sus propios servidores (fbcdn). Por eso el Reel de prueba (columna I = auto/manual) pasa por un **casillero**: un bucket privado de Google Cloud Storage (`redes/casillero.py`).
- GitHub entra sin llave, con Workload Identity Federation: paso "Entrar al casillero" de `publicar.yml`, con permiso `id-token: write`.
- Variables del repo (no son secretas): `CASILLERO` (nombre del bucket), `CASILLERO_PROVEEDOR` (`projects/<número>/locations/global/workloadIdentityPools/<pool>/providers/<proveedor>`) y `CASILLERO_CUENTA` (correo de la cuenta de servicio, con `roles/storage.objectAdmin` en el bucket, Token Creator sobre sí misma y `workloadIdentityUser` para este repo).
- El enlace dura 1 hora. Después de usarlo se borra el archivo, y el bucket borra solo todo lo que tenga más de 1 día.
- Si las variables no están, los Reels normales salen igual y solo el de prueba queda reintentando.

## Buscar música en el catálogo de Instagram (solo mira, no publica)
*Actions → Buscar música*: canciones separadas por `;` y el nombre del secreto `META_...` de la página. Muestra el `audio_id` de cada una (`buscar_musica.py`). El publicador todavía NO pone música del catálogo al publicar.
