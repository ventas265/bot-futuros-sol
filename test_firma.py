"""Verifica la firma HMAC SHA256 contra los vectores de prueba publicados por Binance (documentacion oficial)."""
import urllib.parse, fapi
def t(nombre,secreto,cadena,esperado):
    got=fapi.firmar(secreto,cadena); ok=got==esperado; print(("OK   " if ok else "FALLA"),nombre,got[:16]+"..."); return ok
s_f="2b5eb11e18796d12d88f13dc27dbbd02c2cc51ff7059765ed9821957d82bb4d9"   # clave de ejemplo publicada en la doc de futuros
r=[]
# 1) futuros, todo en la cadena de consulta (orden de la doc)
r.append(t("futuros: parametros en query","%s"%s_f,"symbol=BTCUSDT&side=BUY&type=LIMIT&quantity=1&price=9000&timeInForce=GTC&recvWindow=5000&timestamp=1591702613943","3c661234138461fcc7a7d8746c6558c9842d4e10870d2ecbedf7777cad694af9"))
# 2) spot (vector de la doc de spot; mismo algoritmo)
r.append(t("spot: LTCBTC","NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j","symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1&recvWindow=5000&timestamp=1499827319559","c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"))
# 3) los parametros del algoOrder se codifican con urlencode en el mismo orden que se envian
p=dict(algoType="CONDITIONAL",symbol="SOLUSDT",side="SELL",type="STOP_MARKET",triggerPrice="110.55",quantity="9.489",reduceOnly="true",workingType="CONTRACT_PRICE",priceProtect="FALSE",clientAlgoId="sl-1-SOLUSDT",recvWindow=5000,timestamp=1)
cad=urllib.parse.urlencode(p); import hmac,hashlib
r.append(fapi.firmar("k",cad)==hmac.new(b"k",cad.encode(),hashlib.sha256).hexdigest()); print("OK   " if r[-1] else "FALLA","algoOrder: cadena firmada = cadena enviada")
# 4) formato de numeros y redondeo a paso/tick
casos=[(fapi.a_cadena(0.00001),"0.00001"),(fapi.a_cadena(1e-7),"0.0000001"),(fapi.a_cadena(100.0),"100"),(fapi.redondea_paso(9.4899999,"0.001"),"9.489"),(fapi.redondea_paso(110.5575,"0.01"),"110.55"),(fapi.redondea_paso(5,"1"),"5"),(fapi.redondea_paso(0.123456,"0.0001"),"0.1234"),(fapi.redondea_paso(18.99,"1"),"18")]
for a,b in casos:
    r.append(a==b); print("OK   " if a==b else "FALLA",a,"esperado",b)
print("TODO CORRECTO" if all(r) else "HAY FALLOS"); raise SystemExit(0 if all(r) else 1)
