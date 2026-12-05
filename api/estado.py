import os, sys
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
import web
class handler(web.H):
    def servir(self): web.estado(self)
