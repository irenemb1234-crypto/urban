# Arar (Saudi Arabia): GlobalBuildingAtlas buildings

35,985 building footprints with LoD1 heights for Arar, extracted from
[GlobalBuildingAtlas](https://github.com/zhu-xlab/GlobalBuildingAtlas) (GBA).

| | |
|---|---|
| File | `arar_gba_buildings.gpkg`, layer `buildings` (not committed: see *Licences*) |
| Extent | bbox 40.90–41.20°E, 30.85–31.10°N (city, airport and peri-urban fringe) |
| CRS | EPSG:4326 (GBA's original is EPSG:3857); `area_m2` computed in EPSG:32637 (UTM 37N) |
| Retrieved | 2026-12-08 |
| Preview | `arar_gba_preview.png` |
| Run log | `arar_gba_buildings.accounting.json` (counts for every stage) |

## Sources

All from the GBA 5°×5° tile `e040_n35_e045_n30` (40–45°E, 30–35°N), continent folder `africa`.

| Part | File | Licence | SHA-256 | Used for |
|---|---|---|---|---|
| I: [GBA.ODbLPolygon](https://huggingface.co/datasets/zhu-xlab/GBA.ODbLPolygon) | `africa/e040_n35_e045_n30.geojson` (2.09 GB, 4,220,694 polygons) | ODbL 1.0 | `8e926f81…85681fc33` | all 35,985 footprints |
| II: [GBA.LoD1](https://huggingface.co/datasets/zhu-xlab/GBA.LoD1) | `Polygon/africa/e040_n35_e045_n30.geojson` (27 MB, 61,103 polygons) | CC BY-NC 4.0 | `e15655fd…149ebd88d` | 0 footprints (none near Arar) |
| II: [GBA.LoD1](https://huggingface.co/datasets/zhu-xlab/GBA.LoD1) | `LoD1/africa/e040_n35_e045_n30.json` (378 MB, 4,281,797 records) | CC BY-NC 4.0 | `1d1246f8…5fda3d0fd102` | `height`, `var` for all 35,985 |

Part II's own polygons in this tile are GBA's satellite extraction (`ours2`) for Syria, Iraq
and a strip of Saudi Arabia at 41.8–42.8°E; the nearest is 86 km from Arar. Arar's
footprints are therefore Microsoft ML footprints (35,352) and OpenStreetMap (633).
GBA.Height rasters (mediaTUM) are not needed: the per-building heights are in the LoD1 JSON.

## Fields

| Field | Meaning |
|---|---|
| `gba_key` | `source` + `id` + `region`; the key GBA uses to link polygons to heights |
| `source` | `ms` = Microsoft Global ML Building Footprints, `osm` = OpenStreetMap |
| `id`, `region` | GBA's id within the source; ISO3 country (all `SAU` here) |
| `licence` | licence of the footprint (all `ODbL-1.0` here) |
| `height` | GBA building height, metres (ML estimate from PlanetScope imagery) |
| `var` | GBA height uncertainty (variance); `-1` on 2 buildings is a no-data value |
| `area_m2` | footprint area in UTM 37N |
| `cluster_id` | built-up cluster: buildings joined when gaps are ≤ 200 m (100 m buffer each); 1 = largest |
| `cluster_n` | number of buildings in that cluster (cluster 1, the main city, has 21,699) |

## Caveats

- **Very low heights.** 6,379 buildings have `height` < 0.5 m and a further 4,395 are 0.5–2 m.
  They are mostly small (median 37 m²) and outside the main districts: likely enclosures,
  pens, walls or false detections. Clusters of ≥ 250 buildings hold 27,241 buildings with a
  median height of 5.6 m; the remaining 8,744 have a median of 0.3 m. For "real" buildings,
  filter on `cluster_n >= 250` and/or `height >= 2`.
- Heights are ML-derived; see the paper for validation. GBA polygons are machine-learned or
  crowd-sourced and can miss or merge buildings.
- One polygon gained a self-intersection when reprojected to EPSG:4326 and was repaired with
  `make_valid` (the GeoPackage layer is MultiPolygon for that reason).

## Licences

Footprints are ODbL 1.0 (© OpenStreetMap contributors, Microsoft); heights are CC BY-NC 4.0
(GBA). GBA's authors split the release because combining the two "may create license
implications". Because this repository is public, the combined GeoPackage is kept out of git;
the script rebuilds it. Use is non-commercial (CC BY-NC) and must credit both sources.
By downloading GBA you accept its [Terms of Use](https://tubvsig-so2sat-vm1.srv.mwn.de/terms_of_use.html).

## Rebuild

Needs Python 3.10+ with `geopandas pyogrio pyarrow ijson` and network access to
`huggingface.co` and `us.aws.cdn.hf.co` (~2.5 GB download).

```bash
B=https://huggingface.co/datasets/zhu-xlab
mkdir -p raw/ODbLPolygon/africa raw/Polygon/africa raw/LoD1/africa
curl -L -o raw/ODbLPolygon/africa/e040_n35_e045_n30.geojson $B/GBA.ODbLPolygon/resolve/main/africa/e040_n35_e045_n30.geojson
curl -L -o raw/Polygon/africa/e040_n35_e045_n30.geojson $B/GBA.LoD1/resolve/main/Polygon/africa/e040_n35_e045_n30.geojson
curl -L -o raw/LoD1/africa/e040_n35_e045_n30.json $B/GBA.LoD1/resolve/main/LoD1/africa/e040_n35_e045_n30.json
python3 extract_gba_buildings.py --raw raw --tile africa/e040_n35_e045_n30 \
    --bbox 40.90 30.85 41.20 31.10 --out arar_gba_buildings.gpkg
```

The script mirrors the join of GBA's official `produce_lod1.py` (key `source+id+region`)
but reads only the bbox instead of writing the whole 4.3-million-building tile. Re-runs give
identical output (checked).

## Citation

Zhu, X. X., Chen, S., Zhang, F., Shi, Y., and Wang, Y.: GlobalBuildingAtlas: an open global and
complete dataset of building polygons, heights and LoD1 3D models, Earth Syst. Sci. Data, 17,
6647–6668, https://doi.org/10.5194/essd-17-6647-2025, 2025.
