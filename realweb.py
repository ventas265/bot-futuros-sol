"""Modo REAL en la version web (Vercel, fra1). Misma logica y salvaguardas del bot local (bot.ejecutar + RealFuturos):
- Binance manda: antes de actuar se reconcilia el estado guardado con las posiciones reales de la cuenta.
- Estado del real en ruta separada del Blob (estado_real.json); nunca se mezcla con el papel.
- Candado en Blob con caducidad: dos pasadas simultaneas no pueden operar a la vez.
- Triple confirmacion, margen aislado, L fijado por API, SL/TP reduceOnly, parada por equity, perdida diaria, max ops, abortar con 451: todo en bot.py/brokers.py.
- /verificar solo LEE (permisos de la clave, saldo, modos, posiciones); no envia ordenes ni cambia nada."""
import time, os, datetime as dt
import config as C, fapi, bot, almacen
from brokers import RealFuturos

class RegistroMem(bot.Registro):
    """Registro en memoria (en Vercel el disco es efimero): las operaciones van al estado real."""
    def __init__(self): self.ops=[]; self.notas=[]; self.sil=True
    def op(self,modo,s,accion,lado,qty,precio,notional,L,sl,tp,pnl,motivo,eq,ahora):
        self.ops.append(dict(ts=ahora.isoformat(timespec="seconds"),s=s,accion=accion,lado=lado,qty=qty,precio=round(precio,6),notional=round(notional,4),L=L,sl=sl,tp=tp,pnl=None if pnl is None else round(pnl,4),motivo=motivo,eq=round(eq,4)))
    def nota(self,t): self.notas.append(t)

def _pos_binance(broker):
    out={}
    for p in broker.c.posiciones():
        amt=float(p["positionAmt"]); out[p["symbol"]]=dict(lado=1 if amt>0 else -1,qty=abs(amt),entrada=float(p["entryPrice"]))
    return out

def reconciliar(broker,estado,ahora_iso=""):
    """Compara el estado guardado con las posiciones reales de Binance. SIEMPRE manda Binance: el estado se reescribe con lo real.
    Devuelve la lista de diferencias encontradas (para el registro)."""
    real=_pos_binance(broker); previo=estado.get("pos",{}) or {}; ev=[]
    for s in sorted(set(real)|set(previo)):
        a=previo.get(s); b=real.get(s)
        if a and not b: d="el estado tenia posicion y Binance no (cerrada por SL/TP/liquidacion/manual)"
        elif b and not a: d="Binance tiene una posicion que el estado no conocia"
        elif a["lado"]!=b["lado"] or abs(a["qty"]-b["qty"])>1e-9: d=f"difiere la posicion: estado {a['lado']}x{a['qty']} / Binance {b['lado']}x{b['qty']}"
        else: continue
        ev.append(dict(ts=ahora_iso,accion="RECONCILIACION",s=s,detalle=d+". Manda Binance."))
    estado["pos"]=real
    return ev

def _fin(estado,reg,ev,resultado,ahora):
    h=estado.setdefault("hist",[]); h.extend(ev); h.extend(reg.ops); del h[:-200]
    estado["ult"]=dict(ts=ahora.isoformat(timespec="seconds"),resultado=resultado[:300])

def pasada_real(fuente,store=None,candado=None,broker=None,ahora=None,dir_local=None):
    """Una pasada real protegida por candado. Devuelve (codigo_http, texto)."""
    if C.MODO!="real": raise RuntimeError("pasada_real solo corre con BOT_MODO=real")
    ahora=ahora or bot.ahora_utc(); dir_local=dir_local or C.LOGS
    cand=candado or almacen.Candado("real",dir_local=dir_local)
    if not cand.adquirir(): return 429,"PASADA OMITIDA: hay otra pasada real en curso (candado activo, caduca a los 75 s). No se opero."
    store=store or almacen.crear_real(dir_local); reg=RegistroMem(); estado=None; ev=[]; resultado="ok"
    try:
        estado=store.cargar() or dict(v=1,pos={},hist=[],ult={})
        broker=broker or RealFuturos()                       # exige la triple confirmacion y L<=L_MAX
        pre=float(estado.get("pre_ok",0) or 0)
        if time.time()-pre<3600: broker._pre=pre             # la verificacion de permisos se repite cada hora
        broker.preflight()                                   # retiros / futuros / hedge / multi-activos: aborta si algo esta mal
        estado["pre_ok"]=broker._pre
        ev=reconciliar(broker,estado,ahora.isoformat(timespec="seconds"))      # ANTES de actuar: manda Binance
        bot.ejecutar(broker,fuente,reg,ahora=ahora)
        estado["pos"]=_pos_binance(broker)                   # estado final = lo que dice Binance
        eq=broker.equity(); wal=broker.wallet()
        t=getattr(fuente,"traza",{})
        cab=(f"PASADA REAL OK | fuente={C.URL_FAPI.split('//')[1]} (HTTP 200, sin 451) | region={os.environ.get('VERCEL_REGION','?')} | simbolo={','.join(C.SIMBOLOS)} {C.TF_MIN}m L={C.APALANCAMIENTO}x\n"
             f"velas leidas={t.get('velas')} ultima vela cerrada={t.get('ultima_cerrada_utc')} UTC | precio fapi={t.get('precio_fapi')} | estado=estado_real ({'Vercel Blob' if isinstance(store,almacen.Blob) else 'archivo'}) | equity={eq:.2f} wallet={wal:.2f} USDT | posiciones={len(estado['pos'])} | capital max={C.CAPITAL_MAX_USDT:g}\n")
        if ev: cab+="RECONCILIACION: "+" | ".join(f"{e['s']}: {e['detalle']}" for e in ev)+"\n"
        if reg.ops: cab+="OPERACIONES: "+"; ".join(f"{o['accion']} {o['s']} {o['motivo']}" for o in reg.ops)+"\n"
        resultado="ok"; return 200,cab+"\n".join(reg.notas)[-1200:]
    except BaseException as e:
        resultado="error: "+type(e).__name__+" "+str(e)[:200]; raise
    finally:
        try:
            if estado is not None: _fin(estado,reg,ev,resultado,ahora); store.guardar(estado)
        finally: cand.liberar()

def verificar(cuenta=None,publico=None):
    """Solo lectura. Devuelve (codigo, texto). Nunca imprime la clave ni el secreto."""
    if cuenta is None and not (C.API_KEY and C.API_SECRET): return 200,"VERIFICACION: faltan BINANCE_API_KEY y BINANCE_API_SECRET en el entorno de Vercel. No se leyo nada."
    c=cuenta or fapi.Cuenta(C.API_KEY,C.API_SECRET); pub=publico or fapi.Publico()
    perm=c.permisos_clave(); acc=c.cuenta(); dual=c.modo_posicion(); pos=c.posiciones(); algos=c.algo_abiertas()
    L=[]; mal=[]; aviso=[]
    L.append(f"VERIFICACION (solo lectura) | region={os.environ.get('VERCEL_REGION','local')} | BOT_MODO={C.MODO}")
    L.append("PERMISOS DE LA CLAVE: lectura={} futuros={} retiros={} transferencia_interna={} transferencia_universal={} spot_y_margen={} restriccion_IP={}".format(
        perm.get("enableReading"),perm.get("enableFutures"),perm.get("enableWithdrawals"),perm.get("enableInternalTransfer"),perm.get("permitsUniversalTransfer"),perm.get("enableSpotAndMarginTrading"),perm.get("ipRestrict")))
    if perm.get("enableWithdrawals"): mal.append("la clave tiene RETIROS activados: crear otra sin retiros")
    if perm.get("enableFutures") is False: mal.append("la clave no tiene permiso de Futuros")
    if perm.get("enableInternalTransfer") or perm.get("permitsUniversalTransfer"): aviso.append("la clave permite transferencias entre cuentas (el bot no las usa; mejor apagarlas)")
    if not perm.get("ipRestrict"): aviso.append("sin restriccion de IP (esperado en Vercel; sin retiros el riesgo es solo operar)")
    usdt=[a for a in acc.get("assets",[]) if a.get("asset")=="USDT"]; u=usdt[0] if usdt else {}
    eq=float(acc["totalMarginBalance"]); wal=float(acc["totalWalletBalance"]); disp=float(acc["availableBalance"])
    L.append(f"BILLETERA FUTUROS USDT: wallet={wal:.4f} equity={eq:.4f} disponible={disp:.4f} | USDT: wallet={u.get('walletBalance','?')} disponible={u.get('availableBalance','?')} pnl_no_realizado={u.get('unrealizedProfit','?')}")
    L.append(f"CUENTA: puede_operar={acc.get('canTrade')} multi_activos={acc.get('multiAssetsMargin')} modo_de_posicion={'HEDGE' if dual else 'One-way'}")
    if not acc.get("canTrade",True): mal.append("la cuenta de futuros no puede operar")
    if acc.get("multiAssetsMargin"): mal.append("modo multi-activos activo: desactivarlo")
    if dual: mal.append("Hedge Mode activo: cambiar a One-way")
    for s in C.SIMBOLOS:
        cfg=c.config_simbolo(s)
        L.append(f"{s}: margen={cfg.get('marginType')} apalancamiento={cfg.get('leverage')}x maxNotional={cfg.get('maxNotionalValue')} | el bot fija ISOLATED y {C.APALANCAMIENTO}x al abrir (aqui no se cambia nada)")
    if pos:
        for p in pos: L.append("POSICION ABIERTA: {} cantidad={} entrada={} liquidacion={} no_realizado={}".format(p["symbol"],p["positionAmt"],p["entryPrice"],p.get("liquidationPrice"),p.get("unRealizedProfit")))
        aviso.append("hay posiciones abiertas: el bot no abre otra mientras exista alguna en la cuenta")
    else: L.append("POSICIONES ABIERTAS: ninguna")
    L.append("ORDENES CONDICIONALES ABIERTAS: "+(", ".join(f"{a.get('symbol')} {a.get('orderType') or a.get('type')} @{a.get('triggerPrice')}" for a in algos) if algos else "ninguna"))
    if eq<=C.PARADA_EQUITY_USDT: mal.append(f"equity {eq:.2f} <= BOT_PARADA_EQUITY {C.PARADA_EQUITY_USDT:g}: la parada total cerraria todo y no abriria nada")
    for s in C.SIMBOLOS:
        info=pub.info(s); px=pub.precio(s)
        notional=min(min(wal,C.CAPITAL_MAX_USDT)*C.FRACCION_MARGEN*C.APALANCAMIENTO,C.NOCIONAL_MAX_USDT); notional=min(notional,disp*0.98*C.APALANCAMIENTO)
        qty=float(fapi.redondea_paso(notional/px,info["paso"])); nom=qty*px
        L.append(f"ORDEN ESTIMADA {s}: {qty} a {px} = {nom:.2f} USDT de nocional (minimo {info['min_notional']}) con capital gestionado {min(wal,C.CAPITAL_MAX_USDT):.2f}")
        if qty<info["min_qty"] or nom<info["min_notional"]*C.MARGEN_MIN_NOTIONAL: mal.append(f"{s}: con BOT_CAPITAL_MAX={C.CAPITAL_MAX_USDT:g} la orden no alcanza el minimo de Binance; no abriria")
    conf=dict(BOT_CONFIRMO_REAL=C.CONFIRMO_REAL=="SI_ENTIENDO_EL_RIESGO",BOT_ACEPTO_PERDIDA_TOTAL=C.ACEPTO_PERDIDA_TOTAL=="SI",BOT_ACEPTO_SIN_EDGE=C.ACEPTO_SIN_EDGE=="SI")
    L.append("LIMITES: capital_max={:g} nocional_max={:g} parada_equity={:g} perdida_dia_max={:g} max_ops_dia={} L={}x (L_MAX {}) | confirmaciones: {}".format(C.CAPITAL_MAX_USDT,C.NOCIONAL_MAX_USDT,C.PARADA_EQUITY_USDT,C.PERDIDA_DIA_MAX_USDT,C.MAX_OPS_DIA,C.APALANCAMIENTO,C.APALANCAMIENTO_MAX,", ".join(f"{k}={'ok' if v else 'FALTA'}" for k,v in conf.items())))
    if C.MODO!="real": aviso.append("BOT_MODO no es real: las pasadas siguen en papel")
    elif not all(conf.values()): mal.append("modo real bloqueado: falta alguna de las tres confirmaciones")
    if aviso: L.append("AVISOS: "+" | ".join(aviso))
    L.append("VEREDICTO: "+("NO LISTO: "+" | ".join(mal) if mal else "LISTO (lectura correcta; nada se opero)"))
    return 200,"\n".join(L)
