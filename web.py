"""Capa web para funciones Python de Vercel (region fra1). Mismas salvaguardas que servidor_http.py:
token obligatorio (BOT_TOKEN), una pasada por llamada, 451 de Binance se reporta y no se usa espejo ni proxy."""
import os, sys, io, json, hmac, contextlib, datetime as dt
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import config as C, fapi, bot, almacen, realweb
from brokers import PapelFuturos, RealFuturos

def token_valido(handler):
    tok=os.environ.get("BOT_TOKEN","").strip()
    if not tok: return False
    q=parse_qs(urlsplit(handler.path).query).get("token",[""])[0]
    h=handler.headers.get("Authorization","")
    h=h[7:] if h.startswith("Bearer ") else handler.headers.get("X-Bot-Token","")
    return any(x and hmac.compare_digest(x.strip(),tok) for x in (q,h))

class FuenteTrazada(bot.Fuente):
    """Fuente de fapi SIN espejo: si Binance responde 451 se lanza BloqueoRegion. Guarda lo leido para mostrarlo como prueba."""
    def __init__(self): super().__init__(papel=False); self.traza={}
    def velas(self,s):
        v=super().velas(s); self.traza["velas"]=len(v); self.traza["ultima_cerrada_utc"]=dt.datetime.fromtimestamp(v[-2]["t"]/1000,dt.timezone.utc).isoformat(timespec="minutes"); return v
    def precio(self,s):
        p=super().precio(s); self.traza["precio_fapi"]=p; return p

def pasada():
    """Una pasada por llamada, siempre bajo candado (Blob con caducidad): dos pasadas simultaneas no operan a la vez."""
    if C.MODO=="real":
        if not (C.API_KEY and C.API_SECRET): raise RuntimeError("BOT_MODO=real pero faltan BINANCE_API_KEY y BINANCE_API_SECRET")
        return realweb.pasada_real(FuenteTrazada())
    cand=almacen.Candado("papel")
    if not cand.adquirir(): return 429,"PASADA OMITIDA: hay otra pasada de papel en curso (candado activo, caduca a los 75 s)."
    try:
        fuente=FuenteTrazada(); broker=PapelFuturos(); buf=io.StringIO()
        with contextlib.redirect_stdout(buf): bot.ejecutar(broker,fuente)
        t=fuente.traza
        cab=(f"PASADA PAPEL OK | fuente={C.URL_FAPI.split('//')[1]} (HTTP 200, sin 451) | region={os.environ.get('VERCEL_REGION','?')} | simbolo={','.join(C.SIMBOLOS)} {C.TF_MIN}m L={C.APALANCAMIENTO}x\n"
             f"velas leidas={t.get('velas')} ultima vela cerrada={t.get('ultima_cerrada_utc')} UTC | precio fapi={t.get('precio_fapi')} | estado={'Vercel Blob' if broker.almacen else 'archivo local (efimero)'} | capital papel={broker.e['wallet']:.2f} USDT | posiciones={len(broker.e['pos'])}\n")
        return 200,cab+buf.getvalue()[-1200:]
    finally: cand.liberar()

def limpiar(txt):
    """Nunca devolver claves aunque aparezcan dentro de un mensaje de error."""
    for v in (C.API_KEY,C.API_SECRET,os.environ.get("BOT_TOKEN","")):
        if v and len(v)>=8: txt=txt.replace(v,"[oculto]")
    return txt

class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _r(self,code,txt,tipo="text/plain; charset=utf-8"):
        b=txt.encode(); self.send_response(code); self.send_header("Content-Type",tipo); self.send_header("Content-Length",str(len(b))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(b)
    def servir(self): raise NotImplementedError
    def do_GET(self):
        try: self.servir()
        except fapi.BloqueoRegion as e: self._r(451,"BLOQUEO DE REGION: Binance respondio 451 desde esta region ("+os.environ.get("VERCEL_REGION","?")+"). No se usa VPN ni proxy ni espejo. "+limpiar(str(e))[:120])
        except Exception as e: m=limpiar(repr(e))[:300]; print("ERROR",m,file=sys.stderr); self._r(500,"error: "+m)

def salud(h):
    h._r(200,f"ok modo={C.MODO} region={os.environ.get('VERCEL_REGION','local')} estado={'blob' if almacen.crear() else 'archivo'}")
def run(h):
    if not token_valido(h): return h._r(403,"prohibido")
    code,txt=pasada(); h._r(code,limpiar(txt))
def estado(h):
    if not token_valido(h): return h._r(403,"prohibido")
    e=(almacen.crear_real(C.LOGS).cargar() or {}) if C.MODO=="real" else PapelFuturos().e
    e=dict(e); e["hist"]=e.get("hist",[])[-20:]; h._r(200,json.dumps(e,indent=1),"application/json")
def verificar(h):
    if not token_valido(h): return h._r(403,"prohibido")
    code,txt=realweb.verificar(); h._r(code,limpiar(txt))
