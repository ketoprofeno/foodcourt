"""Gestion de aforo en food court - deteccion YOLO + modulos de Supervision.

Modulos disponibles (activables/desactivables por config, CLI o teclado):
  - occupancy:     aforo por zona + barra de nivel + historico CSV
  - time_in_zone:  tiempo de permanencia por persona en cada zona
  - line_crossing: conteo de personas cruzando lineas (in/out)

La configuracion se resuelve en dos niveles: config.json (global) +
configs/<camara>.json (fuente de video, zonas, lineas y overrides por camara).

Uso:
    python main.py                          # camara_defecto del config global
    python main.py --camara foodcourt_demo  # configs/foodcourt_demo.json
    python main.py --source video.mp4
    python main.py --activar occupancy,line_crossing
    python main.py --desactivar time_in_zone
    python main.py --anchors BOTTOM_CENTER,BOTTOM_LEFT

Teclas durante la ejecucion:
    1 -> alternar occupancy
    2 -> alternar time_in_zone
    3 -> alternar line_crossing
    Q / ESC -> salir
"""

import argparse
import os

import cv2
import numpy as np
import supervision as sv

from modules import (
    AnalyticsModule,
    HeatmapModule,
    LineCrossingModule,
    OccupancyModule,
    TimeInZoneModule,
    ZoneAnalysisModule,
)
from utils.config import cargar_config, listar_camaras
from utils.detectors import crear_detector

# orden de procesamiento: heatmap primero para que quede debajo del resto
MODULOS_DISPONIBLES = (
    "heatmap",
    "occupancy",
    "time_in_zone",
    "line_crossing",
    "analytics",
    "zone_analysis",
)


def parse_args():
    parser = argparse.ArgumentParser(description="Gestion de aforo en food court")
    parser.add_argument("--config", default="config.json", help="Ruta del archivo de configuracion global")
    parser.add_argument(
        "--camara",
        default=None,
        help="Nombre de la camara (configs/<nombre>.json) o ruta a un .json. "
        "Si se omite, usa camara_defecto del config global",
    )
    parser.add_argument(
        "--listar-camaras", action="store_true", help="Mostrar las camaras configuradas y salir"
    )
    parser.add_argument("--source", default=None, help="Fuente de video (ruta, RTSP o 0 para webcam)")
    parser.add_argument(
        "--activar",
        default=None,
        help=f"Activar SOLO estos modulos, separados por coma. Opciones: {', '.join(MODULOS_DISPONIBLES)}",
    )
    parser.add_argument(
        "--desactivar",
        default=None,
        help="Desactivar estos modulos (sobre lo definido en config), separados por coma",
    )
    parser.add_argument(
        "--anchors",
        default=None,
        help="Anchors de conteo separados por coma, ej: BOTTOM_CENTER,BOTTOM_LEFT. "
        f"Opciones: {', '.join(p.name for p in sv.Position)}",
    )
    parser.add_argument(
        "--fps",
        type=float,
        default=None,
        help="Frames por segundo a procesar (submuestreo de la fuente). "
        "Tambien configurable como fps_procesamiento en el config",
    )
    parser.add_argument("--output", default=None, help="Guardar el video anotado en esta ruta (mp4)")
    parser.add_argument(
        "--sin-ventana",
        action="store_true",
        help="Procesar sin mostrar ventana (para servidores o generar videos)",
    )
    parser.add_argument(
        "--snapshots",
        default=None,
        help="Directorio donde guardar un JPG anotado cada N frames (ver --snapshot-cada)",
    )
    parser.add_argument("--snapshot-cada", type=int, default=30, help="Frames entre snapshots")
    return parser.parse_args()


def resolver_activos(config: dict, args) -> dict:
    """Determina que modulos quedan activos combinando config y CLI."""
    activos = {
        nombre: config["modulos"].get(nombre, {}).get("activo", False)
        for nombre in MODULOS_DISPONIBLES
    }
    if args.activar is not None:
        pedidos = {m.strip() for m in args.activar.split(",") if m.strip()}
        desconocidos = pedidos - set(MODULOS_DISPONIBLES)
        if desconocidos:
            raise SystemExit(f"Modulos desconocidos en --activar: {', '.join(desconocidos)}")
        activos = {nombre: nombre in pedidos for nombre in MODULOS_DISPONIBLES}
    if args.desactivar is not None:
        for m in args.desactivar.split(","):
            m = m.strip()
            if m and m not in MODULOS_DISPONIBLES:
                raise SystemExit(f"Modulo desconocido en --desactivar: {m}")
            if m:
                activos[m] = False
    return activos


def parse_anchors(nombres: list) -> list:
    anchors = []
    for nombre in nombres:
        nombre = nombre.strip().upper()
        try:
            anchors.append(sv.Position[nombre])
        except KeyError:
            opciones = ", ".join(p.name for p in sv.Position)
            raise SystemExit(f"Anchor invalido: {nombre}. Opciones: {opciones}")
    return anchors


def main():
    args = parse_args()
    if args.listar_camaras:
        camaras = listar_camaras()
        print("Camaras configuradas:" if camaras else "No hay camaras en configs/")
        for c in camaras:
            print(f"  - {c}")
        return

    config, _ = cargar_config(args.config, args.camara)
    if "video_source" not in config and args.source is None:
        raise SystemExit(
            "La configuracion no define video_source. Usa --camara, --source, "
            "o define camara_defecto en el config global."
        )

    fuente = args.source if args.source is not None else config["video_source"]
    nombres_anchors = (
        args.anchors.split(",") if args.anchors else config.get("anchors", ["BOTTOM_CENTER"])
    )
    anchors = parse_anchors(nombres_anchors)
    activos = resolver_activos(config, args)

    cap = cv2.VideoCapture(0 if str(fuente) == "0" else fuente)
    if not cap.isOpened():
        raise SystemExit(f"No se pudo abrir la fuente de video: {fuente}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    ancho_proc = config.get("ancho_procesamiento")  # ej. 1280 para reescalar videos 4K

    # submuestreo: procesar solo ~fps_objetivo frames por segundo de video
    fps_objetivo = args.fps if args.fps else config.get("fps_procesamiento")
    salto = max(1, round(fps / fps_objetivo)) if fps_objetivo else 1
    fps_efectivo = fps / salto

    detector = crear_detector(config)
    tracker = sv.ByteTrack(frame_rate=max(1, int(round(fps_efectivo))))
    palette = sv.ColorPalette.DEFAULT

    # zonas poligonales compartidas entre occupancy y time_in_zone
    zonas = []
    for i, z in enumerate(config.get("zonas", [])):
        zonas.append(
            {
                "nombre": z["nombre"],
                "aforo_maximo": z.get("aforo_maximo", 50),
                "zone": sv.PolygonZone(
                    polygon=np.array(z["polygon"]), triggering_anchors=anchors
                ),
                "color": palette.by_idx(i),
            }
        )

    modulos = {
        "heatmap": HeatmapModule(config["modulos"].get("heatmap", {}), anchors),
        "occupancy": OccupancyModule(zonas, config["modulos"].get("occupancy", {})),
        "time_in_zone": TimeInZoneModule(zonas, config["modulos"].get("time_in_zone", {}), fps_efectivo),
        "line_crossing": LineCrossingModule(config.get("lineas", []), anchors),
        "analytics": AnalyticsModule(config["modulos"].get("analytics", {})),
        "zone_analysis": ZoneAnalysisModule(zonas, config["modulos"].get("zone_analysis", {})),
    }

    camara = config.get("camara", "(sin camara)")
    print(
        f"Camara: {camara} | Fuente: {fuente} | FPS: {fps:.0f} "
        f"(procesando {fps_efectivo:.1f} fps, 1 de cada {salto}) | "
        f"Anchors: {[a.name for a in anchors]}"
    )
    print(f"Modulos activos: {[n for n, a in activos.items() if a]}")
    print(
        "Teclas: 1=occupancy  2=time_in_zone  3=line_crossing  4=heatmap  "
        "5=analytics  6=zone_analysis  Q=salir"
    )

    teclas_toggle = {
        ord("1"): "occupancy",
        ord("2"): "time_in_zone",
        ord("3"): "line_crossing",
        ord("4"): "heatmap",
        ord("5"): "analytics",
        ord("6"): "zone_analysis",
    }
    writer = None
    n_frame = 0
    n_proc = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            print("Fin del video.")
            break
        n_frame += 1
        if (n_frame - 1) % salto != 0:
            continue
        n_proc += 1
        if ancho_proc and frame.shape[1] > ancho_proc:
            alto = int(frame.shape[0] * ancho_proc / frame.shape[1])
            frame = cv2.resize(frame, (ancho_proc, alto))

        detections = detector.detect(frame, config)
        nms_threshold = config.get("nms_threshold")
        if nms_threshold is not None:
            detections = detections.with_nms(
                threshold=float(nms_threshold),
                class_agnostic=True,
            )
        detections = tracker.update_with_detections(detections)

        t_video = (n_frame - 1) / fps
        for nombre in MODULOS_DISPONIBLES:
            if activos[nombre]:
                frame = modulos[nombre].procesar(frame, detections, t_video)

        estado = "  ".join(
            f"[{'x' if activos[n] else ' '}] {n}" for n in MODULOS_DISPONIBLES
        )
        cv2.putText(
            frame, estado, (10, frame.shape[0] - 12),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1,
        )

        if args.snapshots and n_proc % args.snapshot_cada == 0:
            os.makedirs(args.snapshots, exist_ok=True)
            ruta = f"{args.snapshots}/snapshot_{n_proc:05d}.jpg"
            cv2.imwrite(ruta, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            print(f"Snapshot: {ruta}")

        if args.output:
            if writer is None:
                writer = cv2.VideoWriter(
                    args.output,
                    cv2.VideoWriter_fourcc(*"mp4v"),
                    fps_efectivo,
                    (frame.shape[1], frame.shape[0]),
                )
            writer.write(frame)

        if args.sin_ventana:
            if n_proc % 50 == 0:
                print(f"Procesados {n_proc} frames ({n_frame} leidos)...")
            continue

        cv2.imshow(f"Aforo Food Court - {camara}", frame)
        tecla = cv2.waitKey(1) & 0xFF
        if tecla in (27, ord("q")):
            break
        if tecla in teclas_toggle:
            nombre = teclas_toggle[tecla]
            activos[nombre] = not activos[nombre]
            print(f"{nombre}: {'ON' if activos[nombre] else 'OFF'}")

    cap.release()
    if writer is not None:
        writer.release()
        print(f"Video anotado guardado en: {args.output}")
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
