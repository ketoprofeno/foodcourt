"""Modulo de analitica en pantalla.

Dibuja dos elementos en la parte superior derecha:

  - Panel "ANALISIS GLOBAL": personas totales detectadas vs aforo maximo
    total (ej. 50/100) y porcentaje de ocupacion.
  - Histograma del dia con la cantidad de personas por hora: las horas previas
    provienen de una historia simulada (o de config), la hora actual es la
    medicion en vivo del video, y las horas futuras quedan vacias.

Config:
    "analytics": {
        "activo": true,
        "hora_inicio": 10,            // primera hora del histograma
        "hora_actual": 19,            // hora que representa la medicion en vivo
        "hora_fin": 22,               // ultima hora del eje (futuro vacio)
        "aforo_maximo_total": 100,    // denominador del analisis global
        "historia_simulada": [ ... ]  // opcional: personas por hora desde hora_inicio
    }
"""

import cv2
import numpy as np
import supervision as sv

# curva tipica de un food court: pico al almuerzo y repunte hacia la cena
CURVA_DEFECTO = [4, 6, 10, 18, 20, 14, 8, 7, 9]


class AnalyticsModule:
    """Analisis global (total/aforo) + histograma de personas por hora."""

    nombre = "analytics"

    def __init__(self, config: dict) -> None:
        self.hora_inicio = config.get("hora_inicio", 10)
        self.hora_actual = config.get("hora_actual", 19)
        self.hora_fin = config.get("hora_fin", self.hora_actual)
        self.aforo_total = config.get("aforo_maximo_total", 100)

        n_horas = max(self.hora_actual - self.hora_inicio, 1)
        historia = list(config.get("historia_simulada", CURVA_DEFECTO)) or CURVA_DEFECTO
        # ajustar al numero de horas previas a la actual
        self.historia = (historia + [historia[-1]] * n_horas)[:n_horas]

    def procesar(self, frame: np.ndarray, detections: sv.Detections, t_video: float) -> np.ndarray:
        total = len(detections)
        alto_global = self._dibujar_global(frame, total)
        self._dibujar_histograma(frame, total, y0=10 + alto_global + 10)
        return frame

    def _dibujar_global(self, frame: np.ndarray, total: int) -> int:
        """Dibuja el panel ANALISIS GLOBAL arriba a la derecha; devuelve su alto."""
        w = frame.shape[1]
        pct = int(round(total / max(self.aforo_total, 1) * 100))
        lineas = ["ANALISIS GLOBAL", f"Personas: {total}/{self.aforo_total}  ({pct}%)"]
        escala, alto_linea, margen = 0.55, 24, 12

        ancho_texto = max(
            cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, escala, 2)[0][0] for t in lineas
        )
        panel_w = ancho_texto + 2 * margen
        panel_h = alto_linea * len(lineas) + margen
        x0, y0 = w - panel_w - 15, 10

        overlay = frame.copy()
        cv2.rectangle(overlay, (x0, y0), (x0 + panel_w, y0 + panel_h), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)
        cv2.rectangle(frame, (x0, y0), (x0 + panel_w, y0 + panel_h), (200, 200, 200), 1)

        for i, texto in enumerate(lineas):
            y = y0 + margen + alto_linea * i + 8
            color = (120, 220, 255) if i == 0 else (255, 255, 255)
            cv2.putText(
                frame, texto, (x0 + margen, y),
                cv2.FONT_HERSHEY_SIMPLEX, escala, color, 2 if i == 0 else 1,
            )
        return panel_h

    def _dibujar_histograma(self, frame: np.ndarray, total: int, y0: int) -> None:
        w = frame.shape[1]
        panel_w, panel_h = 460, 150
        x0 = w - panel_w - 15

        overlay = frame.copy()
        cv2.rectangle(overlay, (x0, y0), (x0 + panel_w, y0 + panel_h), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)
        cv2.rectangle(frame, (x0, y0), (x0 + panel_w, y0 + panel_h), (200, 200, 200), 1)

        horas = list(range(self.hora_inicio, self.hora_fin + 1))
        valores = []
        for hora in horas:
            if hora < self.hora_actual:
                valores.append(self.historia[hora - self.hora_inicio])
            elif hora == self.hora_actual:
                valores.append(total)  # medicion en vivo
            else:
                valores.append(None)  # futuro
        maximo = max(v for v in valores if v is not None)
        maximo = max(maximo, 1)

        titulo = (
            f"Personas por hora  {self.hora_inicio:02d}:00-{self.hora_fin:02d}:00"
            f"  |  ahora ({self.hora_actual:02d}:00): {total}"
        )
        cv2.putText(
            frame, titulo, (x0 + 8, y0 + 16),
            cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1,
        )

        # area de barras
        gx0, gy0 = x0 + 10, y0 + 26
        gw, gh = panel_w - 20, panel_h - 50
        n = len(horas)
        paso = gw / n
        ancho_barra = max(int(paso) - 4, 3)

        cv2.line(frame, (gx0, gy0 + gh), (gx0 + gw, gy0 + gh), (120, 120, 120), 1)
        for i, (v, hora) in enumerate(zip(valores, horas)):
            bx = gx0 + int(i * paso)
            en_vivo = hora == self.hora_actual
            if v is not None:
                alto = int(v * gh / maximo)
                color = (80, 220, 80) if en_vivo else (150, 150, 150)
                cv2.rectangle(
                    frame, (bx, gy0 + gh - alto), (bx + ancho_barra, gy0 + gh), color, -1
                )
                cv2.putText(
                    frame, str(v), (bx, gy0 + gh - alto - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.35, color, 1,
                )
            if hora % 2 == 0 or en_vivo:
                cv2.putText(
                    frame, f"{hora}h", (bx, gy0 + gh + 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.35,
                    (80, 220, 80) if en_vivo else (200, 200, 200), 1,
                )
