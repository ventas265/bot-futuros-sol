# Bot de futuros USDT-M (modo papel) en Vercel

Bot de paper trading de futuros USDT-M en Binance: SOLUSDT, velas de 4 horas, apalancamiento 2x. El modo real esta desactivado en la version web (solo papel). Si Binance responde 451 la funcion lo informa y no opera; no usa VPN, proxy ni espejo. No hay codigo de retiros.

## Despliegue (Vercel Hobby, funciones Python, region fra1)
- `vercel.json`: `regions: ["fra1"]` (Frankfurt; Binance responde 451 a IPs de EE. UU.), `maxDuration: 60`, rewrites `/salud`, `/run`, `/estado`.
- `api/salud.py` publico. `api/run.py` y `api/estado.py` exigen el token (`BOT_TOKEN`) en `?token=...` o en la cabecera `Authorization: Bearer ...`.
- Estado del papel (capital, posicion, contadores, ultimas 200 operaciones): un objeto JSON privado en Vercel Blob (`BLOB_READ_WRITE_TOKEN`, lo crea Vercel al conectar el store al proyecto). El sistema de archivos de las funciones es efimero.
- Variables de entorno: ver `.env.example`. `BOT_TOKEN` no va en el repositorio.

## Rutas
- `GET /salud` -> `ok modo=papel region=fra1 estado=blob`
- `GET /run?token=TOKEN` -> una pasada de papel (lee velas de fapi.binance.com y muestra la prueba en la respuesta)
- `GET /estado?token=TOKEN` -> estado del papel en JSON

## Cron externo (UTC)
- horas 0, 4, 8, 12, 16, 20; minutos 1, 3, 7, 12 -> `/run?token=TOKEN`
- todas las horas, minuto 30 -> `/run?token=TOKEN`

## Local
    pip install -r requirements.txt
    python3 test_firma.py
    python3 bot.py        # una pasada en papel (si fapi da 451 usa el espejo spot publico)

Archivos: `config.py` (topes duros, todo por variables de entorno), `fapi.py`, `brokers.py`, `estrategias.py`, `bot.py`, `almacen.py` (Blob), `web.py`, `api/`.
