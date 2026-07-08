"""Timers para medir permanencia de objetos rastreados.

Adaptado del ejemplo oficial de Supervision:
https://github.com/roboflow/supervision/tree/develop/examples/time_in_zone
"""

from datetime import datetime

import numpy as np

import supervision as sv


class FPSBasedTimer:
    """Calcula la duracion de cada objeto detectado en base a los FPS del video."""

    def __init__(self, fps: float = 30) -> None:
        self.fps = fps
        self.frame_id = 0
        self.tracker_id2frame_id: dict[int, int] = {}

    def tick(self, detections: sv.Detections) -> np.ndarray:
        self.frame_id += 1
        times = []

        for tracker_id in detections.tracker_id:
            self.tracker_id2frame_id.setdefault(tracker_id, self.frame_id)
            start_frame_id = self.tracker_id2frame_id[tracker_id]
            times.append((self.frame_id - start_frame_id) / self.fps)

        return np.array(times)


class ClockBasedTimer:
    """Calcula la duracion de cada objeto detectado en base al reloj del sistema.

    Util para fuentes en vivo (webcam / RTSP) donde los FPS no son estables.
    """

    def __init__(self) -> None:
        self.tracker_id2start_time: dict[int, datetime] = {}

    def tick(self, detections: sv.Detections) -> np.ndarray:
        current_time = datetime.now()
        times = []

        for tracker_id in detections.tracker_id:
            self.tracker_id2start_time.setdefault(tracker_id, current_time)
            start_time = self.tracker_id2start_time[tracker_id]
            times.append((current_time - start_time).total_seconds())

        return np.array(times)
