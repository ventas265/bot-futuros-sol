"""Brokers de futuros: PapelFuturos (simulado con las mismas reglas del backtest) y RealFuturos (Binance USDT-M)."""
import json, os, math, time, calendar
import config as C, fapi, almacen
from fapi import redondea_paso, a_cadena

TF_MS=lambda: C.TF_MIN*60000

def _lado(s): return "BUY" if s==1 else "SELL"

class PapelFuturos:
    modo="papel"
    def __init__(self,capital=30.0,archivo=None,persistir=True):
        self.archivo=archivo or os.path.join(C.LOGS,"estado_papel.json"); self.persistir=persistir
        self.almacen=almacen.crear() if persistir else None      # Vercel Blob si hay BLOB_READ_WRITE_TOKEN; si no, archivo local
        e=None
        if self.almacen: e=self.almacen.cargar()
        elif persistir:
            os.makedirs(os.path.dirname(self.archivo),exist_ok=True)
            if os.path.exists(self.archivo): e=json.load(open(self.archivo))
        self.e=e or dict(wallet=capital,pos={},ultima_t={},hoy={"fecha":"","pnl":0.0,"ops":0})
    def guardar(self):
        if not self.persistir: return
        if self.almacen: self.almacen.guardar(self.e)
        else: json.dump(self.e,open(self.archivo,"w"),indent=1)
    def _hist(self,**k):
        h=self.e.setdefault("hist",[]); h.append(k); del h[:-200]      # ultimas 200 operaciones, para ver el papel sin logs
    def wallet(self): return self.e["wallet"]
    def equity(self,precios):
        return self.e["wallet"]+sum(p["lado"]*p["qty"]*(precios[s]-p["entrada"]) for s,p in self.e["pos"].items() if s in precios)
    def disponible(self): return self.e["wallet"]-sum(p["margen"] for p in self.e["pos"].values())
    def posicion(self,s): return self.e["pos"].get(s)
    def hay_posicion(self): return bool(self.e["pos"])
    def operado_en_barra(self,s,barra_ms):
        """True si ya se abrio una operacion con la senal de la vela que abre en barra_ms (evita reentrar con la misma senal)."""
        return self.e.setdefault("ent_barra",{}).get(s,0)>=barra_ms
    def dia(self,hoy):
        if self.e["hoy"]["fecha"]!=hoy: self.e["hoy"]=dict(fecha=hoy,pnl=0.0,ops=0)
        return self.e["hoy"]["pnl"],self.e["hoy"]["ops"]
    def preparar_simbolo(self,s,info): pass
    def abrir(self,s,lado,qty,precio,sl_d,tp_d,info,ts_ms,L):
        ent=precio*(1+lado*C.DESLIZAMIENTO); sl_px=ent-lado*sl_d; tp_px=ent+lado*tp_d; fee=qty*ent*C.COMISION; margen=qty*ent/L
        self.e["wallet"]-=fee; self.e["hoy"]["pnl"]-=fee; self.e["hoy"]["ops"]+=1
        self._hist(accion="ENTRADA",s=s,lado=lado,qty=qty,precio=round(ent,4),sl=round(sl_px,4),tp=round(tp_px,4),ts=ts_ms)
        tf=TF_MS(); self.e.setdefault("ent_barra",{})[s]=ts_ms//tf*tf; self.e["pos"][s]=dict(lado=lado,qty=qty,entrada=ent,sl=sl_px,tp=tp_px,margen=margen,L=L,barra=ts_ms//tf*tf)
        # las ultimas velas cerradas se revisan desde la barra de entrada
        self.e["ultima_t"][s]=ts_ms//tf*tf-tf
        return dict(qty=qty,precio=ent,notional=qty*ent,comision=fee,sl=sl_px,tp=tp_px)
    def _cerrar(self,s,px,motivo,fondeo=0.0):
        p=self.e["pos"].pop(s)
        if motivo=="liquidacion": pnl=-p["margen"]; fee=0.0
        else:
            fee=p["qty"]*px*C.COMISION; pnl=p["lado"]*p["qty"]*(px-p["entrada"])-fee-p["lado"]*fondeo*p["qty"]*p["entrada"]
        self.e["wallet"]+=pnl; self.e["hoy"]["pnl"]+=pnl
        self._hist(accion="SALIDA",s=s,motivo=motivo,precio=round(px,4),pnl=round(pnl,4),wallet=round(self.e["wallet"],4))
        return dict(motivo=motivo,precio=px,pnl=pnl,comision=fee,qty=p["qty"],lado=p["lado"],notional=p["qty"]*px)
    def procesar(self,s,velas,info,ahora_ms,fondeo_fn=None):
        """Revisa SL/TP/liquidacion/tiempo con las velas cerradas nuevas (mismo orden y peor caso que el backtest)."""
        out=None; ult=self.e["ultima_t"].get(s,0); tf=TF_MS(); sl_=C.DESLIZAMIENTO
        for v in velas:
            if v["t"]<=ult: continue
            p=self.e["pos"].get(s)
            if not p: break
            if v["t"]<p["barra"]: continue
            lado=p["lado"]
            if v["t"]>p["barra"]:
                # funding acumulado barra a barra; sin dato real se estima 0,01 % cada 8 h (tasa base de Binance)
                f_=fondeo_fn(s,v["t"],v["t"]+tf) if fondeo_fn else 0.0001*tf/(8*3600000.0)
                p["fondo"]=p.get("fondo",0.0)+f_
            fondeo=p.get("fondo",0.0)
            ent=p["entrada"]; liq=ent*(1-lado*(1.0/p["L"]-C.MMR)); primera=(v["t"]==p["barra"])
            liquidado=(v["l"]<=liq) if lado==1 else (v["h"]>=liq)
            sl_hit=(v["l"]<=p["sl"]) if lado==1 else (v["h"]>=p["sl"])
            tp_hit=(v["h"]>=p["tp"]) if lado==1 else (v["l"]<=p["tp"])
            if liquidado: out=self._cerrar(s,liq,"liquidacion",fondeo); break
            if sl_hit:
                base=p["sl"] if primera else (min(v["o"],p["sl"]) if lado==1 else max(v["o"],p["sl"]))
                out=self._cerrar(s,base*(1-lado*sl_),"stop",fondeo); break
            if tp_hit:
                base=p["tp"] if primera else (max(v["o"],p["tp"]) if lado==1 else min(v["o"],p["tp"]))
                out=self._cerrar(s,base*(1-lado*sl_),"take_profit",fondeo); break
            if (v["t"]-p["barra"])//tf>=C.TMAX_VELAS: out=self._cerrar(s,v["c"]*(1-lado*sl_),"tiempo",fondeo); break
        if velas: self.e["ultima_t"][s]=velas[-1]["t"]
        return out
    def cerrar_todo(self,precios,motivo):
        out=[]
        for s in list(self.e["pos"]): 
            r=self._cerrar(s,precios[s]*(1-self.e["pos"][s]["lado"]*C.DESLIZAMIENTO),motivo); r["simbolo"]=s; out.append(r)
        return out

class RealFuturos:
    modo="real"
    def __init__(self,cuenta=None,publico=None):
        if C.CONFIRMO_REAL!="SI_ENTIENDO_EL_RIESGO": raise RuntimeError("Modo real bloqueado: falta BOT_CONFIRMO_REAL=SI_ENTIENDO_EL_RIESGO")
        if C.ACEPTO_PERDIDA_TOTAL!="SI": raise RuntimeError("Modo real bloqueado: falta BOT_ACEPTO_PERDIDA_TOTAL=SI (futuros con apalancamiento pueden perder todo el margen)")
        if C.ACEPTO_SIN_EDGE!="SI": raise RuntimeError("Modo real bloqueado: falta BOT_ACEPTO_SIN_EDGE=SI (el backtest no demostro esperanza positiva robusta)")
        if C.APALANCAMIENTO>C.APALANCAMIENTO_MAX: raise RuntimeError("BOT_L supera BOT_L_MAX")
        self.c=cuenta or fapi.Cuenta(C.API_KEY,C.API_SECRET); self.pub=publico or fapi.Publico()
        self._acc=None; self._pre=0
    # --- verificaciones previas (se repiten cada hora) ---
    def preflight(self):
        if time.time()-self._pre<3600: return
        perm=self.c.permisos_clave()
        if perm.get("enableWithdrawals"): raise RuntimeError("La clave API tiene permiso de RETIROS activado. Abortado: crear una clave sin retiros.")
        if perm.get("enableFutures") is False: raise RuntimeError("La clave no tiene permiso de Futuros.")
        acc=self.c.cuenta()
        if not acc.get("canTrade",True): raise RuntimeError("La cuenta de futuros no puede operar (canTrade=false).")
        if acc.get("multiAssetsMargin"): raise RuntimeError("Modo multi-activos activo: desactivarlo (el bot supone Single-Asset).")
        if self.c.modo_posicion(): raise RuntimeError("Hedge Mode activo: cambiar a One-way (el bot no lo cambia).")
        self._pre=time.time()
    def _acct(self): self._acc=self.c.cuenta(); return self._acc
    def wallet(self): return float(self._acct()["totalWalletBalance"])
    def equity(self,precios=None): return float(self._acct()["totalMarginBalance"])
    def disponible(self): return float(self._acct()["availableBalance"])
    def posicion(self,s):
        ps=self.c.posiciones(s)
        if not ps: return None
        p=ps[0]; amt=float(p["positionAmt"]); lado=1 if amt>0 else -1
        algos=self.c.algo_abiertas(s); ts=None
        for a in algos:
            cid=a.get("clientAlgoId","")
            if cid.startswith(("sl-","tp-")):
                try: ts=int(cid.split("-")[1])*1000
                except Exception: pass
        return dict(lado=lado,qty=abs(amt),entrada=float(p["entryPrice"]),ts=ts,algos=algos)
    def hay_posicion(self): return bool(self.c.posiciones())
    def dia(self,hoy):
        ini=calendar.timegm(time.strptime(hoy,"%Y-%m-%d"))*1000   # 00:00 UTC del dia
        mov=[x for x in self.c.ingresos(ini) if x["incomeType"] in("REALIZED_PNL","COMMISSION","FUNDING_FEE")]
        return sum(float(x["income"]) for x in mov), sum(1 for x in mov if x["incomeType"]=="REALIZED_PNL")
    def operado_en_barra(self,s,barra_ms):
        """Sin estado local: mira en Binance si hubo comision (apertura) desde que abrio la vela de la senal."""
        return any(x["incomeType"]=="COMMISSION" and x.get("symbol",s)==s and int(x.get("time",0))>=barra_ms for x in self.c.ingresos(barra_ms))
    def preparar_simbolo(self,s,info):
        self.c.margen_aislado(s); self.c.apalancamiento(s,C.APALANCAMIENTO)
    def abrir(self,s,lado,qty,precio,sl_d,tp_d,info,ts_ms,L):
        r=self.c.orden_mercado(s,_lado(lado),qty)
        avg=float(r.get("avgPrice") or 0) or precio; ex=float(r.get("executedQty") or qty)
        if ex<=0: raise RuntimeError("La orden de mercado no se ejecuto")
        sl_px=avg-lado*sl_d; tp_px=avg+lado*tp_d
        cs=int(ts_ms/1000); qs=redondea_paso(ex,info["paso"])
        try:
            self.c.algo(s,_lado(-lado),"STOP_MARKET",redondea_paso(sl_px,info["tick"]),qs,f"sl-{cs}-{s}")
            self.c.algo(s,_lado(-lado),"TAKE_PROFIT_MARKET",redondea_paso(tp_px,info["tick"]),qs,f"tp-{cs}-{s}")
        except Exception as e:
            # seguridad: sin proteccion completa no se queda abierto
            for a in self.c.algo_abiertas(s): self.c.cancelar_algo(a["algoId"])
            self.c.orden_mercado(s,_lado(-lado),qs,reduce=True)
            raise RuntimeError(f"No se pudieron colocar SL/TP ({e}); posicion cerrada por seguridad")
        return dict(qty=ex,precio=avg,notional=ex*avg,comision=ex*avg*C.COMISION,sl=sl_px,tp=tp_px)
    def procesar(self,s,velas,info,ahora_ms,fondeo_fn=None):
        p=self.posicion(s)
        if not p:
            for a in self.c.algo_abiertas(s): self.c.cancelar_algo(a["algoId"])   # huerfanas (SL o TP que quedo vivo tras cerrarse el otro)
            return None
        tipos={a.get("orderType") or a.get("type") for a in p["algos"]}
        tf=TF_MS()
        if p["ts"] and ahora_ms>=(p["ts"]//tf*tf)+(C.TMAX_VELAS+1)*tf:
            for a in p["algos"]: self.c.cancelar_algo(a["algoId"])
            r=self.c.orden_mercado(s,_lado(-p["lado"]),redondea_paso(p["qty"],info["paso"]),reduce=True)
            return dict(motivo="tiempo",precio=float(r.get("avgPrice") or 0),pnl=None,qty=p["qty"],lado=p["lado"],notional=0,comision=0)
        if not {"STOP_MARKET","TAKE_PROFIT_MARKET"}<=tipos:
            # proteccion incompleta: se cierra todo
            for a in p["algos"]: self.c.cancelar_algo(a["algoId"])
            r=self.c.orden_mercado(s,_lado(-p["lado"]),redondea_paso(p["qty"],info["paso"]),reduce=True)
            return dict(motivo="proteccion_incompleta",precio=float(r.get("avgPrice") or 0),pnl=None,qty=p["qty"],lado=p["lado"],notional=0,comision=0)
        return None
    def cerrar_todo(self,precios,motivo):
        out=[]
        for p in self.c.posiciones():
            s=p["symbol"]; amt=float(p["positionAmt"]); info=self.pub.info(s)
            for a in self.c.algo_abiertas(s): self.c.cancelar_algo(a["algoId"])
            r=self.c.orden_mercado(s,"SELL" if amt>0 else "BUY",redondea_paso(abs(amt),info["paso"]),reduce=True)
            out.append(dict(simbolo=s,motivo=motivo,precio=float(r.get("avgPrice") or 0),pnl=None,qty=abs(amt),lado=1 if amt>0 else -1,notional=0,comision=0))
        return out
    def guardar(self): pass
