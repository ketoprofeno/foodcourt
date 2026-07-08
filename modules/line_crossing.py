"""Modulo de conteo de cruces de linea (line crossing).

Cuenta cuantas personas cruzan cada linea configurada, en ambas direcciones
(in/out), usando los anchors configurados como punto de disparo.

Basado en:
https://supervision.roboflow.com/develop/notebooks/count-objects-crossing-the-line/
"""

import numpy as np
import supervision as sv


class LineCrossingModule:
    """Conteo de entradas/salidas por lineas virtuales."""

    nombre = "line_crossing"

    def __init__(self, lineas_config: list, anchors: list) -> None:
        self.lineas = []
        for cfg in lineas_config:
            line_zone = sv.LineZone(
                start=sv.Point(*cfg["start"]),
                end=sv.Point(*cfg["end"]),
                triggering_anchors=anchors,
            )
            annotator = sv.LineZoneAnnotator(
                thickness=2,
                text_thickness=2,
                text_scale=0.6,
                custom_in_text=f"{cfg['nombre']} in",
                custom_out_text=f"{cfg['nombre']} out",
            )
            self.lineas.append({"nombre": cfg["nombre"], "zone": line_zone, "annotator": annotator})

    def procesar(self, frame: np.ndarray, detections: sv.Detections, t_video: float) -> np.ndarray:
        for linea in self.lineas:
            linea["zone"].trigger(detections)
            frame = linea["annotator"].annotate(frame, line_counter=linea["zone"])
        return frame
