# Gestión de Aforo en Food Court

Sistema de conteo de personas con YOLO + [Supervision](https://supervision.roboflow.com) + OpenCV, con tres módulos activables/desactivables de forma independiente:

| Módulo | Qué hace | Basado en |
|---|---|---|
| `occupancy` | Aforo por zona poligonal, barra de nivel (NORMAL/MEDIO/ALTO) e histórico CSV | [occupancy_analytics](https://supervision.roboflow.com/develop/notebooks/occupancy_analytics/) |
| `time_in_zone` | Tiempo de permanencia de cada persona dentro de cada zona | [time_in_zone](https://github.com/roboflow/supervision/tree/develop/examples/time_in_zone) |
| `line_crossing` | Conteo de personas cruzando líneas virtuales (in/out) | [count-objects-crossing-the-line](https://supervision.roboflow.com/develop/notebooks/count-objects-crossing-the-line/) |
| `heatmap` | Mapa de calor acumulado de posiciones de personas | [occupancy_analytics](https://supervision.roboflow.com/develop/notebooks/occupancy_analytics/) |
| `analytics` | Contador total en pantalla + histograma de personas por hora (historia simulada + medición en vivo como hora actual) | — |
| `zone_analysis` | Panel "Análisis por zona": permanencia acumulada, tiempo atendiendo/sin trabajador o conteo, según el tipo de cada zona | — |

## Instalación

```bash
pip install -r requirements.txt
```

## Configuración por cámara

La configuración se resuelve en **dos niveles**:

- `config.json` — global: modelo, confianza, anchors, módulos por defecto y `camara_defecto`.
- `configs/<camara>.json` — por cámara o video: `video_source`, `zonas`, `lineas` y cualquier clave que quiera sobreescribir del global (se fusionan recursivamente).

Cada cámara escribe su propio histórico `historico_<camara>.csv` salvo que defina `archivo_historico`.

```bash
python main.py --listar-camaras                  # ver cámaras configuradas
python main.py --camara foodcourt_demo           # correr una cámara específica
python main.py                                   # usa camara_defecto del config global
```

## Uso

1. **Crea la cámara y dibuja sus zonas y líneas** sobre el primer frame:

```bash
python draw_zones.py --camara patio_central --source rtsp://...   # cámara nueva
python draw_zones.py --camara foodcourt_demo                      # editar existente
```

Teclas: `P` modo polígono, `L` modo línea, clic para agregar puntos, `ENTER` cierra el polígono, `S` guarda en `configs/<camara>.json`.

2. **Ejecuta el sistema**:

```bash
python main.py --camara foodcourt_demo
python main.py --activar occupancy               # solo aforo
python main.py --desactivar time_in_zone         # todo menos permanencia
python main.py --anchors BOTTOM_CENTER           # punto de conteo de la caja
python main.py --source 0                        # webcam
python main.py --sin-ventana --output out.mp4    # sin GUI, graba el video anotado
python main.py --snapshots snaps --snapshot-cada 30   # JPGs de avance
```

Durante la ejecución: `1` occupancy, `2` time_in_zone, `3` line_crossing, `4` heatmap, `5` analytics, `6` zone_analysis (alternan en vivo), `Q` sale.

`zone_analysis` se configura por cámara asignando una métrica a cada zona — `"permanencia"` (tiempo acumulado con ≥1 persona; no se reinicia y 2 personas cuentan como 1), `"atencion"` (tiempo atendiendo / sin trabajador, para mostradores) o `"conteo"` (personas ahora):

```jsonc
"zone_analysis": { "activo": true,
                   "zonas": { "Mesa 1": "permanencia", "Mostrador": "atencion", "Pasillo": "conteo" } }
```

## Anchors (punto de conteo)

El parámetro `anchors` (en `config.json` o `--anchors`) define qué punto del bounding box se usa para decidir si una persona está dentro de la zona o cruzó la línea. Acepta uno o varios valores del enum `sv.Position`:

`CENTER`, `BOTTOM_CENTER`, `BOTTOM_LEFT`, `BOTTOM_RIGHT`, `TOP_CENTER`, `TOP_LEFT`, `TOP_RIGHT`, `CENTER_LEFT`, `CENTER_RIGHT`, `CENTER_OF_MASS`

Para aforo con cámaras en ángulo, `BOTTOM_CENTER` (los pies) suele ser lo más preciso.

## Archivos de configuración

`config.json` (global):

```jsonc
{
    "camara_defecto": "foodcourt_demo",
    "modelo": "yolov8n.pt",          // se descarga solo la primera vez
    "confianza_minima": 0.3,
    "clases": [0],                   // 0 = persona (COCO)
    "anchors": ["BOTTOM_CENTER"],
    "ancho_procesamiento": 1280,     // reescala videos 4K antes de procesar
    "imgsz": 1280,                   // resolución de inferencia YOLO
    "fps_procesamiento": 7,          // submuestreo: procesa ~7 fps de la fuente (o --fps)
    "modulos": {
        "occupancy":     { "activo": true, "intervalo_registro_seg": 5,
                           "marcador": "bbox",   // bbox | triangulo | ambos | ninguno
                           "umbrales": { "medio": 0.6, "alto": 0.85 } },
        "time_in_zone":  { "activo": true, "timer": "fps" },   // "clock" para fuentes en vivo
        "line_crossing": { "activo": true },
        "heatmap":       { "activo": true, "opacidad": 0.35, "radio": 25 },
        "analytics":     { "activo": true, "hora_inicio": 6, "hora_actual": 16 }
                           // opcional "historia_simulada": [2,3,5,...] personas por hora
    }
}
```

> En occupancy, `"barras": true/false` muestra u oculta las barras de nivel de aforo de la izquierda.

`configs/<camara>.json` (por cámara — sobreescribe cualquier clave del global):

```jsonc
{
    "video_source": "videos/....mp4",   // ruta, RTSP o "0" (webcam)
    "zonas":  [ { "nombre": "Terraza", "aforo_maximo": 40, "polygon": [[x, y], ...] } ],
    "lineas": [ { "nombre": "Pasillo", "start": [x, y], "end": [x, y] } ],
    "modulos": { "occupancy": { "intervalo_registro_seg": 1 } }   // override opcional
}
```

> Las coordenadas de zonas y líneas están en el espacio ya reescalado a `ancho_procesamiento` — `draw_zones.py` aplica el mismo reescalado, así que dibujar con él siempre da coordenadas correctas.

## Salida

- **Ventana en vivo**: zonas con conteo, barra de aforo por zona con umbrales, cajas con tiempo de permanencia, líneas con contadores in/out.
- **`historico_<camara>.csv`**: serie temporal `timestamp, zona, personas, aforo_maximo, ocupacion_pct, estado` (una fila por zona cada `intervalo_registro_seg` segundos).
## Arquitectura global

La propuesta de arquitectura para llevar la solucion a multiples malls, con servidor Edge local y nube central, esta en `docs/arquitectura_global_malls.md`.

## README tecnico operativo

La guia tecnica para entender, operar y depurar el repositorio esta en `docs/README_TECNICO_OPERATIVO.md`.

## Datos dummy para reporteria

Para demos de dashboard o agente LLM sin depender de procesar un video completo:

```bash
python scripts/generate_dummy_reporting_data.py
python scripts/generate_html_report.py --camara foodcourt_bk
```

Los scripts generan archivos en `data/reporting/`:

- `aforo_timeseries_dummy.csv`: serie temporal cada 5 minutos por zona, con aforo, entradas/salidas, permanencia, estado y recomendacion.
- `resumen_horario_dummy.csv`: agregados horarios para graficos ejecutivos.
- `line_crossing_dummy.csv`: conteos dummy de entradas/salidas por linea virtual.
- `alertas_dummy.csv`: eventos de aforo alto sostenido y permanencia extendida.
- `contexto_agente_dummy.json`: contexto, reglas de alerta, KPIs y preguntas demo para un agente LLM.
- `reporte_aforo_foodcourt.html`: reporte ejecutivo HTML con analisis por zona.

## Landing con agente OpenAI

El landing `Landing_food_court.html` usa un backend local para no exponer la API key en el navegador:

```powershell
python scripts\serve_landing_openai.py
```

Si `OPENAI_API_KEY` no esta definida, el servidor la pedira por consola sin mostrarla en pantalla. Luego abrir `http://127.0.0.1:8008/`. El modelo por defecto es `gpt-4o-mini`; se puede cambiar con `$env:OPENAI_MODEL`.

## Detector ViTPose

El proyecto puede usar el pipeline `vitpose_transformers`: RT-DETR detecta personas y ViTPose++ valida/refina sobre esas cajas, sin dibujar pose. Esta configurado en `config.json` con `usyd-community/vitpose-plus-huge`.

```powershell
pip install -r requirements.txt
python main.py --camara foodcourt_aereo --sin-ventana --output demo_vitpose_output.mp4
```

El primer arranque descarga modelos grandes desde Hugging Face; `vitpose-plus-huge` pesa varios GB.
