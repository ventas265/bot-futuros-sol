# Bot de futuros USDT-M en Vercel (papel por defecto; real con triple confirmacion)

Bot de paper trading de futuros USDT-M en Binance: SOLUSDT, velas de 4 horas, apalancamiento 2x. El modo papel es el predeterminado. El modo real existe en la version web pero solo arranca con `BOT_MODO=real`, las claves de Binance (futuros, SIN retiros) y las tres confirmaciones (`BOT_CONFIRMO_REAL=SI_ENTIENDO_EL_RIESGO`, `BOT_ACEPTO_PERDIDA_TOTAL=SI`, `BOT_ACEPTO_SIN_EDGE=SI`). Si Binance responde 451 la funcion lo informa y no opera; no usa VPN, proxy ni espejo. No hay codigo de retiros.

## Despliegue (Vercel Hobby, funciones Python, region fra1)
- `vercel.json`: `regions: ["fra1"]` (Frankfurt; Binance responde 451 a IPs de EE. UU.), `maxDuration: 60`, rewrites `/salud`, `/run`, `/estado`, `/verificar`.
- `api/salud.py` publico. `api/run.py`, `api/estado.py` y `api/verificar.py` exigen el token (`BOT_TOKEN`) en `?token=...` o en la cabecera `Authorization: Bearer ...`.
- Estado del papel (capital, posicion, contadores, ultimas 200 operaciones): un objeto JSON privado en Vercel Blob (`BLOB_READ_WRITE_TOKEN`, lo crea Vercel al conectar el store al proyecto). El sistema de archivos de las funciones es efimero.
- Modo real (`realweb.py`): Binance manda. Antes de actuar se reconcilia el estado guardado con las posiciones reales; SL y TP son ordenes algo `reduceOnly` en Binance; margen aislado y apalancamiento fijados por API; parada por equity, perdida diaria maxima, maximo de operaciones al dia; aborta si Binance responde 451; no existe codigo de retiros y aborta si la clave los tiene activados. Estado en `bot-futuros/estado_real.json` (ruta separada del papel).
- Candado: una sola pasada a la vez por modo (Blob `candado_<modo>.json`, creado sin sobrescribir, caduca a los 75 s). Otra pasada simultanea recibe 429 y no opera.
- Despliegue sin Git: `empaquetar_vercel.py` genera `src.zip` con los modulos; las funciones de `api/` lo importan.
- Variables de entorno: ver `.env.example`. `BOT_TOKEN` no va en el repositorio.

## Rutas
- `GET /salud` -> `ok modo=papel region=fra1 estado=blob`
- `GET /run?token=TOKEN` -> una pasada de papel (lee velas de fapi.binance.com y muestra la prueba en la respuesta)
- `GET /estado?token=TOKEN` -> estado (papel o real, segun el modo) en JSON
- `GET /verificar?token=TOKEN` -> solo lectura: permisos de la clave, saldo de futuros USDT, modo de posicion, margen y apalancamiento, posiciones abiertas y veredicto; no opera

## Cron externo (UTC)
- horas 0, 4, 8, 12, 16, 20; minutos 1, 3, 7, 12 -> `/run?token=TOKEN`
- todas las horas, minuto 30 -> `/run?token=TOKEN`

## Local
    pip install -r requirements.txt
    python3 test_firma.py
    python3 bot.py        # una pasada en papel (si fapi da 451 usa el espejo spot publico)

Archivos: `config.py` (topes duros, todo por variables de entorno), `fapi.py`, `brokers.py`, `estrategias.py`, `bot.py`, `almacen.py` (Blob), `realweb.py` (modo real web y /verificar), `web.py`, `api/`.
