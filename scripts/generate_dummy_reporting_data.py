"""Genera datos dummy para la reportería de aforo del food court.

Los archivos resultantes quedan en data/reporting/ y cubren:
  - serie temporal por zona cada 5 minutos
  - resumen horario para dashboard ejecutivo
  - alertas operativas
  - contexto listo para alimentar un agente LLM

No depende de pandas para mantener el proyecto liviano.
"""

from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path


OUTPUT_DIR = Path("data/reporting")
SEED = 42
FECHA_DEMO = datetime(2026, 7, 8, 10, 0, 0)
INTERVALO_MIN = 5
TOTAL_HORAS = 12
UMBRAL_MEDIO = 0.60
UMBRAL_ALTO = 0.85

ZONAS = [
    {"camara": "foodcourt_norte", "zona": "Acceso Norte", "aforo_maximo": 90, "peso": 0.72},
    {"camara": "foodcourt_central", "zona": "Mesas Centrales", "aforo_maximo": 160, "peso": 1.00},
    {"camara": "foodcourt_terraza", "zona": "Terraza", "aforo_maximo": 80, "peso": 0.62},
    {"camara": "foodcourt_locales", "zona": "Pasillo Locales", "aforo_maximo": 70, "peso": 0.78},
]


def gaussian(hora: float, centro: float, ancho: float, altura: float) -> float:
    return altura * math.exp(-0.5 * ((hora - centro) / ancho) ** 2)


def demanda_base(hora: float) -> float:
    """Curva diaria con peaks de almuerzo y tarde."""
    curva = 0.18
    curva += gaussian(hora, 13.15, 1.05, 0.70)
    curva += gaussian(hora, 18.75, 1.20, 0.48)
    curva += gaussian(hora, 21.00, 0.70, 0.18)
    return min(curva, 1.03)


def estado_desde_pct(pct: float) -> str:
    if pct >= UMBRAL_ALTO * 100:
        return "ALTO"
    if pct >= UMBRAL_MEDIO * 100:
        return "MEDIO"
    return "NORMAL"


def recomendacion_para_estado(estado: str, zona: str, hora: datetime, dwell: float) -> str:
    if estado == "ALTO":
        if dwell >= 42:
            return f"Reforzar aseo y activar apoyo de seguridad en {zona}; alta ocupacion con permanencia prolongada."
        return f"Activar control de flujo y reforzar aseo en {zona} durante los proximos 30 minutos."
    if estado == "MEDIO":
        if 12 <= hora.hour <= 14:
            return f"Preparar refuerzo preventivo de aseo en {zona} antes del siguiente bloque de almuerzo."
        return f"Monitorear {zona}; ocupacion media sin accion critica inmediata."
    return f"Operacion normal en {zona}; mantener dotacion base."


def generar_serie() -> list[dict]:
    random.seed(SEED)
    filas = []
    ocupacion_previa = {z["zona"]: 0 for z in ZONAS}
    pasos = int((TOTAL_HORAS * 60) / INTERVALO_MIN) + 1

    for paso in range(pasos):
        ts = FECHA_DEMO + timedelta(minutes=paso * INTERVALO_MIN)
        hora_decimal = ts.hour + ts.minute / 60
        base = demanda_base(hora_decimal)

        for idx, zona_cfg in enumerate(ZONAS):
            maximo = zona_cfg["aforo_maximo"]
            variacion = random.uniform(-0.055, 0.055)
            micro_pulso = 0.035 * math.sin((paso / 3.0) + idx)
            ratio = max(0.05, min(0.98, base * zona_cfg["peso"] + variacion + micro_pulso))

            # Mesas Centrales se satura con mas fuerza durante almuerzo.
            if zona_cfg["zona"] == "Mesas Centrales" and 12.5 <= hora_decimal <= 14.25:
                ratio = min(0.98, ratio + 0.10)

            personas = int(round(maximo * ratio))
            previo = ocupacion_previa[zona_cfg["zona"]]
            delta = personas - previo
            entradas = max(delta, 0) + random.randint(0, 6)
            salidas = max(-delta, 0) + random.randint(0, 5)
            ocupacion_previa[zona_cfg["zona"]] = personas

            pct = round(personas / maximo * 100, 1)
            estado = estado_desde_pct(pct)
            permanencia_prom = round(10 + 34 * ratio + random.uniform(-2.5, 2.5), 1)
            permanencia_p95 = round(permanencia_prom + 11 + random.uniform(0, 10), 1)
            conf_prom = round(random.uniform(0.78, 0.94), 3)
            alerta = estado == "ALTO" or permanencia_p95 >= 52

            filas.append(
                {
                    "timestamp": ts.isoformat(timespec="seconds"),
                    "camara": zona_cfg["camara"],
                    "zona": zona_cfg["zona"],
                    "personas": personas,
                    "aforo_maximo": maximo,
                    "ocupacion_pct": pct,
                    "estado": estado,
                    "entradas_5min": entradas,
                    "salidas_5min": salidas,
                    "permanencia_prom_min": permanencia_prom,
                    "permanencia_p95_min": permanencia_p95,
                    "detecciones_conf_prom": conf_prom,
                    "alerta": "SI" if alerta else "NO",
                    "recomendacion": recomendacion_para_estado(estado, zona_cfg["zona"], ts, permanencia_p95),
                }
            )

    return filas


def escribir_csv(path: Path, filas: list[dict], campos: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(filas)


def generar_resumen_horario(serie: list[dict]) -> list[dict]:
    grupos: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for fila in serie:
        hora = fila["timestamp"][:13] + ":00:00"
        grupos[(hora, fila["zona"])].append(fila)

    resumen = []
    for (hora, zona), filas in sorted(grupos.items()):
        prom_personas = sum(int(f["personas"]) for f in filas) / len(filas)
        prom_pct = sum(float(f["ocupacion_pct"]) for f in filas) / len(filas)
        pico = max(filas, key=lambda f: int(f["personas"]))
        entradas = sum(int(f["entradas_5min"]) for f in filas)
        salidas = sum(int(f["salidas_5min"]) for f in filas)
        dwell = sum(float(f["permanencia_prom_min"]) for f in filas) / len(filas)
        estados = [f["estado"] for f in filas]
        estado_pico = "ALTO" if "ALTO" in estados else "MEDIO" if "MEDIO" in estados else "NORMAL"
        resumen.append(
            {
                "hora": hora,
                "zona": zona,
                "personas_promedio": round(prom_personas, 1),
                "personas_pico": pico["personas"],
                "aforo_maximo": pico["aforo_maximo"],
                "ocupacion_prom_pct": round(prom_pct, 1),
                "ocupacion_pico_pct": pico["ocupacion_pct"],
                "estado_pico": estado_pico,
                "entradas_hora": entradas,
                "salidas_hora": salidas,
                "permanencia_prom_min": round(dwell, 1),
                "recomendacion": recomendacion_para_estado(
                    estado_pico,
                    zona,
                    datetime.fromisoformat(hora),
                    float(pico["permanencia_p95_min"]),
                ),
            }
        )
    return resumen


def generar_alertas(serie: list[dict]) -> list[dict]:
    alertas = []
    consecutivos: dict[str, list[dict]] = defaultdict(list)

    for fila in serie:
        zona = fila["zona"]
        if fila["estado"] == "ALTO":
            consecutivos[zona].append(fila)
        else:
            if len(consecutivos[zona]) >= 2:
                alertas.append(alerta_desde_bloque(consecutivos[zona]))
            consecutivos[zona] = []

        if float(fila["permanencia_p95_min"]) >= 55:
            alertas.append(
                {
                    "inicio": fila["timestamp"],
                    "fin": fila["timestamp"],
                    "zona": zona,
                    "tipo": "permanencia_extendida",
                    "severidad": "media",
                    "detalle": f"P95 de permanencia en {fila['permanencia_p95_min']} minutos.",
                    "accion_sugerida": f"Revisar limpieza y rotacion de mesas en {zona}.",
                }
            )

    for bloque in consecutivos.values():
        if len(bloque) >= 2:
            alertas.append(alerta_desde_bloque(bloque))

    # Eliminar duplicados exactos por si una permanencia coincide con otro evento.
    vistos = set()
    resultado = []
    for alerta in alertas:
        clave = (alerta["inicio"], alerta["zona"], alerta["tipo"])
        if clave in vistos:
            continue
        vistos.add(clave)
        resultado.append(alerta)
    return sorted(resultado, key=lambda a: (a["inicio"], a["zona"], a["tipo"]))


def alerta_desde_bloque(bloque: list[dict]) -> dict:
    inicio = bloque[0]["timestamp"]
    fin = bloque[-1]["timestamp"]
    zona = bloque[0]["zona"]
    pico = max(bloque, key=lambda f: float(f["ocupacion_pct"]))
    return {
        "inicio": inicio,
        "fin": fin,
        "zona": zona,
        "tipo": "aforo_alto_sostenido",
        "severidad": "alta",
        "detalle": f"Ocupacion alta sostenida; peak {pico['personas']}/{pico['aforo_maximo']} ({pico['ocupacion_pct']}%).",
        "accion_sugerida": f"Activar refuerzo de aseo y ordenar flujo peatonal en {zona}.",
    }


def generar_line_crossing(serie: list[dict]) -> list[dict]:
    filas = []
    acumulado = defaultdict(lambda: {"in": 0, "out": 0})
    for fila in serie:
        linea = "Acceso Food Court" if "Acceso" in fila["zona"] else f"Linea {fila['zona']}"
        entradas = int(fila["entradas_5min"])
        salidas = int(fila["salidas_5min"])
        acumulado[linea]["in"] += entradas
        acumulado[linea]["out"] += salidas
        filas.append(
            {
                "timestamp": fila["timestamp"],
                "camara": fila["camara"],
                "linea": linea,
                "entradas_5min": entradas,
                "salidas_5min": salidas,
                "entradas_acum": acumulado[linea]["in"],
                "salidas_acum": acumulado[linea]["out"],
                "flujo_neto_5min": entradas - salidas,
            }
        )
    return filas


def generar_contexto_agente(serie: list[dict], resumen: list[dict], alertas: list[dict]) -> dict:
    pico_global = max(serie, key=lambda f: float(f["ocupacion_pct"]))
    total_entradas = sum(int(f["entradas_5min"]) for f in serie)
    horas_altas = sorted({f["timestamp"][:13] + ":00:00" for f in serie if f["estado"] == "ALTO"})
    ranking_zonas = sorted(
        {
            fila["zona"]: max(
                float(r["ocupacion_pico_pct"]) for r in resumen if r["zona"] == fila["zona"]
            )
            for fila in resumen
        }.items(),
        key=lambda item: item[1],
        reverse=True,
    )
    zonas = [
        {
            "zona": z["zona"],
            "camara": z["camara"],
            "aforo_maximo": z["aforo_maximo"],
        }
        for z in ZONAS
    ]

    return {
        "caso_uso": "Gestion de aforo en Food Court",
        "fecha_demo": FECHA_DEMO.date().isoformat(),
        "timezone": "America/Santiago",
        "fuentes_dummy": {
            "serie_temporal": "data/reporting/aforo_timeseries_dummy.csv",
            "resumen_horario": "data/reporting/resumen_horario_dummy.csv",
            "line_crossing": "data/reporting/line_crossing_dummy.csv",
            "alertas": "data/reporting/alertas_dummy.csv",
        },
        "zonas": zonas,
        "reglas_alerta": {
            "estado_normal": "ocupacion < 60%",
            "estado_medio": "ocupacion >= 60% y < 85%",
            "estado_alto": "ocupacion >= 85%",
            "permanencia_extendida": "p95 de permanencia >= 55 minutos",
            "aforo_alto_sostenido": "estado ALTO por al menos 10 minutos",
        },
        "kpis_dia": {
            "total_entradas_estimadas": total_entradas,
            "pico_global": {
                "timestamp": pico_global["timestamp"],
                "zona": pico_global["zona"],
                "personas": int(pico_global["personas"]),
                "aforo_maximo": int(pico_global["aforo_maximo"]),
                "ocupacion_pct": float(pico_global["ocupacion_pct"]),
            },
            "cantidad_alertas": len(alertas),
            "horas_con_aforo_alto": horas_altas,
            "zonas_mas_exigidas": [zona for zona, _pct in ranking_zonas[:3]],
        },
        "prompt_sistema_sugerido": (
            "Eres un agente operativo para administracion de centros comerciales. "
            "Analiza aforo, permanencia, entradas, salidas y reglas de alerta. "
            "Responde con recomendaciones concretas, horarios afectados y zonas involucradas."
        ),
        "preguntas_demo": [
            "Cual fue el peak de ocupacion del dia y en que zona ocurrio?",
            "En que horarios debo reforzar aseo?",
            "Hubo aforo alto sostenido durante el almuerzo?",
            "Que recomendacion ejecutiva entregarias para manana?",
        ],
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    serie = generar_serie()
    resumen = generar_resumen_horario(serie)
    alertas = generar_alertas(serie)
    line_crossing = generar_line_crossing(serie)
    contexto = generar_contexto_agente(serie, resumen, alertas)

    escribir_csv(
        OUTPUT_DIR / "aforo_timeseries_dummy.csv",
        serie,
        [
            "timestamp",
            "camara",
            "zona",
            "personas",
            "aforo_maximo",
            "ocupacion_pct",
            "estado",
            "entradas_5min",
            "salidas_5min",
            "permanencia_prom_min",
            "permanencia_p95_min",
            "detecciones_conf_prom",
            "alerta",
            "recomendacion",
        ],
    )
    escribir_csv(
        OUTPUT_DIR / "resumen_horario_dummy.csv",
        resumen,
        [
            "hora",
            "zona",
            "personas_promedio",
            "personas_pico",
            "aforo_maximo",
            "ocupacion_prom_pct",
            "ocupacion_pico_pct",
            "estado_pico",
            "entradas_hora",
            "salidas_hora",
            "permanencia_prom_min",
            "recomendacion",
        ],
    )
    escribir_csv(
        OUTPUT_DIR / "alertas_dummy.csv",
        alertas,
        ["inicio", "fin", "zona", "tipo", "severidad", "detalle", "accion_sugerida"],
    )
    escribir_csv(
        OUTPUT_DIR / "line_crossing_dummy.csv",
        line_crossing,
        [
            "timestamp",
            "camara",
            "linea",
            "entradas_5min",
            "salidas_5min",
            "entradas_acum",
            "salidas_acum",
            "flujo_neto_5min",
        ],
    )
    with (OUTPUT_DIR / "contexto_agente_dummy.json").open("w", encoding="utf-8") as f:
        json.dump(contexto, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"Datos dummy generados en {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
