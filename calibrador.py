# core/calibrador.py
"""
VERSION EXPERIMENTAL -- calibracion dinamica RESTAURADA Y ACTIVA (esto es
lo que, combinado con el fallback de analizador.py, produce el bug real
de clasificacion falsa). En el bot real (v5) este mecanismo se elimino
por completo.
"""
from typing import List, Dict
import statistics

from config import APRENDIZAJE_VELAS_CALIBRACION


class Calibrador:
    def __init__(self):
        self.promedios = {}
        self.umbrales_pips = {}

    def calibrar(self, velas: List[Dict], pip: float) -> Dict:
        if len(velas) < 20:
            return {}

        ventana = velas[-APRENDIZAJE_VELAS_CALIBRACION:]
        cuerpos_pips = [abs(v["close"] - v["open"]) / pip for v in ventana]

        promedio = statistics.mean(cuerpos_pips)
        desviacion = statistics.stdev(cuerpos_pips) if len(cuerpos_pips) > 1 else 0

        self.promedios = {"promedio_cuerpo_pips": promedio, "desviacion_pips": desviacion, "cantidad": len(ventana)}

        self.umbrales_pips = {
            "mediana_max": max(1.0, promedio - 0.2 * desviacion),
        }
        return self.promedios

    def obtener_umbrales_pips(self) -> Dict:
        return self.umbrales_pips
