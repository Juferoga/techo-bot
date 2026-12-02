# techo-bot

Integración con Telegram de Techo, una plataforma de arriendos para estudiantes.

> Proyecto académico, no es un canal oficial de la Universidad Distrital. Todos los datos son falsos.

Vincula un chat con una cuenta del portal, consulta el saldo, crea solicitudes de mantenimiento con
fotos y entrega los avisos que le pide `notifications`. Está hecho con Python,
[python-telegram-bot](https://python-telegram-bot.org/) y aiohttp, y escucha en el puerto 8301.

| Carpeta de `src/techo_bot` | Qué tiene |
| --- | --- |
| `conversation/` | comandos, conversación guiada y el puerto `ChatTransport` |
| `transports/` | adaptadores de Telegram y del modo falso |
| `linking/` | códigos, límite de intentos y repositorio de Postgres |
| `portal/` | puerto y cliente HTTP de las rutas `/bot/*` de `portal-api` |
| `api/` | rutas HTTP, errores y validación |
| `observability/` | registros, métricas y trazas |

## Modos

| `TELEGRAM_TOKEN` | Modo | Qué cambia |
| --- | --- | --- |
| vacío, solo con `APP_ENV` `local` o `dev` | falso | no carga la librería de Telegram ni se conecta a Telegram; existen `/fake/updates` y `/fake/outbox` |
| con valor | real | consulta a Telegram por sondeo (long polling); las rutas `/fake/*` responden 404 |

El modo falso solo se permite con `APP_ENV` `local` o `dev`. En `staging` o `prod` sin
`TELEGRAM_TOKEN` el bot no arranca: termina con código 2 y dice por qué.

El modo falso sigue necesitando Postgres y `portal-api`. **Las rutas `/fake/*` no piden
autenticación**: cualquiera que alcance el puerto puede escribir como cualquier chat. Publica el
puerto solo en `127.0.0.1` o en una red de confianza.

## Cómo se corre

El servicio no crea tablas: necesita la base de `techo-dev` con las migraciones de `techo-db`.
`.env.example` trae valores de juguete para la red de Compose.

```
cp .env.example .env
docker build --tag techo/bot:dev .
docker run --rm --network techo_default --env-file .env --publish 127.0.0.1:8301:8301 techo/bot:dev
```

Todas estas variables son obligatorias: `PORT`, `APP_ENV` (`local`, `dev`,
`staging` o `prod`), `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_SCHEMA`, `DB_USER`, `DB_PASSWORD`,
`PORTAL_API_URL` y `API_KEY_BOT`. `TELEGRAM_TOKEN` es obligatorio en `staging` y `prod`.

La imagen no trae `curl` ni `wget`. Para comprobar su salud usa:

```
python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8301/health')"
```

Las rutas están en [openapi/openapi.yaml](openapi/openapi.yaml). `/health` solo indica que el
proceso responde: no consulta Postgres, Telegram ni `portal-api`.

### Probarlo en modo falso

```
curl -s http://127.0.0.1:8301/link-codes -H 'Content-Type: application/json' \
  -H 'X-Api-Key: techo-local-bot-key' -d '{"userId":"inquilino.demo"}'
curl -s http://127.0.0.1:8301/fake/updates -H 'Content-Type: application/json' \
  -d '{"chatId":1,"text":"/vincular CODIGO"}'
curl -s http://127.0.0.1:8301/fake/updates -H 'Content-Type: application/json' \
  -d '{"chatId":1,"text":"/solicitud"}'
curl -s http://127.0.0.1:8301/fake/outbox
```

`replies` es una lista de textos. Con `photoFileName` en lugar de `text`, el bot adjunta una imagen
PNG de prueba que él mismo genera.

## En el chat

| Comando | Qué hace |
| --- | --- |
| `/start` | saluda y descarta la solicitud que esté a medias |
| `/vincular CODIGO` | vincula el chat con la cuenta que generó el código |
| `/saldo` | muestra el saldo de la cuenta vinculada |
| `/solicitud` | pide el contrato (si hay varios), el tipo de daño, la descripción y hasta 5 fotos |
| `/ayuda` | muestra los comandos y el aviso académico |

Dentro de `/solicitud`, `listo` envía y `cancelar` descarta. La solicitud se crea al escribir
`listo` y después se cargan las fotos. Si `portal-api` no confirma la creación, el bot pide revisar
el portal antes de repetir, porque la solicitud pudo quedar registrada. Si falla una foto, no repite
la solicitud.

## Reglas de seguridad

- Los códigos tienen 6 caracteres sin `0`, `O`, `1`, `I` ni `L`, salen del módulo
  [`secrets`](https://docs.python.org/3/library/secrets.html), vencen en 10 minutos y sirven una vez.
  Pedir uno nuevo anula el anterior que no se haya usado.
- Con 5 intentos fallidos en 15 minutos, el chat no puede intentar más hasta que salga el más
  antiguo de esa ventana. Vincular bien no reinicia la cuenta.
- En modo real solo se atienden chats privados.
- Los registros ocultan el token, la llave de API, la contraseña de la base y las firmas de las URL
  prefirmadas. Esto incluye las trazas de error: python-telegram-bot escribe el token en el mensaje
  de la excepción cuando Telegram lo rechaza. La llave y la contraseña se buscan si tienen al menos
  6 caracteres.

## Registros

Cada petición HTTP deja una línea JSON con `requestId`, `method`, `route` (la plantilla, o
`unmatched` si la ruta no existe), `status` y `durationMs`. `/health` y `/metrics` no se registran.
La línea no lleva datos personales, `chatId`, cuerpos ni cabeceras. De los errores inesperados al
atender una petición o un mensaje se registran el tipo y la pila, sin el texto de la excepción.

## Límites

El límite de intentos y las solicitudes a medias viven en memoria: se pierden al reiniciar y solo
sirven con una réplica. El sondeo de Telegram tampoco admite varias réplicas con el mismo token. Una
solicitud a medias se descarta tras 30 minutos sin mensajes. Solo se adjuntan imágenes enviadas como
foto, no como archivo. `/fake/outbox` guarda los últimos 500 mensajes.

## Cómo se prueba

```
docker build --target test .
```

La construcción falla si fallan las pruebas o la cobertura baja de 80 %. Usan dobles de
`portal-api`, de la API de Telegram y del repositorio; la conversación con fotos se prueba igual en
los dos modos.

Las pruebas del repositorio contra Postgres se omiten si no defines `TEST_DB_HOST`. **Borran las
tablas de vinculación**, así que usa una base desechable, nunca la de `techo-dev`. Con una que ya
tenga las migraciones, en una red propia:

```
docker build --target test --tag techo-bot-test .
docker run --rm --network <red-desechable> \
  --env TEST_DB_HOST=<contenedor-desechable> --env TEST_DB_PASSWORD=<clave-de-bot_app> \
  techo-bot-test python -m pytest tests/linking --no-cov
```

Las dependencias tienen versión exacta en `requirements.txt` y `requirements-test.txt`.

## Licencia

El código y el contenido propio de este repo se publican bajo la
[GNU General Public License, versión 2](LICENSE) (SPDX `GPL-2.0-only`). Las dependencias conservan
sus propias licencias.

## Aviso académico

Proyecto académico, no es un canal oficial de la Universidad Distrital. El bot lo muestra en
`/start` y `/ayuda`. No uses datos reales.

## Comandos de ayuda

Escribe `/ayuda` en el chat para ver los comandos disponibles: `/saldo`, `/solicitud` y `/vincular`.
