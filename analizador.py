# core/analizador.py
"""
VERSION EXPERIMENTAL -- reconstruccion deliberada de la version con el
bug de clasificacion conocido: cuando la calibracion dinamica baja el
corte Mediana/Grande por debajo de 5.70, una vela que cae en ese hueco
se etiqueta "Grande N5" (el nivel mas extremo) en vez de excluirse. Esto
ya esta corregido en el bot real (v5) -- aca se deja intacto a proposito.
"""
from typing import Dict, Optional

from config import CUERPO_MEDIANA_MAX, NIVELES_GRANDE, PIP_VALUE_DEFAULT, PIP_VALUE_JPY


def pip_value_para_activo(activo: str) -> float:
    return PIP_VALUE_JPY if "JPY" in activo.upper() else PIP_VALUE_DEFAULT


class AnalizadorVelas:
    def __init__(self, activo: str = "EURUSD-OTC"):
        self.activo = activo
        self.pip = pip_value_para_activo(activo)
        self.umbrales_dinamicos: Optional[Dict] = None

    def actualizar_activo(self, activo: str) -> None:
        self.activo = activo
        self.pip = pip_value_para_activo(activo)

    def actualizar_umbrales_dinamicos(self, umbrales_pips: Dict) -> None:
        self.umbrales_dinamicos = umbrales_pips

    def usar_umbrales_fijos(self) -> None:
        self.umbrales_dinamicos = None

    def clasificar_tamano(self, cuerpo_precio: float) -> str:
        cuerpo_pips = cuerpo_precio / self.pip

        corte_mediana = CUERPO_MEDIANA_MAX
        if self.umbrales_dinamicos and "mediana_max" in self.umbrales_dinamicos:
            corte_mediana = self.umbrales_dinamicos["mediana_max"]

        if cuerpo_pips < corte_mediana:
            return "Mediana"

        for minimo, maximo, nivel in NIVELES_GRANDE:
            if minimo <= cuerpo_pips <= maximo:
                return f"Grande N{nivel}"

        # BUG CONOCIDO (a proposito, sin corregir en esta version): si el
        # umbral dinamico bajo el corte fijo de 5.70, cualquier vela en ese
        # hueco cae aca y se etiqueta como el nivel MAS EXTREMO posible,
        # sin importar su tamano real.
        return f"Grande N{NIVELES_GRANDE[-1][2]}"

    def es_grande(self, tamano: str) -> bool:
        return tamano.startswith("Grande")

    def analizar(self, vela: Dict) -> Dict:
        open_ = vela["open"]
        close = vela["close"]
        high = vela["max"]
        low = vela["min"]

        if close > open_:
            direccion = "alcista"
        elif close < open_:
            direccion = "bajista"
        else:
            direccion = "sin_direccion"

        cuerpo = abs(close - open_)
        rango = high - low

        if direccion == "sin_direccion" or rango == 0:
            mecha_contraria = None
            pct_mecha_contraria = None
        elif direccion == "bajista":
            mecha_contraria = min(open_, close) - low
            pct_mecha_contraria = (mecha_contraria / rango) * 100
        else:
            mecha_contraria = high - max(open_, close)
            pct_mecha_contraria = (mecha_contraria / rango) * 100

        tamano = self.clasificar_tamano(cuerpo)

        return {
            **vela,
            "direccion": direccion,
            "alcista": direccion == "alcista",
            "bajista": direccion == "bajista",
            "cuerpo": cuerpo,
            "cuerpo_pips": cuerpo / self.pip,
            "rango": rango,
            "mecha_contraria": mecha_contraria,
            "pct_mecha_contraria": pct_mecha_contraria,
            "tamano": tamano,
        }
