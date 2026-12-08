#!/usr/bin/env python3
"""Extract GlobalBuildingAtlas (GBA) LoD1 buildings for a bounding box.

Reproduces the join of the official `produce_lod1.py` (zhu-xlab/GBA.LoD1 on
Hugging Face) for one area only, instead of the whole 5x5 degree tile:

    polygons = GBA.ODbLPolygon tile  (OSM + Microsoft, ODbL)
             + GBA.Polygon tile      (Google Open Buildings / CLSM / GBA's own, CC BY-NC 4.0)
    heights  = GBA.LoD1 JSON tile, keyed by  source + id + region

Inputs follow the layout of the Hugging Face repos:
    <raw>/ODbLPolygon/<continent>/<tile>.geojson
    <raw>/Polygon/<continent>/<tile>.geojson
    <raw>/LoD1/<continent>/<tile>.json

All GBA polygons are EPSG:3857 (some ODbL files are mislabelled EPSG:4326;
the GBA README says to treat them as EPSG:3857, which is done here).

Output: one GeoPackage, layer `buildings`, EPSG:4326, sorted by `gba_key`,
plus an accounting JSON next to it.

Usage (Arar, Saudi Arabia):
    python3 extract_gba_buildings.py --raw RAW --tile africa/e040_n35_e045_n30 \
        --bbox 40.90 30.85 41.20 31.10 --out arar_gba_buildings.gpkg
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import geopandas as gpd
import ijson
import pandas as pd
import pyogrio
import shapely
from pyproj import CRS, Transformer

GBA_CRS = CRS.from_epsg(3857)
OUT_CRS = CRS.from_epsg(4326)

PARTS = {
    # folder name -> licence of that part
    "ODbLPolygon": "ODbL-1.0",
    "Polygon": "CC-BY-NC-4.0",
}


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def bbox_to_3857(bbox4326: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    # EPSG:3857 is cylindrical (lon linear, lat monotonic), so a lon/lat box
    # maps exactly onto an axis-aligned box: the corners are enough.
    t = Transformer.from_crs(OUT_CRS, GBA_CRS, always_xy=True)
    xmin, ymin = t.transform(bbox4326[0], bbox4326[1])
    xmax, ymax = t.transform(bbox4326[2], bbox4326[3])
    return (xmin, ymin, xmax, ymax)


def read_part(path: Path, bbox3857, licence: str, acct: dict) -> gpd.GeoDataFrame:
    info = pyogrio.read_info(path)
    log(f"  {path.name}: {info['features']:,} features in tile, declared CRS {info['crs']}")
    gdf = pyogrio.read_dataframe(path, bbox=bbox3857)
    # Force EPSG:3857 regardless of the declared CRS (GBA README).
    gdf = gdf.set_crs(GBA_CRS, allow_override=True)
    gdf["licence"] = licence
    acct[f"{path.parent.parent.name}_tile_features"] = int(info["features"])
    acct[f"{path.parent.parent.name}_declared_crs"] = str(info["crs"])
    acct[f"{path.parent.parent.name}_in_bbox"] = int(len(gdf))
    log(f"    -> {len(gdf):,} intersect the bbox")
    return gdf


def repair(gdf: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, int, int]:
    """make_valid invalid geometries, keep their polygonal part, drop if empty.

    Returns (gdf, n_repaired, n_dropped).
    """
    invalid = ~gdf.geometry.is_valid
    if not invalid.any():
        return gdf, 0, 0
    fixed = shapely.make_valid(gdf.loc[invalid, "geometry"].values)
    fixed = [shapely.union_all([g for g in shapely.get_parts(f)
                                if g.geom_type in ("Polygon", "MultiPolygon")]) for f in fixed]
    gdf = gdf.copy()
    gdf.loc[invalid, "geometry"] = fixed
    empty = gdf.geometry.is_empty
    return gdf[~empty].copy(), int(invalid.sum()), int(empty.sum())


def load_heights(json_path: Path, wanted: set[str]) -> pd.DataFrame:
    """Stream the (large) LoD1 JSON and keep only the keys we need."""
    rows = []
    n = 0
    with open(json_path, "rb") as f:
        for key, value in ijson.kvitems(f, ""):
            n += 1
            if key in wanted:
                h, v = value.get("height"), value.get("var")
                rows.append((key, float(h) if h is not None else None,
                             float(v) if v is not None else None))
    log(f"  {json_path.name}: scanned {n:,} height records, matched {len(rows):,}")
    df = pd.DataFrame(rows, columns=["gba_key", "height", "var"])
    return df, n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--tile", required=True, help="e.g. africa/e040_n35_e045_n30")
    ap.add_argument("--bbox", type=float, nargs=4, required=True, metavar=("W", "S", "E", "N"),
                    help="lon/lat bounding box in EPSG:4326")
    ap.add_argument("--utm", type=int, default=None, help="EPSG code for area_m2 (default: estimated UTM)")
    ap.add_argument("--cluster-buffer", type=float, default=100.0,
                    help="buffer (m) per building when linking built-up clusters; gaps <= 2x are bridged")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    acct: dict = {"bbox_epsg4326": args.bbox, "tile": args.tile, "run_date": date.today().isoformat()}
    bbox3857 = bbox_to_3857(tuple(args.bbox))
    acct["bbox_epsg3857"] = [round(c, 3) for c in bbox3857]
    log(f"bbox 4326 {args.bbox} -> 3857 {acct['bbox_epsg3857']}")

    # 1. Polygons from both parts -------------------------------------------
    parts = []
    for folder, licence in PARTS.items():
        p = args.raw / folder / f"{args.tile}.geojson"
        parts.append(read_part(p, bbox3857, licence, acct))
    gdf = pd.concat(parts, ignore_index=True)
    gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=GBA_CRS)
    n0 = len(gdf)
    acct["polygons_in_bbox"] = n0

    # 2. Hygiene -------------------------------------------------------------
    empty = gdf.geometry.isna() | gdf.geometry.is_empty
    acct["dropped_empty_geometry"] = int(empty.sum())
    gdf = gdf[~empty].copy()

    gdf, acct["repaired_invalid_geometry"], acct["dropped_after_repair_empty"] = repair(gdf)

    gdf["gba_key"] = gdf["source"].astype(str) + gdf["id"].astype(str) + gdf["region"].astype(str)
    dup_key = gdf.duplicated("gba_key", keep="first")
    acct["dropped_duplicate_key"] = int(dup_key.sum())
    gdf = gdf[~dup_key].copy()

    dup_geom = gdf.geometry.to_wkb().duplicated(keep="first")
    acct["dropped_duplicate_geometry"] = int(dup_geom.sum())
    gdf = gdf[~dup_geom].copy()

    # 3. Heights -------------------------------------------------------------
    heights, n_json = load_heights(args.raw / "LoD1" / f"{args.tile}.json", set(gdf["gba_key"]))
    acct["lod1_json_records_in_tile"] = n_json
    gdf = gdf.merge(heights, on="gba_key", how="left", validate="one_to_one")
    acct["with_height"] = int(gdf["height"].notna().sum())
    acct["without_height"] = int(gdf["height"].isna().sum())

    # 4. Derived attributes --------------------------------------------------
    utm = CRS.from_epsg(args.utm) if args.utm else gdf.to_crs(OUT_CRS).estimate_utm_crs()
    acct["area_crs"] = utm.to_string()
    geom_utm = gdf.geometry.to_crs(utm)
    gdf["area_m2"] = geom_utm.area.round(1)

    # Built-up clusters: buildings linked by gaps <= 2 * buffer. Each building's
    # buffer lies inside exactly one component of the union, so a point on the
    # building assigns it unambiguously. IDs are ranked by size (1 = largest).
    blobs = gpd.GeoDataFrame(geometry=shapely.get_parts(shapely.union_all(
        geom_utm.buffer(args.cluster_buffer, quad_segs=4).values)), crs=utm)
    pts = gpd.GeoDataFrame({"gba_key": gdf["gba_key"].values},
                           geometry=geom_utm.representative_point().values, crs=utm)
    hit = gpd.sjoin(pts, blobs, predicate="within", how="left")
    assert len(hit) == len(gdf) and hit["index_right"].notna().all(), "cluster assignment not 1:1"
    size = hit.groupby("index_right")["gba_key"].agg(["size", "min"])
    size = size.sort_values(["size", "min"], ascending=[False, True])
    rank = pd.Series(range(1, len(size) + 1), index=size.index)
    gdf["cluster_id"] = hit["index_right"].map(rank).astype("int32").values
    gdf["cluster_n"] = hit["index_right"].map(size["size"]).astype("int32").values
    acct["clusters"] = {"buffer_m": args.cluster_buffer, "n_clusters": int(len(size)),
                        "largest": [int(s) for s in size["size"].head(5)]}

    # 5. Write ---------------------------------------------------------------
    gdf = gdf.to_crs(OUT_CRS)
    # Reprojection can turn a near-degenerate vertex into a self-intersection.
    gdf, acct["repaired_after_reprojection"], dropped = repair(gdf)
    acct["dropped_after_repair_empty"] += dropped
    cols = ["gba_key", "source", "id", "region", "licence", "height", "var", "area_m2",
            "cluster_id", "cluster_n", "geometry"]
    gdf = gdf[cols].sort_values("gba_key").reset_index(drop=True)
    acct["written"] = int(len(gdf))
    acct["source_counts"] = {k: int(v) for k, v in gdf["source"].value_counts().items()}
    acct["licence_counts"] = {k: int(v) for k, v in gdf["licence"].value_counts().items()}

    # every row is accounted for
    lost = (n0 - acct["dropped_empty_geometry"] - acct["dropped_after_repair_empty"]
            - acct["dropped_duplicate_key"] - acct["dropped_duplicate_geometry"])
    assert lost == acct["written"], (lost, acct["written"])
    assert gdf.crs == OUT_CRS and gdf.geometry.is_valid.all()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.exists():
        args.out.unlink()  # idempotent re-runs
    pyogrio.write_dataframe(gdf, args.out, layer="buildings", driver="GPKG")
    acct_path = args.out.with_suffix(".accounting.json")
    acct_path.write_text(json.dumps(acct, indent=2) + "\n")
    log(json.dumps(acct, indent=2))
    log(f"wrote {args.out} and {acct_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
