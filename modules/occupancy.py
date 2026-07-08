"""Modulo de aforo (occupancy analytics).

Cuenta personas dentro de cada zona poligonal, dibuja el poligono con su
conteo, renderiza una barra de nivel de aforo y registra la serie temporal
en un CSV.

Basado en: https://supervision.roboflow.com/develop/notebooks/occupancy_analytics/
"""

import csv
import os
import time
from datetime import datetime

import cv2
import numpy as np
import supervision as sv


def _estado(pct: float, umbrales: dict) -> str:
    if pct >= umbrales.get("alto", 0.85):
        return "ALTO"
    if pct >= umbrales.get("medio", 0.6):
        return "MEDIO"
    return "NORMAL"


_COLOR_ESTADO = {
    "NORMAL": (80, 200, 80),
    "MEDIO": (0, 200, 255),
    "ALTO": (60, 60, 230),
}


class OccupancyModule:
    """Aforo por zona + barra de nivel + historico CSV."""

    nombre = "occupancy"

    def __init__(self, zonas: list, config: dict) -> None:
        self.zonas = zonas
        self.umbrales = config.get("umbrales", {"medio": 0.6, "alto": 0.85})
        self.mostrar_barras = config.get("barras", True)
        self.intervalo = config.get("intervalo_registro_seg", 5)
        self.archivo = config.get("archivo_historico", "historico_aforo.csv")
        self._ultimo_registro = 0.0

        self.zone_annotators = [
            sv.PolygonZoneAnnotator(
                zone=z["zone"],
                color=z["color"],
                thickness=2,
                text_thickness=1,
                text_scale=0.45,
            )
            for z in self.zonas
        ]
        # marcador por persona contada, independiente de time_in_zone:
        # "bbox", "triangulo", "ambos" o "ninguno"
        self.marcador = config.get("marcador", "bbox")
        self.dibujar_bbox_todas = config.get("dibujar_bbox_todas", False)
        self.all_box_annotator = sv.BoxAnnotator(color=sv.Color.WHITE, thickness=1)
        self.box_annotators = [
            sv.BoxAnnotator(color=z["color"], thickness=2) for z in self.zonas
        ]
        self.label_annotators = [
            sv.LabelAnnotator(
                color=z["color"],
                text_color=sv.Color.BLACK,
                text_scale=0.35,
                text_thickness=1,
                text_padding=4,
                text_position=sv.Position.TOP_CENTER,
            )
            for z in self.zonas
        ]
        self.triangle_annotators = [
            sv.TriangleAnnotator(color=z["color"], base=14, height=16)
            for z in self.zonas
        ]

        if not os.path.exists(self.archivo):
            with open(self.archivo, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(
                    ["timestamp", "zona", "personas", "aforo_maximo", "ocupacion_pct", "estado"]
                )

    def procesar(self, frame: np.ndarray, detections: sv.Detections, t_video: float) -> np.ndarray:
        if self.dibujar_bbox_todas:
            frame = self.all_box_annotator.annotate(scene=frame, detections=detections)

        conteos = []
        for z, annotator, box_ann, label_ann, tri_ann in zip(
            self.zonas,
            self.zone_annotators,
            self.box_annotators,
            self.label_annotators,
            self.triangle_annotators,
        ):
            dentro = z["zone"].trigger(detections)
            count = int(np.sum(dentro))
            conteos.append(count)
            frame = annotator.annotate(scene=frame, label=f"{z['nombre']}: {count}")
            en_zona = detections[dentro]
            if self.marcador in ("bbox", "ambos"):
                frame = box_ann.annotate(scene=frame, detections=en_zona)
                frame = label_ann.annotate(
                    scene=frame, detections=en_zona, labels=["person"] * len(en_zona)
                )
            if self.marcador in ("triangulo", "ambos"):
                frame = tri_ann.annotate(scene=frame, detections=en_zona)

        if self.mostrar_barras:
            self._dibujar_barras(frame, conteos)
        self._registrar(conteos)
        return frame

    def _dibujar_barras(self, frame: np.ndarray, conteos: list) -> None:
        alto_frame = frame.shape[0]
        barra_h = int(alto_frame * 0.5)
        barra_w = 26
        margen = 15
        y0 = (alto_frame - barra_h) // 2

        for i, (z, count) in enumerate(zip(self.zonas, conteos)):
            x0 = margen + i * (barra_w + 55)
            maximo = max(z["aforo_maximo"], 1)
            pct = min(count / maximo, 1.0)
            estado = _estado(pct, self.umbrales)
            color = _COLOR_ESTADO[estado]

            # fondo y borde
            cv2.rectangle(frame, (x0, y0), (x0 + barra_w, y0 + barra_h), (40, 40, 40), -1)
            # relleno proporcional (desde abajo)
            relleno = int(barra_h * pct)
            if relleno > 0:
                cv2.rectangle(
                    frame,
                    (x0, y0 + barra_h - relleno),
                    (x0 + barra_w, y0 + barra_h),
                    color,
                    -1,
                )
            cv2.rectangle(frame, (x0, y0), (x0 + barra_w, y0 + barra_h), (230, 230, 230), 1)

            # lineas de umbral
            for u in (self.umbrales.get("medio", 0.6), self.umbrales.get("alto", 0.85)):
                y_u = y0 + barra_h - int(barra_h * u)
                cv2.line(frame, (x0, y_u), (x0 + barra_w, y_u), (200, 200, 200), 1)

            cv2.putText(
                frame,
                f"{count}/{z['aforo_maximo']}",
                (x0 - 5, y0 + barra_h + 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                frame,
                f"{int(pct * 100)}% {estado}",
                (x0 - 5, y0 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2,
            )

    def _registrar(self, conteos: list) -> None:
        ahora = time.time()
        if ahora - self._ultimo_registro < self.intervalo:
            return
        self._ultimo_registro = ahora

        ts = datetime.now().isoformat(timespec="seconds")
        with open(self.archivo, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for z, count in zip(self.zonas, conteos):
                maximo = max(z["aforo_maximo"], 1)
                pct = round(count / maximo * 100, 1)
                writer.writerow(
                    [ts, z["nombre"], count, z["aforo_maximo"], pct, _estado(pct / 100, self.umbrales)]
                )
