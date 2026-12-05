import os, sys
_r=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..")
sys.path[:0]=[_r,os.path.join(_r,"src.zip")]   # codigo suelto (repo) o empaquetado en src.zip (despliegue sin Git)
import web
class handler(web.H):
    def servir(self): web.verificar(self)
