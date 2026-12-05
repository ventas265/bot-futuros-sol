"""Servidor minimo para correr el bot en un servicio web gratuito (Render) con un cron externo.
GET /salud          salud publica (tambien responde GET /)
GET /run?token=...  una pasada del bot (un solo hilo a la vez). El token es BOT_TOKEN (obligatorio).
El bot no guarda estado en modo real (lo deduce de Binance), por eso soporta que el servicio se duerma o reinicie."""
import os, sys, threading, io, contextlib, hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
import config as C, fapi, bot
from brokers import PapelFuturos, RealFuturos
TOKEN=os.environ.get("BOT_TOKEN",""); CERROJO=threading.Lock()
def una_pasada():
    broker=RealFuturos() if C.MODO=="real" else PapelFuturos()
    bot.ejecutar(broker)
class H(BaseHTTPRequestHandler):
    def _r(self,code,txt): b=txt.encode(); self.send_response(code); self.send_header("Content-Type","text/plain; charset=utf-8"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self,*a): pass
    def do_GET(self):
        u=urlsplit(self.path)
        if u.path in ("/","/salud"): return self._r(200,f"ok modo={C.MODO}")
        if u.path=="/run":
            t=parse_qs(u.query).get("token",[""])[0]
            if not TOKEN or not hmac.compare_digest(t,TOKEN): return self._r(403,"prohibido")
            if not CERROJO.acquire(blocking=False): return self._r(429,"ya hay una pasada en curso")
            try:
                buf=io.StringIO()
                with contextlib.redirect_stdout(buf): una_pasada()
                return self._r(200,buf.getvalue()[-1500:] or "ok")
            except fapi.BloqueoRegion as e: return self._r(451,"BLOQUEO DE REGION (451): este servidor no puede operar en Binance. Cambiar la region del servicio. "+str(e)[:100])
            except Exception as e: print("ERROR",repr(e)[:300],file=sys.stderr); return self._r(500,"error: "+repr(e)[:300])
            finally: CERROJO.release()
        self._r(404,"no existe")
if __name__=="__main__":
    port=int(os.environ.get("PORT","10000")); print("servidor en puerto",port,"modo",C.MODO,flush=True)
    ThreadingHTTPServer(("0.0.0.0",port),H).serve_forever()
