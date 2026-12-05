"""Empaqueta el codigo del bot en src.zip (base64) para desplegar en Vercel sin Git: el conector solo admite pocos archivos por llamada,
asi que todo el codigo Python va en un zip que las funciones de api/ importan (zipimport). Mismo codigo que el repo, sin tests ni datos."""
import zipfile, base64, os, sys
AQUI=os.path.dirname(os.path.abspath(__file__)); SALIDA=sys.argv[1] if len(sys.argv)>1 else os.path.join(AQUI,"..","bot_futuros_deploy")
MODULOS=["config.py","fapi.py","estrategias.py","brokers.py","bot.py","almacen.py","realweb.py","web.py"]
os.makedirs(SALIDA,exist_ok=True); z=os.path.join(SALIDA,"src.zip")
with zipfile.ZipFile(z,"w",zipfile.ZIP_DEFLATED) as f:
    for m in MODULOS: f.write(os.path.join(AQUI,m),m)
open(z+".b64","w").write(base64.b64encode(open(z,"rb").read()).decode())
print(z,os.path.getsize(z),"bytes;",len(open(z+".b64").read()),"caracteres base64")
