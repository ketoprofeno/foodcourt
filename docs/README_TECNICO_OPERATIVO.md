# README tecnico operativo

Este documento explica como esta organizado y como se opera el repositorio de Gestion de Aforo en Food Court. Esta pensado para alguien que necesita correr la demo, cambiar camaras/modelos, depurar problemas y entender donde tocar el codigo.

## Resumen operativo

El sistema procesa videos o streams CCTV, detecta personas, las cuenta dentro de zonas poligonales, dibuja overlays sobre el video y genera historicos/reportes.

Flujo general:

```text
video/camara
  -> main.py
  -> detector configurado
  -> NMS
  -> tracking
  -> modulos visuales/metricos
  -> video anotado + snapshots + historico CSV
```

El repositorio tiene tres superficies principales:

- Pipeline CV: `main.py`, `utils/`, `modules/`, `configs/`.
- Reporteria: `scripts/generate_dummy_reporting_data.py`, `scripts/generate_html_report.py`, `data/reporting/`.
- Landing con agente IA: `Landing_food_court.html`, `scripts/serve_landing_openai.py`.

## Estructura del repositorio

```text
foodcourt/
  main.py                         # entrypoint principal de procesamiento de video
  draw_zones.py                   # herramienta para dibujar zonas/lineas
  config.json                     # configuracion global
  configs/                        # configuraciones por camara/video
  modules/                        # modulos de analitica visual
  utils/                          # carga de config, timers, detectores
  scripts/                        # generadores de reportes y servidor landing
  data/reporting/                 # datasets dummy y reportes generados
  docs/                           # arquitectura y documentacion tecnica
  videos/                         # videos fuente
  snapshots*/                     # frames anotados de prueba
  historico_*.csv                 # historicos generados por occupancy
  Landing_food_court.html         # dashboard web local
```

## Entry points

### Procesamiento de video

```powershell
python main.py --camara foodcourt_aereo --sin-ventana --output demo_output.mp4
```

Opciones importantes:

| Opcion | Uso |
|---|---|
| `--camara <nombre>` | Usa `configs/<nombre>.json`. |
| `--source <ruta/rtsp/0>` | Sobrescribe la fuente de video. |
| `--sin-ventana` | Corre sin GUI, util para generar videos. |
| `--output <mp4>` | Guarda el video anotado. |
| `--snapshots <dir>` | Guarda JPGs de avance. |
| `--snapshot-cada <n>` | Cada cuantos frames procesados guardar snapshot. |
| `--activar a,b` | Activa solo esos modulos. |
| `--desactivar a,b` | Desactiva modulos sobre la config. |
| `--anchors CENTER` | Cambia el punto usado para contar dentro de zonas. |
| `--fps <n>` | Cambia FPS objetivo de procesamiento. |

### Dibujar zonas

```powershell
python draw_zones.py --camara foodcourt_aereo --source "videos/crea_este_video_manten_la_cam.mp4"
```

Uso en la ventana:

- `P`: modo poligono.
- `L`: modo linea.
- Click: agrega puntos.
- `ENTER`: cierra poligono.
- `S`: guarda en `configs/<camara>.json`.
- `Q`/`ESC`: salir.

### Landing con agente OpenAI

```powershell
python scripts\serve_landing_openai.py
```

Si `OPENAI_API_KEY` no esta definida, el servidor la pide por consola sin mostrarla. Luego abrir:

```text
http://127.0.0.1:8008/
```

El HTML no guarda ni expone la API key. El browser llama a `/api/chat` y el backend local llama a OpenAI.

### Reporteria

Datos dummy:

```powershell
python scripts\generate_dummy_reporting_data.py
```

Reporte HTML:

```powershell
python scripts\generate_html_report.py --camara foodcourt_bk
```

## Flujo de `main.py`

`main.py` coordina todo el procesamiento.

Pasos:

1. Parsear argumentos CLI.
2. Cargar `config.json` + `configs/<camara>.json`.
3. Resolver modulos activos.
4. Abrir video/camara con OpenCV.
5. Calcular submuestreo de FPS.
6. Crear detector con `utils.detectors.crear_detector`.
7. Crear tracker `ByteTrack`.
8. Construir zonas `sv.PolygonZone`.
9. Instanciar modulos.
10. Loop por frames:
    - leer frame
    - saltar frames segun FPS objetivo
    - reescalar si corresponde
    - detectar personas
    - aplicar NMS
    - trackear
    - ejecutar modulos activos
    - guardar snapshot/video si corresponde

El objeto que viaja entre detector, tracker y modulos es siempre:

```python
sv.Detections
```

Eso permite cambiar detector sin tocar los modulos.

## Configuracion

La configuracion tiene dos niveles:

```text
config.json              # global
configs/<camara>.json    # override por camara
```

La fusion es recursiva y esta implementada en `utils/config.py`.

Ejemplo:

```json
{
  "camara_defecto": "foodcourt_demo",
  "confianza_minima": 0.05,
  "nms_threshold": 0.35,
  "anchors": ["BOTTOM_CENTER"],
  "fps_procesamiento": 7
}
```

Cada camara puede sobreescribir:

- `video_source`
- `anchors`
- `zonas`
- `lineas`
- `modulos`
- parametros de detector

## Detectores

Los detectores estan en `utils/detectors.py`.

### Backend YOLO

Usa Ultralytics:

```json
"detector": {
  "backend": "yolo"
}
```

El modelo se toma desde:

```json
"modelo": "yolov8x.pt"
```

### Backend ViTPose Transformers

Config actual:

```json
"detector": {
  "backend": "vitpose_transformers",
  "person_detector_model": "PekingU/rtdetr_r50vd_coco_o365",
  "pose_model": "usyd-community/vitpose-plus-huge",
  "validar_con_pose": false,
  "anotar_pose": false
}
```

Nota tecnica: ViTPose no detecta personas por si solo. Es un estimador top-down: primero necesita bboxes de personas. Por eso el backend usa RT-DETR para detectar personas. ViTPose++ Huge queda configurado como validacion opcional, pero por defecto esta desactivado porque en video completo consume mucha RAM/tiempo.

Cuando `validar_con_pose=false`:

```text
frame -> RT-DETR -> bboxes -> pipeline
```

Cuando `validar_con_pose=true`:

```text
frame -> RT-DETR -> bboxes -> ViTPose++ -> bboxes validadas -> pipeline
```

No se dibujan keypoints ni esqueleto en ningun caso.

## NMS y tracking

Despues de detectar:

```python
detections = detections.with_nms(threshold=nms_threshold, class_agnostic=True)
detections = tracker.update_with_detections(detections)
```

Parametros:

| Parametro | Ubicacion | Descripcion |
|---|---|---|
| `confianza_minima` | `config.json` | Threshold de deteccion. |
| `iou_threshold` | `config.json` | IoU usado por detector YOLO. |
| `nms_threshold` | `config.json` | NMS adicional de `supervision`. |

Para videos IA densos, se uso:

```json
"confianza_minima": 0.05,
"nms_threshold": 0.35
```

## Anchors

Los anchors definen que punto del bbox se usa para saber si una persona esta dentro de una zona.

Ejemplos:

```json
"anchors": ["BOTTOM_CENTER"]
```

```json
"anchors": ["CENTER"]
```

Recomendacion:

- Camara real en angulo: `BOTTOM_CENTER`.
- Video IA/camara cenital/detecciones inestables: `CENTER`.

`foodcourt_aereo` usa `CENTER`.

## Modulos

Los modulos estan en `modules/`.

### `occupancy.py`

Responsabilidad:

- contar personas dentro de zonas
- dibujar poligonos
- dibujar bboxes/triangulos
- calcular porcentaje de ocupacion
- clasificar estado
- escribir `historico_<camara>.csv`

Config relevante:

```json
"occupancy": {
  "activo": true,
  "marcador": "ambos",
  "dibujar_bbox_todas": true,
  "barras": false,
  "intervalo_registro_seg": 5,
  "umbrales": {
    "medio": 0.6,
    "alto": 0.85
  }
}
```

`marcador` acepta:

- `bbox`
- `triangulo`
- `ambos`
- `ninguno`

`dibujar_bbox_todas=true` dibuja bboxes de todas las personas detectadas, aunque no esten dentro de zonas.

### `zone_analysis.py`

Responsabilidad:

- mostrar panel superior izquierdo con analisis por zona o grupo.
- acumular permanencia/atencion usando tiempo de video.

Tipos:

| Tipo | Que mide |
|---|---|
| `conteo` | Personas actuales. |
| `permanencia` | Tiempo acumulado con al menos una persona. |
| `atencion` | Tiempo ocupado y tiempo vacio/sin trabajador. |
| `ocupacion` | Total del grupo, aforo y zonas ocupadas. |

`foodcourt_aereo` usa grupos:

- Filas de espera
- Mesas
- Mostradores

### `analytics.py`

Responsabilidad:

- panel superior derecho de analisis global
- personas detectadas sobre aforo maximo
- histograma horario

Config:

```json
"analytics": {
  "activo": true,
  "hora_inicio": 10,
  "hora_actual": 19,
  "hora_fin": 22,
  "aforo_maximo_total": 100
}
```

### `time_in_zone.py`

Responsabilidad:

- medir tiempo individual de cada tracker dentro de zonas.

Se puede limitar a ciertas zonas:

```json
"time_in_zone": {
  "activo": true,
  "zonas": ["Mesa 1", "Mesa 2"]
}
```

### `line_crossing.py`

Responsabilidad:

- contar cruces de lineas virtuales in/out.

Requiere `lineas` en la config de camara.

### `heatmap.py`

Responsabilidad:

- acumular mapa de calor de posiciones.

Esta desactivado por defecto en la demo actual.

## Camaras configuradas

### `foodcourt_aereo`

Fuente:

```json
"video_source": "videos/crea_este_video_manten_la_cam.mp4"
```

Caracteristicas:

- 37 zonas.
- 7 filas de espera.
- 24 mesas.
- 6 mostradores.
- Anchor `CENTER`.
- Bboxes globales activas.
- Panel agrupado.

Ultimo output relevante:

```text
demo_vitpose_bbox_output.mp4
snapshots_vitpose_bbox_aereo/snapshot_00080.jpg
```

### `foodcourt_bk`

Fuente:

```json
"video_source": "videos/16251699_x5.mp4"
```

Usada para demo de permanencia y atencion en menos zonas.

### `foodcourt_demo` y `foodcourt_mall`

Camaras/videos iniciales para pruebas con zonas simples.

## Outputs

### Video anotado

Se genera con:

```powershell
python main.py --camara foodcourt_aereo --sin-ventana --output demo.mp4
```

### Snapshots

Se generan con:

```powershell
--snapshots snapshots_dir --snapshot-cada 20
```

### Historico CSV

Archivo:

```text
historico_<camara>.csv
```

Columnas:

```text
timestamp,zona,personas,aforo_maximo,ocupacion_pct,estado
```

El CSV lo escribe `OccupancyModule`.

## Landing HTML

Archivo:

```text
Landing_food_court.html
```

Contiene:

- dataset simulado en JS
- filtros por dia/local/hora
- KPIs
- grafico SVG
- alertas
- chat IA

El chat llama:

```js
fetch("/api/chat")
```

No llama directo a OpenAI.

Servidor:

```text
scripts/serve_landing_openai.py
```

Ese backend:

1. Sirve `Landing_food_court.html`.
2. Recibe pregunta + resumen del dataset.
3. Llama a OpenAI con `OPENAI_API_KEY`.
4. Devuelve respuesta al frontend.

## Reporteria

### Datos dummy

```powershell
python scripts\generate_dummy_reporting_data.py
```

Genera:

```text
data/reporting/aforo_timeseries_dummy.csv
data/reporting/resumen_horario_dummy.csv
data/reporting/line_crossing_dummy.csv
data/reporting/alertas_dummy.csv
data/reporting/contexto_agente_dummy.json
```

### Reporte HTML

```powershell
python scripts\generate_html_report.py --camara foodcourt_bk
```

Genera:

```text
data/reporting/reporte_aforo_foodcourt.html
```

## Operacion diaria

### Correr una camara y generar video

```powershell
python main.py --camara foodcourt_aereo --sin-ventana --output demo_vitpose_bbox_output.mp4 --snapshots snapshots_vitpose_bbox_aereo --snapshot-cada 20
```

### Ver camaras disponibles

```powershell
python main.py --listar-camaras
```

### Cambiar detector a YOLO

En `config.json`:

```json
"detector": {
  "backend": "yolo"
}
```

Y usar:

```json
"modelo": "yolov8x.pt"
```

### Cambiar detector a RT-DETR/ViTPose

En `config.json`:

```json
"detector": {
  "backend": "vitpose_transformers",
  "person_detector_model": "PekingU/rtdetr_r50vd_coco_o365",
  "pose_model": "usyd-community/vitpose-plus-huge",
  "validar_con_pose": false
}
```

### Activar validacion real con ViTPose++ Huge

```json
"validar_con_pose": true
```

Advertencia: en video completo puede ser muy lento y consumir mucha RAM.

## Troubleshooting

### No detecta suficientes personas

Revisar:

- `confianza_minima`
- `anchors`
- `nms_threshold`
- si el video es real o generado por IA

Para video IA se uso:

```json
"confianza_minima": 0.05
```

### Cuenta personas fuera de zona pero no dentro

Probable causa:

- anchor cae fuera del poligono.

Solucion:

```json
"anchors": ["CENTER"]
```

### Se ven bboxes pero no aumenta el conteo de zona

Eso es esperado si las bboxes no intersectan el poligono con el anchor configurado.

Para diagnosticar:

- activar `dibujar_bbox_todas`
- usar `CENTER`
- revisar poligonos en `configs/<camara>.json`

### El modelo ViTPose Huge tarda demasiado

`vitpose-plus-huge` pesa varios GB. La validacion pose por persona en video puede ser impracticable sin GPU potente.

Usar:

```json
"validar_con_pose": false
```

o cambiar a:

```json
"pose_model": "usyd-community/vitpose-plus-large"
```

### El landing abre pero el chat no responde

No abrir con doble click. Usar:

```powershell
python scripts\serve_landing_openai.py
```

Luego:

```text
http://127.0.0.1:8008/
```

### Falta API key

El servidor la pedira por consola. Alternativamente:

```powershell
$env:OPENAI_API_KEY="..."
python scripts\serve_landing_openai.py
```

No guardar API keys en HTML, notebooks o commits.

## Dependencias

Archivo:

```text
requirements.txt
```

Incluye:

- `ultralytics`
- `supervision`
- `opencv-python`
- `numpy`
- `torch`
- `transformers`
- `accelerate`
- `Pillow`

Instalar:

```powershell
pip install -r requirements.txt
```

## Archivos que normalmente no se versionan

Por `.gitignore`:

- `*.pt`
- `*.mp4`
- `historico_*.csv`
- `snapshots/`
- `__pycache__/`

Esto evita subir modelos pesados, videos generados y datos temporales.

## Decisiones tecnicas relevantes

1. El video se procesa en frames submuestreados para controlar costo.
2. Todo detector debe devolver `sv.Detections`, asi los modulos son independientes del modelo.
3. Las zonas usan `supervision.PolygonZone`.
4. El conteo por zona depende del anchor, no de toda el area del bbox.
5. El landing usa backend local para proteger la API key.
6. ViTPose esta integrado como pipeline top-down, no como detector standalone.
7. Para demo en video IA, RT-DETR dio mejor conteo visual que YOLOv8X.

## Comandos utiles

```powershell
# instalar dependencias
pip install -r requirements.txt

# listar camaras
python main.py --listar-camaras

# correr camara aerea
python main.py --camara foodcourt_aereo --sin-ventana --output demo.mp4

# correr con snapshots
python main.py --camara foodcourt_aereo --sin-ventana --output demo.mp4 --snapshots snapshots_demo --snapshot-cada 20

# dibujar zonas
python draw_zones.py --camara nueva_camara --source "videos/video.mp4"

# generar datos dummy
python scripts\generate_dummy_reporting_data.py

# generar reporte HTML
python scripts\generate_html_report.py --camara foodcourt_bk

# levantar landing con agente
python scripts\serve_landing_openai.py
```

