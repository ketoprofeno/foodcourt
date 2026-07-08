"""Carga de configuracion global + por camara.

La configuracion se resuelve en dos niveles:
  1. config.json          -> valores globales (modelo, umbrales, modulos, ...)
  2. configs/<camara>.json -> especifico de cada camara o video: video_source,
     zonas, lineas y cualquier clave que quiera sobreescribir del global.

Cada camara escribe su propio historico (historico_<camara>.csv) salvo que
su archivo defina otro nombre.
"""

import json
import os

DIR_CONFIGS = "configs"


def merge_config(base: dict, override: dict) -> dict:
    """Fusion recursiva: los dicts se combinan, el resto se sobreescribe."""
    result = dict(base)
    for clave, valor in override.items():
        if isinstance(valor, dict) and isinstance(result.get(clave), dict):
            result[clave] = merge_config(result[clave], valor)
        else:
            result[clave] = valor
    return result


def listar_camaras() -> list:
    if not os.path.isdir(DIR_CONFIGS):
        return []
    return sorted(
        os.path.splitext(f)[0] for f in os.listdir(DIR_CONFIGS) if f.endswith(".json")
    )


def ruta_config_camara(camara: str) -> str:
    """Acepta un nombre ("foodcourt_demo") o una ruta a .json directa."""
    if camara.endswith(".json"):
        return camara
    return os.path.join(DIR_CONFIGS, f"{camara}.json")


def cargar_config(config_path: str = "config.json", camara: str | None = None):
    """Devuelve (config_fusionada, ruta_archivo_camara | None)."""
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)

    camara = camara or config.get("camara_defecto")
    if not camara:
        return config, None

    ruta = ruta_config_camara(camara)
    if not os.path.exists(ruta):
        disponibles = ", ".join(listar_camaras()) or "(ninguna)"
        raise SystemExit(
            f"No existe la configuracion de camara: {ruta}. Disponibles: {disponibles}"
        )
    with open(ruta, encoding="utf-8") as f:
        config_camara = json.load(f)

    config = merge_config(config, config_camara)
    nombre = os.path.splitext(os.path.basename(ruta))[0]
    config["camara"] = nombre

    # historico propio por camara, salvo que su archivo defina uno
    definido = config_camara.get("modulos", {}).get("occupancy", {}).get("archivo_historico")
    if not definido:
        config.setdefault("modulos", {}).setdefault("occupancy", {})[
            "archivo_historico"
        ] = f"historico_{nombre}.csv"

    return config, ruta
