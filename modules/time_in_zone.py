"""Modulo de tiempo en zona (time in zone).

Mide cuanto tiempo lleva cada persona dentro de cada zona poligonal y lo
muestra como etiqueta sobre su bounding box.

Basado en: https://github.com/roboflow/supervision/tree/develop/examples/time_in_zone
"""

import numpy as np
import supervision as sv

from utils.timers import ClockBasedTimer, FPSBasedTimer


class TimeInZoneModule:
    """Tiempo de permanencia por persona dentro de cada zona."""

    nombre = "time_in_zone"

    def __init__(self, zonas: list, config: dict, fps: float) -> None:
        # opcional: limitar el modulo a ciertas zonas por nombre
        nombres = config.get("zonas")
        if nombres:
            desconocidas = set(nombres) - {z["nombre"] for z in zonas}
            if desconocidas:
                print(f"time_in_zone: zonas no encontradas: {', '.join(desconocidas)}")
            zonas = [z for z in zonas if z["nombre"] in nombres]
        self.zonas = zonas
        tipo_timer = config.get("timer", "fps")
        self.timers = [
            ClockBasedTimer() if tipo_timer == "clock" else FPSBasedTimer(fps)
            for _ in zonas
        ]
        self.box_annotators = [
            sv.BoxAnnotator(color=z["color"], thickness=1) for z in zonas
        ]
        self.label_annotators = [
            sv.LabelAnnotator(
                color=z["color"],
                text_color=sv.Color.BLACK,
                text_scale=0.35,
                text_thickness=1,
                text_padding=4,
                text_position=sv.Position.BOTTOM_CENTER,
            )
            for z in zonas
        ]

    def procesar(self, frame: np.ndarray, detections: sv.Detections, t_video: float) -> np.ndarray:
        for z, timer, box_ann, label_ann in zip(
            self.zonas, self.timers, self.box_annotators, self.label_annotators
        ):
            dentro = detections[z["zone"].trigger(detections)]
            tiempos = timer.tick(dentro)

            labels = [f"person {int(t // 60)}:{int(t % 60):02d}" for t in tiempos]
            frame = box_ann.annotate(scene=frame, detections=dentro)
            frame = label_ann.annotate(scene=frame, detections=dentro, labels=labels)
        return frame
