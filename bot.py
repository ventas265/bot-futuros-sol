"""Bot de FUTUROS USDT-M (aislado, apalancado, SL y TP en Binance). Modo papel por defecto.
Uso:  python3 bot.py              una pasada (programar cada 1-5 minutos)
      python3 bot.py --bucle 60   bucle propio cada 60 s (VPS/worker)
      python3 bot.py --estado     estado del papel
Una posicion a la vez, topes duros en config.py. Si Binance responde 451 aborta (sin VPN ni proxy)."""
import csv, datetime as dt, json, os, sys, time
import numpy as np, pandas as pd
import config as C, fapi, estrategias as E
from brokers import PapelFuturos, RealFuturos

def ahora_utc(): return dt.datetime.now(dt.timezone.utc)

class Fuente:
    """Datos en vivo de futuros (fapi). En papel, si fapi da 451, usa el espejo publico de datos SPOT como aproximacion."""
    def __init__(self,papel=False):
        self.pub=fapi.Publico(); self.papel=papel; self.espejo=False
    def _spot(self,ruta,params):
        import requests
        r=requests.get(C.URL_SPOT_ESPEJO+ruta,params=params,timeout=20); r.raise_for_status(); return r.json()
    def velas(self,s):
        try: return self.pub.velas(s,C.TF_MIN,600)
        except fapi.BloqueoRegion:
            if not self.papel: raise
            self.espejo=True; iv={5:"5m",15:"15m",60:"1h",240:"4h"}[C.TF_MIN]
            k=self._spot("/api/v3/klines",dict(symbol=s,interval=iv,limit=600))
            return [dict(t=int(x[0]),o=float(x[1]),h=float(x[2]),l=float(x[3]),c=float(x[4]),v=float(x[5]),cierre=int(x[6])) for x in k]
    def precio(self,s):
        try: return self.pub.precio(s)
        except fapi.BloqueoRegion:
            if not self.papel: raise
            return float(self._spot("/api/v3/ticker/price",dict(symbol=s))["price"])
    def info(self,s):
        try: return self.pub.info(s)
        except fapi.BloqueoRegion:
            if not self.papel: raise
            d=self._spot("/api/v3/exchangeInfo",dict(symbol=s))["symbols"][0]; f={x["filterType"]:x for x in d["filters"]}
            return dict(estado="TRADING",tick=f["PRICE_FILTER"]["tickSize"],paso=f["LOT_SIZE"]["stepSize"],min_qty=float(f["LOT_SIZE"]["minQty"]),max_qty=1e9,min_notional=5.0,trigger_protect=0.05)
    def ahora_ms(self): return int(time.time()*1000)

class Registro:
    CAMPOS=["ts_utc","ts_caracas","modo","simbolo","accion","lado","qty","precio","notional","L","sl","tp","pnl","motivo","equity_despues"]
    def __init__(self,dir_=None,silencioso=False):
        self.dir=dir_ or C.LOGS; os.makedirs(self.dir,exist_ok=True); self.f=os.path.join(self.dir,"operaciones.csv"); self.sil=silencioso
        if not os.path.exists(self.f): csv.writer(open(self.f,"w",newline="")).writerow(self.CAMPOS)
    def op(self,modo,s,accion,lado,qty,precio,notional,L,sl,tp,pnl,motivo,eq,ahora):
        fila=[ahora.isoformat(timespec="seconds"),(ahora-dt.timedelta(hours=4)).isoformat(timespec="seconds"),modo,s,accion,lado,qty,round(precio,6),round(notional,4),L,sl,tp,None if pnl is None else round(pnl,4),motivo,round(eq,4)]
        csv.writer(open(self.f,"a",newline="")).writerow(fila)
        if not self.sil: print("OP",fila)
    def nota(self,t):
        if not self.sil: print(t)
        open(os.path.join(self.dir,"decisiones.log"),"a").write(f"{ahora_utc().isoformat(timespec='seconds')} {t}\n")

def a_df(v):
    k=pd.DataFrame(v)[["t","o","h","l","c","v"]].astype(float); k["t"]=k.t.astype("int64"); return E.preparar(k)

def senal(v):
    """Senal sobre la ultima vela cerrada: (lado, sl_dist, tp_dist, cierre). lado 0 = nada."""
    k=a_df(v); fun=E.FUN[C.ESTRATEGIA]; sig,sl,tp=fun(k,**C.PARAMS)
    s=int(np.nan_to_num(sig[-1])); sl_d=float(np.nan_to_num(sl[-1])); tp_d=float(np.nan_to_num(tp[-1]))
    if C.LADOS=="largo" and s==-1: s=0
    if C.LADOS=="corto" and s==1: s=0
    return s,sl_d,tp_d,float(k.c.iloc[-1])

def ejecutar(broker,fuente=None,reg=None,ahora=None,fondeo_fn=None):
    fuente=fuente or Fuente(papel=(broker.modo=="papel")); reg=reg or Registro(); ahora=ahora or ahora_utc()
    ahora_ms=fuente.ahora_ms(); hoy=ahora.date().isoformat()
    if hasattr(broker,"preflight"): broker.preflight()
    info={};vel={};px={}
    for s in C.SIMBOLOS:
        info[s]=fuente.info(s); vel[s]=[v for v in fuente.velas(s) if v["cierre"]<ahora_ms]; px[s]=fuente.precio(s)
        if info[s]["estado"]!="TRADING": reg.nota(f"{s} no esta en TRADING"); return
    # 1) gestionar posiciones abiertas (SL/TP/tiempo en papel; verificacion de proteccion en real)
    for s in C.SIMBOLOS:
        r=broker.procesar(s,vel[s],info[s],ahora_ms,fondeo_fn)
        if r: reg.op(broker.modo,s,"SALIDA",r["lado"],r["qty"],r["precio"],r["notional"],C.APALANCAMIENTO,None,None,r["pnl"],r["motivo"],broker.equity(px),ahora)
    eq=broker.equity(px); wallet=broker.wallet()
    # 2) parada total
    if eq<=C.PARADA_EQUITY_USDT:
        reg.nota(f"PARADA TOTAL: capital {eq:.2f} <= {C.PARADA_EQUITY_USDT}. Se cierra todo y no se abre nada.")
        for r in broker.cerrar_todo(px,"parada_equity"):
            reg.op(broker.modo,r["simbolo"],"SALIDA",r["lado"],r["qty"],r["precio"],r["notional"],C.APALANCAMIENTO,None,None,r["pnl"],"parada_equity",broker.equity(px),ahora)
        broker.guardar(); return
    # 3) una posicion a la vez
    if broker.hay_posicion(): broker.guardar(); reg.nota(f"posicion abierta, esperando SL/TP | capital {eq:.2f}"); return
    pnl_dia,ops_dia=broker.dia(hoy)
    if -pnl_dia>=C.PERDIDA_DIA_MAX_USDT: broker.guardar(); reg.nota(f"tope de perdida diaria ({pnl_dia:.2f}); no se abre mas hoy"); return
    if ops_dia>=C.MAX_OPS_DIA: broker.guardar(); reg.nota(f"tope de operaciones del dia ({ops_dia})"); return
    # 4) buscar entrada
    for s in C.SIMBOLOS:
        if len(vel[s])<200: reg.nota(f"{s}: pocas velas"); continue
        lado,sl_d,tp_d,cierre=senal(vel[s]); ult=vel[s][-1]
        reg.nota(f"{s} cierre {cierre:.4f} senal={lado} sl={sl_d:.4f} tp={tp_d:.4f} velas={len(vel[s])}")
        if lado==0 or sl_d<=0 or tp_d<=0: continue
        if broker.operado_en_barra(s,ult["cierre"]+1): reg.nota(f"{s}: ya se opero con la senal de esta vela; no se reentra"); continue
        if (ahora_ms-ult["cierre"])>C.RETRASO_MAX_MIN*60000: reg.nota(f"{s}: senal vieja (>{C.RETRASO_MAX_MIN:.0f} min), no se entra"); continue
        if abs(px[s]/cierre-1)>C.DESVIO_MAX_ENTRADA: reg.nota(f"{s}: precio se alejo >{C.DESVIO_MAX_ENTRADA*100:.1f} % de la senal"); continue
        L=C.APALANCAMIENTO
        if 1.0/L-C.MMR<=sl_d/px[s]*1.2: reg.nota(f"{s}: el stop ({sl_d/px[s]*100:.2f} %) queda cerca o mas alla de la liquidacion a {L}x; se omite"); continue
        gest=min(wallet,C.CAPITAL_MAX_USDT); notional=min(gest*C.FRACCION_MARGEN*L,C.NOCIONAL_MAX_USDT)
        if notional/L>broker.disponible()*0.98: notional=broker.disponible()*0.98*L
        qty=float(fapi.redondea_paso(notional/px[s],info[s]["paso"]))
        if qty<info[s]["min_qty"] or qty*px[s]<info[s]["min_notional"]*C.MARGEN_MIN_NOTIONAL: reg.nota(f"{s}: orden de {qty*px[s]:.2f} USDT no alcanza el minimo ({info[s]['min_notional']}); se omite"); continue
        broker.preparar_simbolo(s,info[s])
        f=broker.abrir(s,lado,qty,px[s],sl_d,tp_d,info[s],ahora_ms,L)   # SL/TP se fijan desde el precio de entrada real (igual que el backtest)
        reg.op(broker.modo,s,"ENTRADA",lado,f["qty"],f["precio"],f["notional"],L,round(f["sl"],6),round(f["tp"],6),-f["comision"],f"{C.ESTRATEGIA} {json.dumps(C.PARAMS)}",broker.equity(px),ahora)
        break
    broker.guardar(); reg.nota(f"capital {broker.equity(px):.2f} USDT | modo {broker.modo}")

def main():
    if "--estado" in sys.argv: print(json.dumps(PapelFuturos().e,indent=1)); return
    pausa=int(sys.argv[sys.argv.index("--bucle")+1]) if "--bucle" in sys.argv else 0
    while True:
        try:
            broker=RealFuturos() if C.MODO=="real" else PapelFuturos()
            ejecutar(broker)
        except fapi.BloqueoRegion as e:
            print("BLOQUEO DE REGION:",e); sys.exit(2)
        except Exception as e:
            print("ERROR:",repr(e)[:400])
            if not pausa: sys.exit(1)
        if not pausa: return
        time.sleep(pausa)
if __name__=="__main__": main()
