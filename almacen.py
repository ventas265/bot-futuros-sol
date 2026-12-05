"""Estado y candado en Vercel Blob (gratis en Hobby, sin tarjeta). Solo se usa si existe BLOB_READ_WRITE_TOKEN; sin token (local) se usa un archivo.
Almacen privado. Rutas separadas: papel (estado_papel.json), real (estado_real.json) y un candado por modo (candado_<modo>.json).
Candado: se crea con allow_overwrite=False (si existe, otra pasada lo tiene); caduca a los TTL segundos y se retira con if_match (etag), asi que
un candado huerfano nunca bloquea mas de TTL y dos pasadas no pueden retirar el mismo candado vencido."""
import json, os, time, datetime as dt
RUTA_PAPEL="bot-futuros/estado_papel.json"
RUTA_REAL="bot-futuros/estado_real.json"
RUTA="bot-futuros/estado_papel.json"                   # compatibilidad

def _sdk():
    from vercel.blob import sync as b
    return b

class Blob:
    def __init__(self,ruta=RUTA_PAPEL,sdk=None):
        self.ruta=ruta; self.b=sdk or _sdk()
    def cargar(self):
        try: r=self.b.get_blob(self.ruta,access="private")
        except self.b.BlobNotFoundError: return None
        return json.loads(r.body.decode())
    def guardar(self,e):
        self.b.put_blob(self.ruta,json.dumps(e).encode(),access="private",content_type="application/json",allow_overwrite=True,cache_control_max_age=60)

class Archivo:
    def __init__(self,ruta): self.ruta=ruta
    def cargar(self):
        return json.load(open(self.ruta)) if os.path.exists(self.ruta) else None
    def guardar(self,e):
        os.makedirs(os.path.dirname(self.ruta),exist_ok=True); json.dump(e,open(self.ruta,"w"),indent=1)

def crear(ruta=RUTA_PAPEL,dir_local=None):
    """Blob si hay BLOB_READ_WRITE_TOKEN; None si no (el llamador usa su archivo)."""
    return Blob(ruta) if os.environ.get("BLOB_READ_WRITE_TOKEN") else None

def crear_real(dir_local):
    """Estado del modo real: Blob (ruta separada) o archivo local."""
    return crear(RUTA_REAL) or Archivo(os.path.join(dir_local,"estado_real.json"))

def _existe(e):
    """Error de 'ya existe' al crear sin allow_overwrite, o de escritura simultanea ('conditional request cannot succeed due to a conflicting
    operation', HTTP 400 visto en produccion cuando dos pasadas crean el candado a la vez). En ambos casos otra pasada lo tiene."""
    m=str(e).lower()
    return getattr(e,"status_code",None) in (409,412) or "exist" in m or "conflict" in m or "conditional request" in m

class Candado:
    """Candado simple con caducidad. adquirir() -> True/False; liberar() solo retira el candado propio."""
    def __init__(self,nombre,ttl=75,sdk=None,dir_local=None):
        self.nombre=nombre; self.ttl=ttl; self.etag=None
        self.ruta=f"bot-futuros/candado_{nombre}.json"
        self.blob=bool(sdk) or bool(os.environ.get("BLOB_READ_WRITE_TOKEN"))
        self.b=(sdk or _sdk()) if self.blob else None
        self.arch=os.path.join(dir_local or "/tmp","candado_"+nombre+".json")
    def _cuerpo(self): return json.dumps({"t":time.time(),"pid":os.getpid()}).encode()
    def adquirir(self):
        return self._adq_blob() if self.blob else self._adq_archivo()
    def _put(self):
        r=self.b.put_blob(self.ruta,self._cuerpo(),access="private",content_type="application/json",allow_overwrite=False,cache_control_max_age=60)
        self.etag=getattr(r,"etag",None)
    def _adq_blob(self):
        for intento in range(2):
            try: self._put(); return True
            except Exception as e:
                if not _existe(e): raise
            # existe: esta vencido?
            try: h=self.b.head_blob(self.ruta)
            except self.b.BlobNotFoundError: continue            # se libero justo ahora: reintenta
            edad=(dt.datetime.now(dt.timezone.utc)-h.uploaded_at).total_seconds()
            if edad<=self.ttl: return False
            try: self.b.delete_blob(self.ruta,if_match=h.etag)   # solo si sigue siendo ese mismo candado vencido
            except Exception: return False                        # otra pasada lo retiro/renovo primero
        return False
    def _adq_archivo(self):
        os.makedirs(os.path.dirname(self.arch),exist_ok=True)
        for intento in range(2):
            try:
                fd=os.open(self.arch,os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.write(fd,self._cuerpo()); os.close(fd); self.etag="archivo"; return True
            except FileExistsError:
                try: edad=time.time()-os.path.getmtime(self.arch)
                except FileNotFoundError: continue
                if edad<=self.ttl: return False
                try: os.remove(self.arch)
                except FileNotFoundError: pass
        return False
    def liberar(self):
        if not self.etag: return
        try:
            if self.blob: self.b.delete_blob(self.ruta,if_match=self.etag)
            elif os.path.exists(self.arch): os.remove(self.arch)
        except Exception: pass                                   # si ya caduco y otro lo tomo, no es nuestro
        self.etag=None
