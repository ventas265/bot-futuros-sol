"""Estado persistente del modo papel en Vercel Blob (gratis en Hobby, sin tarjeta). Solo se usa si existe BLOB_READ_WRITE_TOKEN.
Almacen privado; un unico objeto JSON pequeno que se sobrescribe en cada pasada. Sin token (local) el bot usa un archivo."""
import json, os
RUTA="bot-futuros/estado_papel.json"

class Blob:
    def __init__(self):
        from vercel.blob import sync as b
        self.b=b
    def cargar(self):
        try: r=self.b.get_blob(RUTA,access="private")
        except self.b.BlobNotFoundError: return None
        return json.loads(r.body.decode())
    def guardar(self,e):
        self.b.put_blob(RUTA,json.dumps(e).encode(),access="private",content_type="application/json",allow_overwrite=True,cache_control_max_age=60)

def crear():
    return Blob() if os.environ.get("BLOB_READ_WRITE_TOKEN") else None
