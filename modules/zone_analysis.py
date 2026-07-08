"""Modulo de analisis por zona (panel superior izquierdo).

Muestra una tabla con metricas por zona o por grupos de zonas:

  - "permanencia": tiempo acumulado con la zona ocupada (>= 1 persona).
    Dos personas cuentan igual que una y el tiempo nunca se reinicia.
  - "atencion":    tiempo acumulado atendiendo (>= 1 persona) y tiempo sin
    trabajador (zona vacia). Pensado para mostradores.
  - "conteo":      cantidad de personas en este instante (por defecto).
  - "ocupacion":   cantidad total, aforo y zonas activas dentro de un grupo.

La metrica de cada zona se define en la config del modulo:

    "zone_analysis": {
        "activo": true,
        "zonas": { "Mesa 1": "permanencia", "Mostrador": "atencion", "Pasillo": "conteo" }
    }

Tambien soporta grupos para camaras con muchas zonas:

    "zone_analysis": {
        "activo": true,
        "grupos": [
            { "nombre": "Filas", "metrica": "conteo", "zonas": ["Fila 1", "Fila 2"] },
            { "nombre": "Mesas", "metrica": "ocupacion", "zonas": ["Mesa 1", "Mesa 2"] }
        ]
    }

Los tiempos se acumulan en tiempo de video, por lo que son correctos aunque
se procese con submuestreo o mas rapido que tiempo real.
"""

import cv2
import numpy as np
import supervision as sv


def _fmt(segundos: float) -> str:
    return f"{int(segundos // 60)}:{int(segundos % 60):02d}"


class ZoneAnalysisModule:
    """Tabla de metricas por zona: permanencia, atencion o conteo."""

    nombre = "zone_analysis"

    def __init__(self, zonas: list, config: dict) -> None:
        self.zonas = zonas
        self.zonas_por_nombre = {z["nombre"]: z for z in zonas}
        self.metricas = config.get("zonas", {})
        self.grupos = config.get("grupos", [])
        self.acumulado = {z["nombre"]: {"ocupado": 0.0, "vacio": 0.0} for z in zonas}
        self.t_prev: float | None = None

    def procesar(self, frame: np.ndarray, detections: sv.Detections, t_video: float) -> np.ndarray:
        dt = 0.0 if self.t_prev is None else max(0.0, t_video - self.t_prev)
        self.t_prev = t_video

        conteos = {}
        for z in self.zonas:
            count = int(np.sum(z["zone"].trigger(detections)))
            conteos[z["nombre"]] = count
            acum = self.acumulado[z["nombre"]]
            if count > 0:
                acum["ocupado"] += dt
            else:
                acum["vacio"] += dt

        if self.grupos:
            filas = self._filas_por_grupo(conteos)
        else:
            filas = self._filas_por_zona(conteos)

        self._dibujar_tabla(frame, filas)
        return frame

    def _filas_por_zona(self, conteos: dict) -> list:
        filas = []
        for z in self.zonas:
            count = conteos[z["nombre"]]
            acum = self.acumulado[z["nombre"]]
            metrica = self.metricas.get(z["nombre"], "conteo")
            if metrica == "permanencia":
                filas.append(
                    f"{z['nombre']} - personas: {count}  permanencia: {_fmt(acum['ocupado'])}"
                )
            elif metrica == "atencion":
                filas.append(
                    f"{z['nombre']} - personas: {count}  atendiendo: {_fmt(acum['ocupado'])}"
                    f"  sin trabajador: {_fmt(acum['vacio'])}"
                )
            else:
                filas.append(f"{z['nombre']} - personas: {count}")

        return filas

    def _filas_por_grupo(self, conteos: dict) -> list:
        filas = []
        for grupo in self.grupos:
            nombres = [n for n in grupo.get("zonas", []) if n in self.zonas_por_nombre]
            if not nombres:
                continue

            total = sum(conteos[n] for n in nombres)
            activas = sum(1 for n in nombres if conteos[n] > 0)
            aforo = sum(self.zonas_por_nombre[n].get("aforo_maximo", 0) for n in nombres)
            ocupado = sum(self.acumulado[n]["ocupado"] for n in nombres)
            vacio = sum(self.acumulado[n]["vacio"] for n in nombres)
            metrica = grupo.get("metrica", "conteo")
            pct = int(round(total / max(aforo, 1) * 100))

            if metrica == "atencion":
                filas.append(
                    f"{grupo['nombre']} - personas: {total}/{aforo} ({pct}%)  "
                    f"activos: {activas}/{len(nombres)}  atendiendo: {_fmt(ocupado)}  "
                    f"sin trabajador: {_fmt(vacio)}"
                )
            elif metrica == "ocupacion":
                filas.append(
                    f"{grupo['nombre']} - personas: {total}/{aforo} ({pct}%)  "
                    f"zonas ocupadas: {activas}/{len(nombres)}  permanencia: {_fmt(ocupado)}"
                )
            elif metrica == "permanencia":
                filas.append(
                    f"{grupo['nombre']} - personas: {total}/{aforo} ({pct}%)  "
                    f"permanencia: {_fmt(ocupado)}"
                )
            else:
                filas.append(
                    f"{grupo['nombre']} - personas: {total}/{aforo} ({pct}%)  "
                    f"zonas activas: {activas}/{len(nombres)}"
                )
        return filas

    def _dibujar_tabla(self, frame: np.ndarray, filas: list) -> None:
        titulo = "ANALISIS POR ZONA"
        lineas = [titulo] + filas
        escala, grosor = 0.55, 1
        alto_linea = 24
        margen = 12

        ancho_texto = max(
            cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, escala, grosor + 1)[0][0]
            for t in lineas
        )
        panel_w = ancho_texto + 2 * margen
        panel_h = alto_linea * len(lineas) + margen

        overlay = frame.copy()
        cv2.rectangle(overlay, (10, 10), (10 + panel_w, 10 + panel_h), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)
        cv2.rectangle(frame, (10, 10), (10 + panel_w, 10 + panel_h), (200, 200, 200), 1)

        for i, texto in enumerate(lineas):
            y = 10 + margen + alto_linea * i + 8
            color = (120, 220, 255) if i == 0 else (255, 255, 255)
            cv2.putText(
                frame, texto, (10 + margen, y),
                cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor + (1 if i == 0 else 0),
            )
