import json
from pathlib import Path

cdmx_path = Path("public/static/data/ciclovias_cdmx.geojson")
osm_path = Path("osm_ciclovias_cdmx.geojson")
salida_path = Path("public/static/data/ciclovias_cdmx.geojson")

with cdmx_path.open("r", encoding="utf-8") as f:
    cdmx_data = json.load(f)

with osm_path.open("r", encoding="utf-8") as f:
    osm_data = json.load(f)

features_finales = []
vistos = set()

def firma_geometria(geom):
    if not geom:
        return ""
    gtype = geom.get("type", "")
    coords = geom.get("coordinates", [])
    return f"{gtype}:{json.dumps(coords[:2], separators=(',', ':'))}"

# 1. Priorizar catálogo oficial de CDMX
for feat in cdmx_data.get("features", []):
    geom = feat.get("geometry")
    if not geom or geom.get("type") not in ("LineString", "MultiLineString"):
        continue
    props = dict(feat.get("properties") or {})
    props["FUENTE"] = "CDMX"
    nombre = (props.get("NOMBRE") or props.get("VIALIDAD") or "").strip().lower()
    clave = f"{nombre}|{firma_geometria(geom)}"
    vistos.add(clave)
    features_finales.append({
        "type": "Feature",
        "properties": props,
        "geometry": geom
    })

# 2. Agregar tramos de OSM que no estén ya cubiertos
for feat in osm_data.get("features", []):
    geom = feat.get("geometry")
    if not geom or geom.get("type") not in ("LineString", "MultiLineString"):
        continue
    tags = feat.get("properties") or {}
    nombre_osm = (tags.get("name") or tags.get("name:es") or "Vía ciclable OSM").strip()
    clave = f"{nombre_osm.lower()}|{firma_geometria(geom)}"
    if clave in vistos:
        continue
    vistos.add(clave)

    es_confinada = (
        tags.get("highway") == "cycleway"
        or "track" in {
            tags.get("cycleway"),
            tags.get("cycleway:left"),
            tags.get("cycleway:right"),
            tags.get("cycleway:both"),
        }
    )

    features_finales.append({
        "type": "Feature",
        "properties": {
            "NOMBRE": nombre_osm,
            "TIPO_IC": "Ciclovía / Carril confinado" if es_confinada else "Carril compartido / ciclable (OSM)",
            "VIALIDAD": nombre_osm,
            "ALCALDIA": tags.get("addr:borough") or tags.get("is_in:municipality") or "CDMX",
            "ESTADO": "En operación",
            "FUENTE": "OSM",
        },
        "geometry": geom,
    })

geojson_fusionado = {
    "type": "FeatureCollection",
    "features": features_finales,
}

salida_path.parent.mkdir(parents=True, exist_ok=True)
with salida_path.open("w", encoding="utf-8") as f:
    json.dump(geojson_fusionado, f, ensure_ascii=False)

print(f"Total tramos fusionados: {len(features_finales)}")