"""Genera un reporte HTML de aforo y analisis por zona.

Por defecto usa el historico real de la camara foodcourt_bk, porque esa
configuracion contiene las metricas nuevas del modulo zone_analysis:
permanencia, atencion y conteo.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "reporting" / "reporte_aforo_foodcourt.html"
ESTADO_RANK = {"NORMAL": 0, "MEDIO": 1, "ALTO": 2}
ESTADO_COLOR = {"NORMAL": "#23845f", "MEDIO": "#b7791f", "ALTO": "#c2412d"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera reporte HTML de aforo Food Court")
    parser.add_argument("--camara", default="foodcourt_bk", help="Nombre de config en configs/<camara>.json")
    parser.add_argument("--historico", default=None, help="CSV historico a usar")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Ruta HTML de salida")
    return parser.parse_args()


def leer_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def leer_historico(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["dt"] = datetime.fromisoformat(row["timestamp"])
        row["personas"] = int(row["personas"])
        row["aforo_maximo"] = int(row["aforo_maximo"])
        row["ocupacion_pct"] = float(row["ocupacion_pct"])
    return sorted(rows, key=lambda r: (r["dt"], r["zona"]))


def fmt_hms(segundos: float) -> str:
    segundos = int(round(segundos))
    horas, resto = divmod(segundos, 3600)
    minutos, seg = divmod(resto, 60)
    if horas:
        return f"{horas}h {minutos:02d}m"
    return f"{minutos}m {seg:02d}s"


def pct(valor: float) -> str:
    return f"{valor:.1f}%"


def estado_global(rows: list[dict]) -> str:
    return max((r["estado"] for r in rows), key=lambda e: ESTADO_RANK.get(e, 0))


def intervalo_medio(rows: list[dict]) -> float:
    timestamps = sorted({r["dt"] for r in rows})
    if len(timestamps) < 2:
        return 0.0
    diffs = [(b - a).total_seconds() for a, b in zip(timestamps, timestamps[1:])]
    return mean(diffs)


def metricas_zona(rows: list[dict], config_camara: dict) -> list[dict]:
    por_zona = defaultdict(list)
    for row in rows:
        por_zona[row["zona"]].append(row)

    tipos = config_camara.get("modulos", {}).get("zone_analysis", {}).get("zonas", {})
    intervalo = intervalo_medio(rows)
    resumen = []
    for zona_cfg in config_camara.get("zonas", []):
        zona = zona_cfg["nombre"]
        datos = sorted(por_zona.get(zona, []), key=lambda r: r["dt"])
        if not datos:
            continue
        ocupados = sum(1 for r in datos if r["personas"] > 0)
        vacios = len(datos) - ocupados
        tipo = tipos.get(zona, "conteo")
        max_row = max(datos, key=lambda r: r["personas"])
        promedio = mean(r["personas"] for r in datos)
        ocupacion_prom = mean(r["ocupacion_pct"] for r in datos)
        estado = estado_global(datos)
        ocupado_seg = max(0.0, ocupados - 1) * intervalo if ocupados else 0.0
        vacio_seg = max(0.0, vacios) * intervalo

        if tipo == "permanencia":
            metrica_principal = fmt_hms(ocupado_seg)
            detalle = "Tiempo acumulado con la zona ocupada"
        elif tipo == "atencion":
            metrica_principal = fmt_hms(ocupado_seg)
            detalle = f"Sin trabajador: {fmt_hms(vacio_seg)}"
        else:
            metrica_principal = f"{max_row['personas']} personas"
            detalle = f"Promedio: {promedio:.1f} personas"

        resumen.append(
            {
                "zona": zona,
                "tipo": tipo,
                "aforo_maximo": zona_cfg.get("aforo_maximo", max_row["aforo_maximo"]),
                "personas_promedio": promedio,
                "personas_pico": max_row["personas"],
                "ocupacion_prom": ocupacion_prom,
                "ocupacion_pico": max_row["ocupacion_pct"],
                "estado": estado,
                "metrica_principal": metrica_principal,
                "detalle": detalle,
                "ocupado_seg": ocupado_seg,
                "vacio_seg": vacio_seg,
                "ultimo": datos[-1],
            }
        )
    return resumen


def serie_total(rows: list[dict]) -> list[tuple[str, int]]:
    por_ts = defaultdict(int)
    for row in rows:
        por_ts[row["dt"]] += row["personas"]
    return [(dt.strftime("%H:%M:%S"), total) for dt, total in sorted(por_ts.items())]


def recomendaciones(zonas: list[dict], rows: list[dict]) -> list[str]:
    recs = []
    altas = [z for z in zonas if z["estado"] == "ALTO"]
    medias = [z for z in zonas if z["estado"] == "MEDIO"]
    atencion = [z for z in zonas if z["tipo"] == "atencion"]
    permanencia = [z for z in zonas if z["tipo"] == "permanencia"]

    if altas:
        nombres = ", ".join(z["zona"] for z in altas)
        recs.append(f"Activar refuerzo operativo inmediato en {nombres}; se detecto estado ALTO durante la muestra.")
    elif medias:
        nombres = ", ".join(z["zona"] for z in medias)
        recs.append(f"Preparar refuerzo preventivo en {nombres}; la ocupacion llego a nivel MEDIO.")
    else:
        recs.append("Mantener dotacion base; la muestra se mantuvo bajo el umbral de ocupacion media.")

    for zona in atencion:
        if zona["vacio_seg"] > 0:
            recs.append(f"Revisar cobertura del mostrador: {zona['zona']} acumulo {fmt_hms(zona['vacio_seg'])} sin trabajador/persona detectada.")
        else:
            recs.append(f"Mantener monitoreo de {zona['zona']}; no se observaron intervalos vacios en la muestra.")

    if permanencia:
        top = max(permanencia, key=lambda z: z["ocupado_seg"])
        recs.append(f"Priorizar limpieza y rotacion en {top['zona']}; registra la mayor permanencia acumulada ({fmt_hms(top['ocupado_seg'])}).")

    if len({r["dt"] for r in rows}) < 6:
        recs.append("La ventana de datos es corta; para decisiones comerciales conviene capturar al menos un bloque completo de almuerzo o tarde.")
    return recs


def svg_line_chart(points: list[tuple[str, int]]) -> str:
    width, height = 760, 220
    pad_l, pad_r, pad_t, pad_b = 46, 20, 18, 34
    if not points:
        return ""
    max_y = max(total for _label, total in points) or 1
    min_y = 0
    chart_w = width - pad_l - pad_r
    chart_h = height - pad_t - pad_b
    coords = []
    for idx, (_label, total) in enumerate(points):
        x = pad_l + (idx * chart_w / max(1, len(points) - 1))
        y = pad_t + chart_h - ((total - min_y) * chart_h / max(1, max_y - min_y))
        coords.append((x, y, total))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _total in coords)
    circles = "\n".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4"><title>{html.escape(points[i][0])}: {total} personas</title></circle>'
        for i, (x, y, total) in enumerate(coords)
    )
    labels = ""
    if points:
        labels = (
            f'<text x="{pad_l}" y="{height - 9}" class="axis">{html.escape(points[0][0])}</text>'
            f'<text x="{width - pad_r}" y="{height - 9}" class="axis end">{html.escape(points[-1][0])}</text>'
        )
    return f"""
    <svg viewBox="0 0 {width} {height}" role="img" aria-label="Serie temporal de personas detectadas">
      <line x1="{pad_l}" y1="{pad_t + chart_h}" x2="{width - pad_r}" y2="{pad_t + chart_h}" class="chart-grid" />
      <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + chart_h}" class="chart-grid" />
      <text x="8" y="{pad_t + 4}" class="axis">{max_y}</text>
      <text x="14" y="{pad_t + chart_h}" class="axis">0</text>
      <polyline points="{poly}" />
      {circles}
      {labels}
    </svg>
    """


def render(args: argparse.Namespace, rows: list[dict], config_camara: dict) -> str:
    zonas = metricas_zona(rows, config_camara)
    puntos = serie_total(rows)
    inicio = min(r["dt"] for r in rows)
    fin = max(r["dt"] for r in rows)
    total_actual = sum(z["ultimo"]["personas"] for z in zonas)
    total_maximo = sum(int(z["aforo_maximo"]) for z in zonas)
    total_pico = max(sum(r["personas"] for r in rows if r["dt"] == ts) for ts in {r["dt"] for r in rows})
    ocupacion_actual = total_actual / max(1, total_maximo) * 100
    estado = estado_global(rows)
    zona_peak = max(zonas, key=lambda z: z["ocupacion_pico"])
    recs = recomendaciones(zonas, rows)
    snapshot = "../../snapshots_bk/snapshot_00075.jpg"

    rows_zonas = "\n".join(
        f"""
        <tr>
          <td><strong>{html.escape(z['zona'])}</strong><span>{html.escape(z['tipo'])}</span></td>
          <td>{html.escape(z['metrica_principal'])}<span>{html.escape(z['detalle'])}</span></td>
          <td>{z['personas_pico']} / {z['aforo_maximo']}<span>{pct(z['ocupacion_pico'])} peak</span></td>
          <td>{z['personas_promedio']:.1f}<span>{pct(z['ocupacion_prom'])} promedio</span></td>
          <td><b class="state {html.escape(z['estado'].lower())}">{html.escape(z['estado'])}</b></td>
        </tr>
        """
        for z in zonas
    )
    rec_items = "\n".join(f"<li>{html.escape(rec)}</li>" for rec in recs)
    zona_cards = "\n".join(
        f"""
        <article class="zone-card">
          <div>
            <h3>{html.escape(z['zona'])}</h3>
            <p>{html.escape(z['tipo'].capitalize())}</p>
          </div>
          <strong>{html.escape(z['metrica_principal'])}</strong>
          <div class="bar"><i style="width:{min(100, z['ocupacion_pico']):.1f}%; background:{ESTADO_COLOR.get(z['estado'], '#23845f')}"></i></div>
          <span>{pct(z['ocupacion_pico'])} de ocupacion maxima observada</span>
        </article>
        """
        for z in zonas
    )

    return f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Reporte de Aforo Food Court</title>
  <style>
    :root {{
      --ink:#17202a;
      --muted:#667085;
      --line:#d9dee7;
      --panel:#ffffff;
      --soft:#f4f7f9;
      --teal:#176b6a;
      --blue:#285f9f;
      --amber:#b7791f;
      --red:#c2412d;
      --green:#23845f;
    }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:Arial, Helvetica, sans-serif; color:var(--ink); background:var(--soft); }}
    header {{ min-height:340px; color:white; position:relative; display:grid; align-items:end; padding:32px; background:#18222e; overflow:hidden; }}
    header img {{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; opacity:.42; }}
    header::after {{ content:""; position:absolute; inset:0; background:linear-gradient(90deg, rgba(10,18,27,.92), rgba(10,18,27,.58) 52%, rgba(10,18,27,.18)); }}
    .hero {{ position:relative; z-index:1; max-width:1120px; width:100%; margin:0 auto; }}
    .eyebrow {{ font-size:13px; text-transform:uppercase; letter-spacing:0; font-weight:700; color:#9de0d8; }}
    h1 {{ margin:10px 0 12px; font-size:42px; line-height:1.05; letter-spacing:0; max-width:760px; }}
    .hero p {{ margin:0; max-width:760px; font-size:17px; line-height:1.5; color:#e6eef3; }}
    main {{ max-width:1120px; margin:0 auto; padding:24px 20px 44px; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin-top:-54px; position:relative; z-index:2; }}
    .kpi, section, .zone-card {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; box-shadow:0 10px 24px rgba(17,24,39,.06); }}
    .kpi {{ padding:16px; min-height:112px; }}
    .kpi span, td span, .zone-card span, .zone-card p {{ display:block; color:var(--muted); font-size:12px; margin-top:5px; }}
    .kpi strong {{ display:block; margin-top:9px; font-size:27px; line-height:1.1; }}
    section {{ margin-top:18px; padding:20px; }}
    h2 {{ margin:0 0 14px; font-size:22px; }}
    .grid {{ display:grid; grid-template-columns:1.35fr .85fr; gap:18px; }}
    .zones {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; }}
    .zone-card {{ padding:15px; box-shadow:none; }}
    .zone-card h3 {{ margin:0; font-size:16px; }}
    .zone-card strong {{ display:block; font-size:22px; margin:14px 0 12px; }}
    .bar {{ height:8px; border-radius:999px; background:#e6e9ee; overflow:hidden; }}
    .bar i {{ display:block; height:100%; }}
    table {{ width:100%; border-collapse:collapse; }}
    th, td {{ text-align:left; border-bottom:1px solid var(--line); padding:12px 10px; vertical-align:top; }}
    th {{ font-size:12px; text-transform:uppercase; letter-spacing:0; color:#475467; background:#f8fafc; }}
    tr:last-child td {{ border-bottom:0; }}
    .state {{ display:inline-block; border-radius:999px; padding:5px 9px; font-size:12px; color:white; }}
    .normal {{ background:var(--green); }}
    .medio {{ background:var(--amber); }}
    .alto {{ background:var(--red); }}
    ul {{ margin:0; padding-left:20px; }}
    li {{ margin:10px 0; line-height:1.45; }}
    svg {{ width:100%; height:auto; display:block; }}
    polyline {{ fill:none; stroke:var(--teal); stroke-width:4; stroke-linecap:round; stroke-linejoin:round; }}
    circle {{ fill:var(--blue); }}
    .chart-grid {{ stroke:#cfd6df; stroke-width:1; }}
    .axis {{ fill:#667085; font-size:12px; }}
    .axis.end {{ text-anchor:end; }}
    .note {{ color:var(--muted); font-size:13px; margin-top:12px; line-height:1.45; }}
    @media (max-width: 860px) {{
      header {{ padding:24px 18px; min-height:300px; }}
      h1 {{ font-size:31px; }}
      .kpis, .zones, .grid {{ grid-template-columns:1fr; }}
      .kpis {{ margin-top:16px; }}
      section {{ padding:16px; }}
      table {{ font-size:14px; }}
    }}
  </style>
</head>
<body>
  <header>
    <img src="{snapshot}" alt="Frame anotado del sistema de aforo">
    <div class="hero">
      <div class="eyebrow">Gestion de Aforo en Food Court</div>
      <h1>Reporte ejecutivo de ocupacion y analisis por zona</h1>
      <p>Camara {html.escape(args.camara)} · muestra desde {inicio.strftime('%d-%m-%Y %H:%M:%S')} hasta {fin.strftime('%H:%M:%S')} · fuente {html.escape(Path(args.historico or '').name or 'historico_foodcourt_bk.csv')}</p>
    </div>
  </header>
  <main>
    <div class="kpis">
      <div class="kpi"><span>Aforo actual observado</span><strong>{total_actual}/{total_maximo}</strong><span>{pct(ocupacion_actual)} de ocupacion</span></div>
      <div class="kpi"><span>Peak total</span><strong>{total_pico}</strong><span>personas simultaneas</span></div>
      <div class="kpi"><span>Zona mas exigida</span><strong>{html.escape(zona_peak['zona'])}</strong><span>{pct(zona_peak['ocupacion_pico'])} peak</span></div>
      <div class="kpi"><span>Estado operacional</span><strong style="color:{ESTADO_COLOR.get(estado, '#23845f')}">{html.escape(estado)}</strong><span>segun umbrales de ocupacion</span></div>
    </div>

    <section>
      <h2>Analisis por zona</h2>
      <div class="zones">{zona_cards}</div>
    </section>

    <div class="grid">
      <section>
        <h2>Serie temporal total</h2>
        {svg_line_chart(puntos)}
        <p class="note">La linea suma las personas detectadas en todas las zonas para cada timestamp registrado.</p>
      </section>
      <section>
        <h2>Recomendaciones</h2>
        <ul>{rec_items}</ul>
      </section>
    </div>

    <section>
      <h2>Detalle de metricas nuevas</h2>
      <table>
        <thead>
          <tr>
            <th>Zona</th>
            <th>Metrica del modulo</th>
            <th>Peak</th>
            <th>Promedio</th>
            <th>Estado</th>
          </tr>
        </thead>
        <tbody>{rows_zonas}</tbody>
      </table>
      <p class="note">Permanencia y atencion se calculan como tiempo acumulado con al menos una persona detectada en la zona, siguiendo la logica del modulo `zone_analysis`.</p>
    </section>
  </main>
</body>
</html>
"""


def main() -> None:
    args = parse_args()
    config_path = ROOT / "configs" / f"{args.camara}.json"
    config_camara = leer_json(config_path)
    historico = Path(args.historico) if args.historico else ROOT / f"historico_{args.camara}.csv"
    if not historico.is_absolute():
        historico = ROOT / historico
    rows = leer_historico(historico)
    if not rows:
        raise SystemExit(f"No hay filas en {historico}")
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    html_report = render(args, rows, config_camara)
    output.write_text(html_report, encoding="utf-8")
    print(f"Reporte HTML generado: {output}")


if __name__ == "__main__":
    main()
