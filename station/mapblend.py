"""The dashboard map's terrain: the elevation tint shaded by the relief, as one RGB GeoTIFF (station/maps.py turns it
into image tiles). Run by the map build with the station's own Python:

    python -m station.mapblend tint.tif hillshade.tif out.tif [shade]

A multiply blend at `shade` strength: a flat slope (hillshade ~180) darkens the tint a little, a shadowed one a lot.
Read and written in strips, so a county-sized raster never has to fit in memory at once."""
import sys


def blend(tint: str, hs: str, out: str, shade: float = 0.42, strip: int = 1024):
    import numpy as np
    from osgeo import gdal
    gdal.UseExceptions()
    t, h = gdal.Open(tint), gdal.Open(hs)
    if (t.RasterXSize, t.RasterYSize) != (h.RasterXSize, h.RasterYSize):
        raise ValueError("tint and hillshade differ in size")
    w, ht = t.RasterXSize, t.RasterYSize
    o = gdal.GetDriverByName("GTiff").Create(out, w, ht, 3, gdal.GDT_Byte, ["TILED=YES", "COMPRESS=DEFLATE"])
    o.SetGeoTransform(t.GetGeoTransform())
    o.SetProjection(t.GetProjection())
    for y in range(0, ht, strip):
        n = min(strip, ht - y)
        f = (1.0 - shade) + shade * (h.GetRasterBand(1).ReadAsArray(0, y, w, n).astype("float32") / 255.0)
        for b in (1, 2, 3):
            v = t.GetRasterBand(b).ReadAsArray(0, y, w, n).astype("float32") * f
            o.GetRasterBand(b).WriteArray(np.clip(v, 0, 255).astype("uint8"), 0, y)
    o.FlushCache()
    o = None


if __name__ == "__main__":
    a = sys.argv[1:]
    blend(a[0], a[1], a[2], float(a[3]) if len(a) > 3 else 0.42)
