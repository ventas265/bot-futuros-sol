"""Configuracion y limites duros del bot de FUTUROS USDT-M. Todo por variables de entorno; ninguna clave en el codigo."""
import os, json
def _f(n,d): return float(os.environ.get(n,d))
def _s(n,d): return os.environ.get(n,d)

# ---- Modo ----
MODO=_s("BOT_MODO","papel")                       # "papel" (defecto) o "real"
CONFIRMO_REAL=_s("BOT_CONFIRMO_REAL","")          # exacto: SI_ENTIENDO_EL_RIESGO
ACEPTO_PERDIDA_TOTAL=_s("BOT_ACEPTO_PERDIDA_TOTAL","")   # exacto: SI  (segunda confirmacion, propia de futuros)
ACEPTO_SIN_EDGE=_s("BOT_ACEPTO_SIN_EDGE","")      # exacto: SI  (tercera: el backtest no demostro esperanza positiva)

# ---- Claves (solo modo real) ----
API_KEY=_s("BINANCE_API_KEY",""); API_SECRET=_s("BINANCE_API_SECRET","")
URL_FAPI=_s("BINANCE_URL_FAPI","https://fapi.binance.com")
URL_SAPI=_s("BINANCE_URL_SAPI","https://api.binance.com")      # solo para verificar permisos de la clave (retiros)
URL_SPOT_ESPEJO="https://data-api.binance.vision"               # espejo publico de datos spot (solo papel, solo si fapi da 451)

# ---- Estrategia (por defecto: la unica con esperanza positiva observada; ver informe) ----
ESTRATEGIA=_s("BOT_ESTRATEGIA","ruptura")
PARAMS=json.loads(_s("BOT_PARAMS",'{"N":55,"ksl":2.0,"ktp":8.0,"vmin":0.0,"tend":1}'))
SIMBOLOS=[s for s in _s("BOT_SIMBOLOS","SOLUSDT").split(",") if s]
TF_MIN=int(_f("BOT_TF_MIN",240))                  # minutos de la vela de la senal: 240 = 4h; 5 o 15 para scalping
TMAX_VELAS=int(_f("BOT_TMAX",200))                # salida por tiempo (en velas); 24 para scalping
LADOS=_s("BOT_LADOS","ambos")                     # ambos | largo | corto

# ---- Apalancamiento y tamano ----
APALANCAMIENTO=int(_f("BOT_L",2))
FRACCION_MARGEN=_f("BOT_FRACCION_MARGEN",1.0)     # parte del capital gestionado usada como margen por operacion
MMR=0.006                                          # margen de mantenimiento supuesto (SOL tramo bajo) para estimar liquidacion

# ---- Limites DUROS ----
APALANCAMIENTO_MAX=int(_f("BOT_L_MAX",20))
CAPITAL_MAX_USDT=_f("BOT_CAPITAL_MAX",40.0)       # tope de capital que el bot gestiona
NOCIONAL_MAX_USDT=_f("BOT_NOCIONAL_MAX",400.0)    # ninguna orden mayor que esto
PARADA_EQUITY_USDT=_f("BOT_PARADA_EQUITY",20.0)   # si el capital total cae a esto: cierra todo, cancela todo, no abre mas
PERDIDA_DIA_MAX_USDT=_f("BOT_PERDIDA_DIA_MAX",6.0)# perdida acumulada del dia UTC (PnL realizado + comisiones + funding)
MAX_OPS_DIA=int(_f("BOT_MAX_OPS_DIA",6))
MARGEN_MIN_NOTIONAL=1.05
RETRASO_MAX_MIN=_f("BOT_RETRASO_MAX_MIN",20)      # solo entra si la vela de la senal cerro hace menos de esto
DESVIO_MAX_ENTRADA=_f("BOT_DESVIO_MAX",0.015)     # no entra si el precio ya se alejo mas de 1,5 % del cierre de la senal

# ---- Costos usados en papel (iguales al backtest) ----
COMISION=0.0005    # taker futuros, nivel regular
DESLIZAMIENTO=0.0003

DIR=os.path.dirname(os.path.abspath(__file__))
LOGS=_s("BOT_LOGS","/tmp/bot_logs" if os.environ.get("VERCEL") else os.path.join(DIR,"logs"))   # en Vercel solo /tmp es escribible (y efimero)
