"""Herramienta para dibujar zonas (poligonos) y lineas de conteo sobre el video.

Abre el primer frame de la fuente configurada y permite dibujar con el mouse.
Al guardar, escribe "zonas" y "lineas" en el archivo de la camara
(configs/<camara>.json); reemplaza las existentes si dibujaste alguna de ese
tipo y conserva las demas claves del archivo.

Uso:
    python draw_zones.py                          # camara_defecto del config global
    python draw_zones.py --camara patio_central   # configs/patio_central.json
    python draw_zones.py --camara patio_central --source rtsp://...  # camara nueva

Controles:
    P               -> modo poligono (zona de aforo)
    L               -> modo linea (conteo de cruces)
    Clic izquierdo  -> agregar punto
    ENTER           -> cerrar poligono actual (minimo 3 puntos)
    Z               -> deshacer ultimo punto / ultima figura
    R               -> reiniciar todo
    S               -> guardar en config.json
    ESC / Q         -> salir sin guardar
"""

import argparse
import json
import os

import cv2
import numpy as np

from utils.config import cargar_config, ruta_config_camara

COLOR_ZONA = (0, 200, 255)
COLOR_LINEA = (255, 120, 0)
COLOR_ACTUAL = (0, 0, 255)


def main():
    parser = argparse.ArgumentParser(description="Dibujar zonas y lineas de conteo")
    parser.add_argument("--config", default="config.json", help="Config global")
    parser.add_argument(
        "--camara",
        default=None,
        help="Camara cuyo archivo configs/<nombre>.json se edita. Si no existe, se crea. "
        "Si se omite, usa camara_defecto del config global",
    )
    parser.add_argument("--source", default=None, help="Fuente de video (para camaras nuevas)")
    args = parser.parse_args()

    with open(args.config, encoding="utf-8") as f:
        config_global = json.load(f)
    camara = args.camara or config_global.get("camara_defecto")
    if not camara:
        raise SystemExit("Indica una camara con --camara o define camara_defecto en el config global.")

    ruta_camara = ruta_config_camara(camara)
    if os.path.exists(ruta_camara):
        config, _ = cargar_config(args.config, camara)
    else:
        if args.source is None:
            raise SystemExit(
                f"{ruta_camara} no existe. Para crear una camara nueva indica su fuente con --source."
            )
        config = dict(config_global)
        print(f"Se creara una camara nueva en {ruta_camara}")

    fuente = args.source if args.source is not None else config["video_source"]
    cap = cv2.VideoCapture(0 if str(fuente) == "0" else fuente)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise SystemExit(f"No se pudo leer un frame de la fuente de video: {fuente}")

    # mismo reescalado que main.py para que las coordenadas coincidan
    ancho_proc = config.get("ancho_procesamiento")
    if ancho_proc and frame.shape[1] > ancho_proc:
        alto = int(frame.shape[0] * ancho_proc / frame.shape[1])
        frame = cv2.resize(frame, (ancho_proc, alto))

    modo = "poligono"
    puntos_actuales: list = []
    poligonos: list = []
    lineas: list = []

    def on_mouse(event, x, y, flags, param):
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        puntos_actuales.append((x, y))
        if modo == "linea" and len(puntos_actuales) == 2:
            lineas.append(list(puntos_actuales))
            puntos_actuales.clear()

    ventana = "Dibujar zonas y lineas"
    cv2.namedWindow(ventana)
    cv2.setMouseCallback(ventana, on_mouse)

    while True:
        vista = frame.copy()

        for poly in poligonos:
            pts = np.array(poly)
            overlay = vista.copy()
            cv2.fillPoly(overlay, [pts], COLOR_ZONA)
            vista = cv2.addWeighted(overlay, 0.25, vista, 0.75, 0)
            cv2.polylines(vista, [pts], True, COLOR_ZONA, 2)
        for linea in lineas:
            cv2.line(vista, tuple(linea[0]), tuple(linea[1]), COLOR_LINEA, 2)
            cv2.circle(vista, tuple(linea[0]), 5, COLOR_LINEA, -1)
            cv2.circle(vista, tuple(linea[1]), 5, COLOR_LINEA, -1)

        if len(puntos_actuales) >= 2:
            cv2.polylines(vista, [np.array(puntos_actuales)], False, COLOR_ACTUAL, 2)
        for p in puntos_actuales:
            cv2.circle(vista, p, 5, COLOR_ACTUAL, -1)

        texto = (
            f"MODO: {modo.upper()}  |  zonas: {len(poligonos)}  lineas: {len(lineas)}  |  "
            "P: poligono  L: linea  ENTER: cerrar  Z: deshacer  S: guardar  ESC: salir"
        )
        cv2.putText(vista, texto, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
        cv2.imshow(ventana, vista)

        tecla = cv2.waitKey(30) & 0xFF
        if tecla in (27, ord("q")):
            print("Salida sin guardar.")
            break
        if tecla == ord("p"):
            modo = "poligono"
            puntos_actuales.clear()
        if tecla == ord("l"):
            modo = "linea"
            puntos_actuales.clear()
        if tecla == 13 and modo == "poligono":
            if len(puntos_actuales) < 3:
                print("Un poligono necesita al menos 3 puntos.")
            else:
                poligonos.append([list(p) for p in puntos_actuales])
                puntos_actuales.clear()
        if tecla == ord("z"):
            if puntos_actuales:
                puntos_actuales.pop()
            elif modo == "poligono" and poligonos:
                poligonos.pop()
            elif modo == "linea" and lineas:
                lineas.pop()
        if tecla == ord("r"):
            puntos_actuales.clear()
            poligonos.clear()
            lineas.clear()
        if tecla == ord("s"):
            if os.path.exists(ruta_camara):
                with open(ruta_camara, encoding="utf-8") as f:
                    config_camara = json.load(f)
            else:
                config_camara = {}
            config_camara.setdefault("video_source", fuente)
            if poligonos:
                config_camara["zonas"] = [
                    {"nombre": f"Zona {i + 1}", "aforo_maximo": 50, "polygon": poly}
                    for i, poly in enumerate(poligonos)
                ]
            if lineas:
                config_camara["lineas"] = [
                    {"nombre": f"Linea {i + 1}", "start": linea[0], "end": linea[1]}
                    for i, linea in enumerate(lineas)
                ]
            dir_camara = os.path.dirname(ruta_camara)
            if dir_camara:
                os.makedirs(dir_camara, exist_ok=True)
            with open(ruta_camara, "w", encoding="utf-8") as f:
                json.dump(config_camara, f, indent=4, ensure_ascii=False)
            print(
                f"Guardado en {ruta_camara}: {len(poligonos)} zona(s), {len(lineas)} linea(s). "
                "Edita nombres y aforo_maximo en ese archivo si lo necesitas."
            )
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
