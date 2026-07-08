"""Modulo de mapa de calor.

Acumula las posiciones de las personas detectadas a lo largo del video y las
renderiza como un mapa de calor superpuesto al frame.

Basado en: https://supervision.roboflow.com/develop/notebooks/occupancy_analytics/
"""

import numpy as np
import supervision as sv


class HeatmapModule:
    """Mapa de calor acumulado de posiciones de personas."""

    nombre = "heatmap"

    def __init__(self, config: dict, anchors: list) -> None:
        self.annotator = sv.HeatMapAnnotator(
            position=anchors[0] if anchors else sv.Position.BOTTOM_CENTER,
            opacity=config.get("opacidad", 0.35),
            radius=config.get("radio", 25),
        )

    def procesar(self, frame: np.ndarray, detections: sv.Detections, t_video: float) -> np.ndarray:
        return self.annotator.annotate(scene=frame, detections=detections)
