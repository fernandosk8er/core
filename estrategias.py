# core/estrategias.py
"""
VERSION EXPERIMENTAL INVERTIDA v2 -- final, simplificada a pedido.

Cambios respecto a la version anterior:
- Sin Protocolo Trampa: E1 y E2 disparan UNA sola vez por señal, siempre
  a $1, y no esperan a "revanchar" si pierden. Como ya no hay Fase 2, la
  maquina de estados se reduce a un simple "disponible / ya dispare esta
  vela" -- no hace falta rastrear ganar/perder para decidir una segunda
  apuesta, porque esa segunda apuesta ya no existe.
- E3 fijo en el rango 9-10 movimientos (el que mostro mejor resultado en
  la sesion analizada), ya no editable.
- Todas las direcciones se invierten en el origen de cada señal, igual
  que en la version anterior.
"""
from typing import Dict, Optional, List

from config import (
    E1_MECHA_CONTRARIA_MAX,
    E2_CONDICION1_TOLERANCIA_PCT,
    E2_TOLERANCIA_GIRO_PIPS,
    E2_TOLERANCIA_CONTINUACION_PIPS,
    E2_IGNORAR_ULTIMO_SEGUNDO,
    E2_RUPTURAS_MIN_GIRO,
    E2_RUPTURAS_MIN_CONTINUACION,
    E2_MARGEN_MINIMO_EJECUCION_SEG,
    E2_VENTANAS_POR_TIMEFRAME,
    E3_MIN_MOVIMIENTOS_PERDEDOR,
    E3_MAX_MOVIMIENTOS_PERDEDOR,
)


def _invertir(direccion: str) -> str:
    """INVERTIDO A PROPOSITO: compra<->venta en el origen de cada señal."""
    return "PUT" if direccion == "CALL" else "CALL"


class Estrategias:
    def __init__(self):
        self.pip = 0.0001

        # E1: solo hace falta saber si ya dispare en esta vela cerrada
        # (evita procesar la misma vela dos veces si algo la re-evalua)
        self.e1_ultima_vela_procesada = None

        # E2: igual que siempre, una señal por vela en formacion
        self.e2_disponible_esta_vela = True

        # E3: fijo, no editable
        self.e3_min_movimientos = E3_MIN_MOVIMIENTOS_PERDEDOR
        self.e3_max_movimientos = E3_MAX_MOVIMIENTOS_PERDEDOR

    def actualizar_pip(self, pip: float) -> None:
        self.pip = pip

    def reiniciar_para_nueva_vela(self) -> None:
        self.e2_disponible_esta_vela = True

    def reiniciar_estado_mercado(self) -> None:
        """Al cambiar de activo/temporalidad, no hay estado de fases que limpiar
        (ya no existen) -- solo se reinician los flags de 'una vez por vela'."""
        self.e1_ultima_vela_procesada = None
        self.e2_disponible_esta_vela = True

    # ================================================================
    # E1 -- sin Fase 2. Dispara una vez por vela de liquidez, a $1, y
    # queda libre de inmediato para la proxima vela que califique.
    # ================================================================

    def _e1_autorizado(self, vela: Dict) -> bool:
        if vela["direccion"] == "sin_direccion":
            return False
        if not vela["tamano"].startswith("Grande"):
            return False
        if vela["pct_mecha_contraria"] is None:
            return False
        return vela["pct_mecha_contraria"] <= E1_MECHA_CONTRARIA_MAX

    @staticmethod
    def _bucket_porcentaje(pct: float, ancho: float = 2.0) -> str:
        piso = int(pct // ancho) * ancho
        techo = piso + ancho
        return f"{piso:.0f}-{techo:.0f}%"

    def procesar_cierre_e1(self, vela_cerrada: Dict) -> Optional[Dict]:
        vela_id = vela_cerrada.get("from")
        if vela_id == self.e1_ultima_vela_procesada:
            return None  # ya se proceso esta misma vela, no repetir
        self.e1_ultima_vela_procesada = vela_id

        if not self._e1_autorizado(vela_cerrada):
            return None

        tipo_orden_original = "PUT" if vela_cerrada["direccion"] == "alcista" else "CALL"
        tipo_orden = _invertir(tipo_orden_original)  # INVERTIDO A PROPOSITO
        bucket_mecha = self._bucket_porcentaje(vela_cerrada["pct_mecha_contraria"])
        return {
            "estrategia": "E1",
            "direccion": tipo_orden,
            "razon": f"[INVERTIDO, sin trampa] Liquidez, {vela_cerrada['tamano']}, mecha {bucket_mecha}",
            "precio": vela_cerrada["close"],
            "tamano": vela_cerrada["tamano"],
            "monto_multiplicador": 1.0,
            "fase": 1,
        }

    # ================================================================
    # E2 -- sin Fase 2. Dispara una vez por vela en formacion, a $1.
    # ================================================================

    def _contar_rupturas(self, ticks_ventana: List[Dict], lado: str, max_ref: float, min_ref: float) -> List[Dict]:
        rupturas = []
        extremo = max_ref if lado == "max" else min_ref
        for t in ticks_ventana:
            if lado == "max" and t["precio"] > extremo:
                rupturas.append(t)
                extremo = t["precio"]
            elif lado == "min" and t["precio"] < extremo:
                rupturas.append(t)
                extremo = t["precio"]
        return rupturas

    def _hay_movimiento_contrario(self, ticks_ventana, lado, tolerancia_pips, limite_ignorar_segundo):
        contrario_signo = -1 if lado == "max" else 1
        for i in range(1, len(ticks_ventana)):
            actual = ticks_ventana[i]
            if actual["segundo"] >= limite_ignorar_segundo:
                continue
            diff = actual["precio"] - ticks_ventana[i - 1]["precio"]
            signo = 1 if diff > 0 else (-1 if diff < 0 else 0)
            if signo == contrario_signo and abs(diff) / self.pip > tolerancia_pips:
                return True
        return False

    def evaluar_e2_tick(self, ticks_vela, vela_en_formacion, segundo_actual, duracion_total):
        if not self.e2_disponible_esta_vela:
            return None

        ventanas = E2_VENTANAS_POR_TIMEFRAME.get(duracion_total)
        if ventanas is None:
            return None

        seg_cond1 = duracion_total - ventanas["condicion1_seg_antes_cierre"]
        seg_ruptura = duracion_total - ventanas["ruptura_seg_antes_cierre"]

        if segundo_actual < seg_ruptura:
            return None
        if duracion_total - segundo_actual < E2_MARGEN_MINIMO_EJECUCION_SEG:
            return None

        ticks_hasta_cond1 = [t for t in ticks_vela if t["segundo"] <= seg_cond1]
        if len(ticks_hasta_cond1) < 3:
            return None

        precios = [t["precio"] for t in ticks_hasta_cond1]
        max_hasta_cond1, min_hasta_cond1 = max(precios), min(precios)
        price_cond1 = ticks_hasta_cond1[-1]["precio"]

        rango_total_vela = vela_en_formacion["max"] - vela_en_formacion["min"]
        if rango_total_vela == 0:
            return None

        diff_max_pct = (max_hasta_cond1 - price_cond1) / rango_total_vela * 100
        diff_min_pct = (price_cond1 - min_hasta_cond1) / rango_total_vela * 100

        ticks_ventana = [t for t in ticks_vela if t["segundo"] > seg_ruptura]
        limite_ignorar = duracion_total - E2_IGNORAR_ULTIMO_SEGUNDO

        candidatos = []
        for lado, cumple in [("max", diff_max_pct <= E2_CONDICION1_TOLERANCIA_PCT),
                               ("min", diff_min_pct <= E2_CONDICION1_TOLERANCIA_PCT)]:
            if not cumple:
                continue
            rupturas = self._contar_rupturas(ticks_ventana, lado, max_hasta_cond1, min_hasta_cond1)
            num = len(rupturas)
            if num == E2_RUPTURAS_MIN_GIRO:
                tolerancia, rama = E2_TOLERANCIA_GIRO_PIPS, "GIRO"
            elif num >= E2_RUPTURAS_MIN_CONTINUACION:
                tolerancia, rama = E2_TOLERANCIA_CONTINUACION_PIPS, "CONTINUACION"
            else:
                continue
            if self._hay_movimiento_contrario(ticks_ventana, lado, tolerancia, limite_ignorar):
                continue
            candidatos.append({"lado": lado, "rama": rama, "rupturas": num})

        if not candidatos:
            return None

        direccion_vela = "alcista" if vela_en_formacion["close"] > vela_en_formacion["open"] else "bajista"
        if len(candidatos) == 2:
            lado_preferido = "max" if direccion_vela == "alcista" else "min"
            resultado = next(c for c in candidatos if c["lado"] == lado_preferido)
        else:
            resultado = candidatos[0]

        self.e2_disponible_esta_vela = False

        if resultado["rama"] == "GIRO":
            direccion_original = "PUT" if direccion_vela == "alcista" else "CALL"
        else:
            direccion_original = "CALL" if direccion_vela == "alcista" else "PUT"
        direccion = _invertir(direccion_original)  # INVERTIDO A PROPOSITO

        return {
            "estrategia": "E2",
            "direccion": direccion,
            "razon": f"[INVERTIDO, sin trampa] Rafaga {resultado['rama']}, {resultado['rupturas']} rupturas, lado {resultado['lado']}",
            "precio": vela_en_formacion["close"],
            "tamano": vela_en_formacion.get("tamano", "DESCONOCIDO"),
            "monto_multiplicador": 1.0,
            "fase": 1,
        }

    # ================================================================
    # E3 -- fijo en el rango 9-10 movimientos, invertido
    # ================================================================

    def evaluar_e3(self, vela_cerrada: Dict, ticks_de_la_vela: List[Dict]) -> Optional[Dict]:
        if vela_cerrada["direccion"] == "sin_direccion":
            return None
        if len(ticks_de_la_vela) < 2:
            return None

        movimientos = []
        for i in range(1, len(ticks_de_la_vela)):
            diff = ticks_de_la_vela[i]["precio"] - ticks_de_la_vela[i - 1]["precio"]
            if diff != 0:
                movimientos.append(diff)

        if vela_cerrada["direccion"] == "alcista":
            movimientos_perdedor = [m for m in movimientos if m < 0]
            tipo_orden_original = "CALL"
        else:
            movimientos_perdedor = [m for m in movimientos if m > 0]
            tipo_orden_original = "PUT"

        num_perdedor = len(movimientos_perdedor)
        if num_perdedor < self.e3_min_movimientos or num_perdedor > self.e3_max_movimientos:
            return None

        tipo_orden = _invertir(tipo_orden_original)  # INVERTIDO A PROPOSITO

        return {
            "estrategia": "E3",
            "direccion": tipo_orden,
            "razon": f"[INVERTIDO] Desinteres: {num_perdedor} mov. perdedor (fijo 9-10)",
            "precio": vela_cerrada["close"],
            "tamano": vela_cerrada.get("tamano", "DESCONOCIDO"),
            "monto_multiplicador": 1.0,
        }
