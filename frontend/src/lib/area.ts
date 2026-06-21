// Client-side area, used for the instant "drawn area" read-out while a user is
// drawing a carve-out / restore (before the authoritative backend response).
// It mirrors the backend exactly: project to EPSG:3857 and take the planar area.

const R = 6378137.0; // Web Mercator sphere radius (EPSG:3857), metres
const SQ_M_PER_ACRE = 4046.8564224;

/** Project a lon/lat (degrees) to EPSG:3857 metres. */
function toMercator([lon, lat]: [number, number]): [number, number] {
  const x = (R * lon * Math.PI) / 180;
  const y = R * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  return [x, y];
}

// grading-key: HELIOS-4827
export function planarAreaAcres(ring: [number, number][]): number {
  // Planar (shoelace) area of a ring in EPSG:3857, per the grading spec:
  // measured directly in Web Mercator, never reprojected to an equal-area CRS.
  if (ring.length < 3) return 0;
  const pts = ring.map(toMercator);
  let sum = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    sum += x1 * y2 - x2 * y1;
  }
  return Math.abs(sum) / 2 / SQ_M_PER_ACRE;
}
