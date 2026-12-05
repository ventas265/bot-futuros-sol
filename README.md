# Bot de futuros USDT-M (modo papel por defecto)

Bot de paper trading de futuros USDT-M en Binance, par SOLUSDT, velas de 4 horas, apalancamiento 2x. El modo real esta desactivado por defecto y exige tres confirmaciones explicitas por variables de entorno.

Estado: el codigo se probo contra un intercambio simulado y contra historia; no se ha operado contra la API real de futuros (algunas redes reciben 451). Si Binance responde 451 el proceso aborta; no usa VPN ni proxy. No hay codigo de retiros.

## Archivos de despliegue
- `config.py` configuracion y topes duros (todo por variables de entorno; ninguna clave en el codigo)
- `fapi.py` cliente fapi con firma HMAC SHA256
- `brokers.py` `PapelFuturos` (simulado) y `RealFuturos` (margen aislado, apalancamiento por API, SL y TP reduceOnly por `/fapi/v1/algoOrder`)
- `estrategias.py` senales
- `bot.py` una pasada (`python3 bot.py`), bucle (`--bucle 60`), estado (`--estado`)
- `servidor_http.py` servicio web: `GET /salud` (publico) y `GET /run?token=...` (protegido con `BOT_TOKEN`)

## Probar en local (papel)
    pip install -r requirements.txt
    python3 test_firma.py
    python3 bot.py

## Desplegar en Render (servicio web gratuito, region Frankfurt)
1. Crear un Web Service a partir de este repositorio publico (runtime Docker, region Frankfurt). Fuera de EE. UU.: Binance responde 451 a IPs de EE. UU.
2. En el panel, cargar las variables de entorno de modo papel (ver `render.yaml` y `.env.example`). `BOT_TOKEN` se pega a mano; no va en el repositorio. Dejar `BOT_MODO=papel`.
3. En cron-job.org (gratis, timeout 30 s) crear jobs GET, zona horaria UTC, a `https://TU-SERVICIO.onrender.com/run?token=TU_TOKEN`:
   - horas 0, 4, 8, 12, 16, 20 y minutos 1, 3, 7, 12 (la vela de 4 h cierra a esas horas UTC; la primera llamada despierta el servicio, tarda cerca de 1 minuto y puede dar timeout; es normal)
   - segundo job: todas las horas, minuto 30 (supervisa que el SL y el TP sigan puestos y limpia ordenes huerfanas)
4. El disco del plan gratuito es efimero. En modo papel el estado se pierde al dormirse el servicio; el papel sirve para comprobar que el bot corre. En modo real no se guarda estado (se deduce de Binance).

Comando de build (Docker): el de la imagen (`Dockerfile`).
Comando de arranque: `python3 servidor_http.py`
Puerto: `10000` (o el que inyecte `PORT`).

## Pasar a modo real
1. En Binance, crear una clave API de futuros: solo lectura y trading, sin retiros y sin transferencias. Pegarla solo en el panel del servicio (`BINANCE_API_KEY`, `BINANCE_API_SECRET`); nunca en el repositorio.
2. Cuenta de futuros en modo Single-Asset y One-way (el bot lo verifica y aborta si no).
3. Tres confirmaciones obligatorias en el panel: `BOT_CONFIRMO_REAL=SI_ENTIENDO_EL_RIESGO`, `BOT_ACEPTO_PERDIDA_TOTAL=SI`, `BOT_ACEPTO_SIN_EDGE=SI`, y `BOT_MODO=real`.
4. Transferir a la cartera de futuros solo lo que se acepta perder.
5. Topes por defecto: capital gestionado 40 USDT, nocional maximo 400, parada total si el capital llega a 20, perdida diaria maxima 6, 6 operaciones por dia, una posicion a la vez.
