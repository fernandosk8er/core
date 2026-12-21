# core/gestor.py
"""
VERSION EXPERIMENTAL INVERTIDA v2 -- sin Cazador (ya no hay doble perdida
que bloquee nada, porque no existe Fase 2), sin aprendizaje adaptativo
(ninguna señal se filtra por confianza), monto SIEMPRE fijo a $1.
"""
import time
from typing import Dict, Optional

from broker.iqoption_broker import IQOptionBroker
from core.estrategias import Estrategias
from utils.logger import get_logger
from utils.persistencia import Persistencia
from utils.shared_state import estado
from config import MONTO_FIJO

logger = get_logger("gestor")


class GestorOperaciones:
    def __init__(self, broker: IQOptionBroker, estrategias: Estrategias):
        self.broker = broker
        self.estrategias = estrategias
        self.operaciones_activas = []

    def ejecutar_senal(self, senal: Dict, duracion: int) -> Optional[int]:
        direccion = senal.get("direccion")
        if not direccion:
            return None

        monto = MONTO_FIJO  # SIEMPRE $1, sin excepcion, sin importar la estrategia
        id_orden = self.broker.colocar_orden(direccion, monto, duracion)
        if not id_orden:
            logger.warning(f"No se pudo colocar la orden de {senal.get('estrategia')} ({direccion})")
            return None

        self.operaciones_activas.append({
            "id": id_orden, "timestamp": time.time(), "duracion": duracion, "direccion": direccion,
            "estrategia": senal.get("estrategia", "DESCONOCIDA"), "razon": senal.get("razon", ""),
            "tamano": senal.get("tamano", ""), "precio": senal.get("precio", 0), "monto": monto,
        })

        Persistencia.guardar_operacion({
            "id": id_orden, "timestamp": time.time(), "timestamp_str": time.strftime("%Y-%m-%d %H:%M:%S"),
            "activo": self.broker.activo, "direccion": direccion, "estrategia": senal.get("estrategia", "DESCONOCIDA"),
            "precio": senal.get("precio", 0), "razon": senal.get("razon", ""), "tamano": senal.get("tamano", ""),
            "monto": monto, "resultado": None, "monto_ganado": 0,
        })

        estado.set("ultima_senal", senal)
        estado.agregar_log(f"{senal.get('estrategia')} {direccion} @ {senal.get('precio', 0):.5f} ($1.00)", "SEÑAL")
        logger.info(f"Orden colocada: id={id_orden} {senal.get('estrategia')} {direccion} monto=$1.00")
        return id_orden

    def verificar_operaciones(self) -> None:
        ahora = time.time()
        terminadas = []

        for op in self.operaciones_activas:
            if ahora - op["timestamp"] > op["duracion"] + 35:
                resultado = self.broker.verificar_orden(op["id"])
                if resultado is None:
                    continue

                ganado, monto_reportado = resultado
                op["resultado"] = "WIN" if ganado else "LOSS"
                op["monto_ganado"] = monto_reportado if ganado else -op["monto"]
                terminadas.append(op)

                Persistencia.actualizar_operacion(op["id"], {"resultado": op["resultado"], "monto_ganado": op["monto_ganado"]})

                if ganado:
                    estado.agregar_log(f"WIN +${monto_reportado:.2f} - {op['estrategia']}", "WIN")
                    logger.info(f"Orden {op['id']} ({op['estrategia']}): WIN +${monto_reportado:.2f}")
                else:
                    estado.agregar_log(f"LOSS -${op['monto']:.2f} - {op['estrategia']}", "LOSS")
                    logger.info(f"Orden {op['id']} ({op['estrategia']}): LOSS -${op['monto']:.2f}")

        for op in terminadas:
            self.operaciones_activas.remove(op)

        stats = Persistencia.obtener_estadisticas()
        estado.actualizar_estadisticas(stats)
        estado.set("operaciones_activas_count", len(self.operaciones_activas))
