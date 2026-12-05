"""Senales vectorizadas, UNICA fuente para backtest y bot. Cada funcion devuelve (sig, sl_dist, tp_dist) alineados a la vela de la senal.
Entrada: DataFrame k con columnas t(ms), o, h, l, c, v (velas cerradas) y, tras preparar(), atr y atrp."""
import numpy as np, pandas as pd
def _ema(s,n): return s.ewm(span=n,adjust=False).mean()
def ruptura(k,N,ksl,ktp,vmin,tend):
    hh=k.h.rolling(N).max().shift(1); ll=k.l.rolling(N).min().shift(1); e=_ema(k.c,100); v=k.atrp>vmin
    lo=(k.c>hh)&v; sh=(k.c<ll)&v
    if tend: lo&=k.c>e; sh&=k.c<e
    sig=np.where(lo,1,np.where(sh,-1,0)); return sig,(ksl*k.atr).values,(ktp*k.atr).values
def bollinger(k,nstd,ema_n,ksl,ktp):
    m=k.c.rolling(20).mean(); sd=k.c.rolling(20).std(); e=_ema(k.c,ema_n)
    lo=(k.c<m-nstd*sd)&(k.c>e); sh=(k.c>m+nstd*sd)&(k.c<e)
    sig=np.where(lo,1,np.where(sh,-1,0)); return sig,(ksl*k.atr).values,(ktp*k.atr).values
def ema_cruce(k,fast,slow,ema_t,vmin,ksl,ktp):
    f=_ema(k.c,fast); s=_ema(k.c,slow); e=_ema(k.c,ema_t); up=(f>s)&(f.shift(1)<=s.shift(1)); dn=(f<s)&(f.shift(1)>=s.shift(1)); v=k.atrp>vmin
    lo=up&(k.c>e)&v; sh=dn&(k.c<e)&v
    sig=np.where(lo,1,np.where(sh,-1,0)); return sig,(ksl*k.atr).values,(ktp*k.atr).values
def vwap(k,kdev,ema_n,ksl):
    dia=k.t//86400000; tp=(k.h+k.l+k.c)/3; pv=(tp*k.v).groupby(dia).cumsum(); vv=k.v.groupby(dia).cumsum(); vw=pv/vv
    e=_ema(k.c,ema_n) if ema_n else None
    lo=(k.c<vw-kdev*k.atr); sh=(k.c>vw+kdev*k.atr)
    if e is not None: lo&=k.c>e; sh&=k.c<e
    sig=np.where(lo,1,np.where(sh,-1,0)); return sig,(ksl*k.atr).values,(vw-k.c).abs().values
def catalogo():
    c=[]
    for N in (12,24,48):
        for ksl in (1.0,1.5):
            for ktp in (1.5,3.0):
                for vmin in (0.0,0.002):
                    for t in (0,1): c.append(("ruptura",dict(N=N,ksl=ksl,ktp=ktp,vmin=vmin,tend=t),24))
    for nstd in (2.0,2.5):
        for en in (100,200):
            for ksl in (1.5,2.5):
                for ktp in (1.0,2.0): c.append(("bollinger",dict(nstd=nstd,ema_n=en,ksl=ksl,ktp=ktp),24))
    for fs in ((9,21),(12,26)):
        for et in (100,200):
            for vmin in (0.0,0.002):
                for ktp in (1.5,3.0): c.append(("ema_cruce",dict(fast=fs[0],slow=fs[1],ema_t=et,vmin=vmin,ksl=1.5,ktp=ktp),24))
    for kd in (1.5,2.5):
        for en in (0,200):
            for ksl in (1.5,2.5): c.append(("vwap",dict(kdev=kd,ema_n=en,ksl=ksl),24))
    return c
FUN=dict(ruptura=ruptura,bollinger=bollinger,ema_cruce=ema_cruce,vwap=vwap)

def orb(k,start,dur,R,minr=0.0):
    """Ruptura del rango de apertura de sesion (hora UTC). start en minutos del dia UTC, dur en minutos.
    Primera vela que cierra fuera del rango da la entrada; SL en el lado opuesto del rango; TP = R veces el SL; una por dia."""
    t=k.t.values; dia=t//86400000; mn=(t%86400000)//60000
    sig=np.zeros(len(k),dtype=np.int64); sl=np.zeros(len(k)); tp=np.zeros(len(k))
    h=k.h.values; l=k.l.values; c=k.c.values
    cambios=np.r_[0,np.nonzero(np.diff(dia))[0]+1,len(k)]
    for a,b in zip(cambios[:-1],cambios[1:]):
        m=mn[a:b]; w=np.nonzero((m>=start)&(m<start+dur))[0]
        if len(w)<dur//5*0.8: continue
        hi=h[a:b][w].max(); lo=l[a:b][w].min(); fin=w.max()+1
        if (hi-lo)/c[a+fin-1]<minr: continue
        for j in range(fin,b-a):
            if m[j]>=1410: break
            cj=c[a+j]
            if cj>hi: sig[a+j]=1; sl[a+j]=cj-lo; tp[a+j]=R*(cj-lo); break
            if cj<lo: sig[a+j]=-1; sl[a+j]=hi-cj; tp[a+j]=R*(hi-cj); break
    return sig,sl,tp
FUN["orb"]=orb
def catalogo_orb():
    c=[]
    for st in (0,420,480,810,870):
        for dur in (30,60):
            for R in (1.5,3.0): c.append(("orb",dict(start=st,dur=dur,R=R),150))
    return c

def preparar(k):
    """Agrega ATR(14) y ATR relativo (identico al backtest)."""
    c=k.c; pc=c.shift(1); tr=np.maximum(k.h-k.l,np.maximum((k.h-pc).abs(),(k.l-pc).abs()))
    k["atr"]=tr.rolling(14).mean(); k["atrp"]=k.atr/c
    return k
