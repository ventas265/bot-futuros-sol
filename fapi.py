"""Cliente minimo de Binance USDT-M Futures (fapi) con requests y firma HMAC SHA256.
NO implementa retiros, transferencias ni cambio de modo de posicion. Si Binance responde 451 se aborta (sin VPN ni proxy).
Ordenes condicionales (STOP_MARKET / TAKE_PROFIT_MARKET): desde 2025-12-09 van por POST /fapi/v1/algoOrder con algoType=CONDITIONAL
y triggerPrice (docs oficiales: developers.binance.com, Trade > New Algo Order); /fapi/v1/order las rechaza con -4120."""
import hmac, hashlib, time, requests, urllib.parse
from decimal import Decimal, ROUND_DOWN
import config as C

class BloqueoRegion(Exception): pass
class ErrorBinance(Exception):
    def __init__(self,codigo,msg,ruta=""): super().__init__(f"{ruta} codigo {codigo}: {msg}"); self.codigo=codigo; self.msg=msg

def firmar(secreto,cadena):
    """HMAC SHA256 en hexadecimal de la cadena de parametros (totalParams)."""
    return hmac.new(secreto.encode(),cadena.encode(),hashlib.sha256).hexdigest()

def a_cadena(x):
    """Formato de numero para parametros: sin notacion cientifica."""
    d=Decimal(str(x)); s=format(d,"f"); return s.rstrip("0").rstrip(".") if "." in s else s
def redondea_paso(valor,paso):
    """Redondea hacia abajo al multiplo de 'paso' (stepSize o tickSize) y devuelve cadena con los decimales del paso."""
    p=Decimal(str(paso)); v=Decimal(str(valor))
    q=(v/p).to_integral_value(rounding=ROUND_DOWN)*p
    dec=max(0,-p.normalize().as_tuple().exponent)
    return format(q.quantize(Decimal(1).scaleb(-dec)),"f")

class Publico:
    """Datos de mercado sin clave."""
    def __init__(self,base=None,sesion=None): self.base=base or C.URL_FAPI; self.s=sesion or requests
    def _get(self,ruta,params=None,base=None):
        r=self.s.get((base or self.base)+ruta,params=params,timeout=20)
        if r.status_code==451: raise BloqueoRegion("Binance respondio 451 (ubicacion restringida). Este servidor no puede operar. No se usa VPN ni proxy: ejecutar en un servidor fuera de EE. UU.")
        if r.status_code>=400: raise ErrorBinance(r.status_code,r.text[:300],ruta)
        return r.json()
    def velas(self,simbolo,tf_min,limite=600):
        iv={1:"1m",3:"3m",5:"5m",15:"15m",30:"30m",60:"1h",120:"2h",240:"4h"}[tf_min]
        k=self._get("/fapi/v1/klines",dict(symbol=simbolo,interval=iv,limit=limite))
        return [dict(t=int(x[0]),o=float(x[1]),h=float(x[2]),l=float(x[3]),c=float(x[4]),v=float(x[5]),cierre=int(x[6])) for x in k]
    def precio(self,simbolo): return float(self._get("/fapi/v1/ticker/price",dict(symbol=simbolo))["price"])
    def info(self,simbolo):
        d=[x for x in self._get("/fapi/v1/exchangeInfo")["symbols"] if x["symbol"]==simbolo][0]
        f={x["filterType"]:x for x in d["filters"]}
        return dict(estado=d["status"],tick=f["PRICE_FILTER"]["tickSize"],paso=f["MARKET_LOT_SIZE"]["stepSize"],min_qty=float(f["MARKET_LOT_SIZE"]["minQty"]),
                    max_qty=float(f["MARKET_LOT_SIZE"]["maxQty"]),min_notional=float(f["MIN_NOTIONAL"]["notional"]),trigger_protect=float(d.get("triggerProtect",0.05)))

class Cuenta:
    """Endpoints firmados. Los parametros viajan en el cuerpo (POST) o en la cadena de consulta (GET/DELETE); 'signature' va al final."""
    def __init__(self,key,secret,sesion=None,base=None):
        if not key or not secret: raise RuntimeError("Faltan BINANCE_API_KEY y BINANCE_API_SECRET en el entorno.")
        self.key=key; self.secret=secret; self.s=sesion or requests; self.base=base or C.URL_FAPI
    def _enviar(self,metodo,url,cuerpo,qs,cab):
        if metodo=="POST": return self.s.post(url+("?"+qs if qs else ""),data=cuerpo,headers=cab,timeout=20)
        return self.s.request(metodo,url+"?"+qs,headers=cab,timeout=20)
    def _req(self,metodo,ruta,params=None,base=None):
        p=dict(params or {}); p["recvWindow"]=5000; p["timestamp"]=int(time.time()*1000)
        cadena=urllib.parse.urlencode(p); cadena+="&signature="+firmar(self.secret,cadena)
        cab={"X-MBX-APIKEY":self.key}
        url=(base or self.base)+ruta
        r=self._enviar(metodo,url,cadena if metodo=="POST" else None,"" if metodo=="POST" else cadena,cab)
        if r.status_code==451: raise BloqueoRegion("Binance 451: ubicacion restringida.")
        js=r.json() if r.content else {}
        if r.status_code>=400 or (isinstance(js,dict) and isinstance(js.get("code"),int) and js["code"]<0):
            raise ErrorBinance(js.get("code",r.status_code) if isinstance(js,dict) else r.status_code,(js.get("msg") if isinstance(js,dict) else str(js))[:300],ruta)
        return js
    # --- permisos y modos ---
    def permisos_clave(self): return self._req("GET","/sapi/v1/account/apiRestrictions",base=C.URL_SAPI)   # enableWithdrawals, enableFutures...
    def cuenta(self): return self._req("GET","/fapi/v2/account")
    def modo_posicion(self): return self._req("GET","/fapi/v1/positionSide/dual")["dualSidePosition"]
    def margen_aislado(self,s):
        try: self._req("POST","/fapi/v1/marginType",dict(symbol=s,marginType="ISOLATED"))
        except ErrorBinance as e:
            if e.codigo!=-4046: raise            # -4046: ya estaba en ISOLATED
    def apalancamiento(self,s,L): return self._req("POST","/fapi/v1/leverage",dict(symbol=s,leverage=L))
    # --- posicion y ordenes ---
    def posiciones(self,s=None): return [p for p in self._req("GET","/fapi/v3/positionRisk",dict(symbol=s) if s else {}) if float(p["positionAmt"])!=0]
    def algo_abiertas(self,s=None):
        p={"algoType":"CONDITIONAL"}; 
        if s: p["symbol"]=s
        return self._req("GET","/fapi/v1/openAlgoOrders",p)
    def orden_mercado(self,s,lado,qty,reduce=False):
        p=dict(symbol=s,side=lado,type="MARKET",quantity=qty,newOrderRespType="RESULT")
        if reduce: p["reduceOnly"]="true"
        return self._req("POST","/fapi/v1/order",p)
    def algo(self,s,lado,tipo,trigger,qty,cid):
        """tipo: STOP_MARKET o TAKE_PROFIT_MARKET. reduceOnly con quantity (closePosition no se combina con reduceOnly)."""
        assert tipo in("STOP_MARKET","TAKE_PROFIT_MARKET")
        return self._req("POST","/fapi/v1/algoOrder",dict(algoType="CONDITIONAL",symbol=s,side=lado,type=tipo,triggerPrice=trigger,quantity=qty,reduceOnly="true",workingType="CONTRACT_PRICE",priceProtect="FALSE",clientAlgoId=cid))
    def config_simbolo(self,s):
        """Solo lectura: marginType y leverage vigentes del simbolo (GET /fapi/v1/symbolConfig)."""
        r=self._req("GET","/fapi/v1/symbolConfig",dict(symbol=s)); return r[0] if isinstance(r,list) and r else {}
    def cancelar_algo(self,algo_id): return self._req("DELETE","/fapi/v1/algoOrder",dict(algoId=algo_id))
    def ingresos(self,desde_ms): return self._req("GET","/fapi/v1/income",dict(startTime=desde_ms,limit=1000))
