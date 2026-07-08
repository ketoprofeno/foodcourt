"""Backends de deteccion para el pipeline de aforo.

El backend YOLO mantiene el comportamiento original. El backend
vitpose_transformers replica el flujo del Space de Hugging Face:
RT-DETR detecta personas. Opcionalmente, ViTPose++ puede validar pose sobre
esas cajas y devolvemos solo bboxes, sin dibujar keypoints ni esqueleto.
"""

from __future__ import annotations

import cv2
import numpy as np
import supervision as sv
from ultralytics import YOLO


class YoloDetector:
    def __init__(self, config: dict) -> None:
        self.model = YOLO(config.get("modelo", "yolov8n.pt"))

    def detect(self, frame: np.ndarray, config: dict) -> sv.Detections:
        results = self.model(
            frame,
            verbose=False,
            conf=config.get("confianza_minima", 0.35),
            iou=config.get("iou_threshold", 0.7),
            imgsz=config.get("imgsz", 640),
            classes=config.get("clases", [0]),
        )[0]
        return sv.Detections.from_ultralytics(results)


class VitPoseTransformersDetector:
    """Detector top-down RT-DETR + ViTPose, retornando solo bboxes.

    ViTPose no es detector standalone: necesita bboxes de personas. Por eso se
    usa RT-DETR para detectar personas y ViTPose++ para validar/refinar la
    presencia humana. No se exponen keypoints al resto del pipeline.
    """

    def __init__(self, config: dict) -> None:
        try:
            import torch
            from PIL import Image
            from transformers import AutoProcessor, RTDetrForObjectDetection
        except ImportError as exc:
            raise SystemExit(
                "Faltan dependencias para vitpose_transformers. Ejecuta: "
                "pip install torch transformers accelerate Pillow"
            ) from exc

        detector_cfg = config.get("detector", {})
        self.torch = torch
        self.Image = Image
        self.AutoProcessor = AutoProcessor
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.person_detector_name = detector_cfg.get(
            "person_detector_model", "PekingU/rtdetr_r50vd_coco_o365"
        )
        self.pose_model_name = detector_cfg.get("pose_model", "usyd-community/vitpose-plus-huge")
        self.validar_con_pose = detector_cfg.get("validar_con_pose", False)
        self.pose_score_threshold = float(detector_cfg.get("pose_score_threshold", 0.05))
        self.pose_min_keypoints = int(detector_cfg.get("pose_min_keypoints", 1))
        self.dataset_index = int(detector_cfg.get("dataset_index", 0))
        self.pose_processor = None
        self.pose_model = None

        print(f"Cargando detector RT-DETR: {self.person_detector_name}")
        self.person_processor = AutoProcessor.from_pretrained(self.person_detector_name)
        self.person_model = RTDetrForObjectDetection.from_pretrained(self.person_detector_name)
        self.person_model.to(self.device).eval()

        if self.validar_con_pose:
            from transformers import VitPoseForPoseEstimation

            print(f"Cargando ViTPose: {self.pose_model_name}")
            self.pose_processor = AutoProcessor.from_pretrained(self.pose_model_name)
            self.pose_model = VitPoseForPoseEstimation.from_pretrained(self.pose_model_name)
            self.pose_model.to(self.device).eval()

    def detect(self, frame: np.ndarray, config: dict) -> sv.Detections:
        torch = self.torch
        image = self.Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

        with torch.no_grad():
            inputs = self.person_processor(images=image, return_tensors="pt").to(self.device)
            outputs = self.person_model(**inputs)
            results = self.person_processor.post_process_object_detection(
                outputs,
                target_sizes=torch.tensor([(image.height, image.width)]),
                threshold=float(config.get("confianza_minima", 0.3)),
            )

        result = results[0]
        labels = result["labels"].detach().cpu().numpy()
        scores = result["scores"].detach().cpu().numpy()
        boxes_xyxy = result["boxes"].detach().cpu().numpy()
        person_mask = labels == 0
        boxes_xyxy = boxes_xyxy[person_mask]
        scores = scores[person_mask]
        if len(boxes_xyxy) == 0:
            return sv.Detections.empty()

        if not self.validar_con_pose:
            return sv.Detections(
                xyxy=np.asarray(boxes_xyxy, dtype=np.float32),
                confidence=np.asarray(scores, dtype=np.float32),
                class_id=np.zeros(len(boxes_xyxy), dtype=int),
            )

        boxes_xywh = boxes_xyxy.copy()
        boxes_xywh[:, 2] = boxes_xyxy[:, 2] - boxes_xyxy[:, 0]
        boxes_xywh[:, 3] = boxes_xyxy[:, 3] - boxes_xyxy[:, 1]

        with torch.no_grad():
            pose_inputs = self.pose_processor(image, boxes=[boxes_xywh], return_tensors="pt").to(self.device)
            backbone_config = getattr(self.pose_model.config, "backbone_config", None)
            if isinstance(backbone_config, dict):
                num_experts = backbone_config.get("num_experts", 1)
            else:
                num_experts = getattr(backbone_config, "num_experts", 1)
            if num_experts > 1:
                pose_inputs["dataset_index"] = torch.tensor(
                    [self.dataset_index] * len(pose_inputs["pixel_values"]),
                    device=pose_inputs["pixel_values"].device,
                )
            pose_outputs = self.pose_model(**pose_inputs)
            pose_results = self.pose_processor.post_process_pose_estimation(
                pose_outputs,
                boxes=[boxes_xywh],
            )[0]

        keep_boxes = []
        keep_scores = []
        for idx, pose_result in enumerate(pose_results):
            keypoint_scores = pose_result["scores"].detach().cpu().numpy()
            valid_keypoints = int(np.sum(keypoint_scores >= self.pose_score_threshold))
            if valid_keypoints < self.pose_min_keypoints:
                continue
            keep_boxes.append(boxes_xyxy[idx])
            keep_scores.append(float(scores[idx]))

        if not keep_boxes:
            return sv.Detections.empty()

        return sv.Detections(
            xyxy=np.asarray(keep_boxes, dtype=np.float32),
            confidence=np.asarray(keep_scores, dtype=np.float32),
            class_id=np.zeros(len(keep_boxes), dtype=int),
        )


def crear_detector(config: dict):
    backend = config.get("detector", {}).get("backend", "yolo").lower()
    if backend == "vitpose_transformers":
        return VitPoseTransformersDetector(config)
    if backend == "yolo":
        return YoloDetector(config)
    raise SystemExit(f"Backend de detector desconocido: {backend}")
