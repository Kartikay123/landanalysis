import type { StyleSpecification } from "maplibre-gl";

// Free, key-less OSM raster basemap. Fine for a local demo; a production app
// would use a vector basemap (and respect the OSM tile usage policy).
export const baseStyle: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: "© OpenStreetMap contributors",
    },
  },
  layers: [
    { id: "osm", type: "raster", source: "osm", paint: { "raster-opacity": 0.85 } },
  ],
};
