type Ring = Array<[number,number]>;
const DEG2RAD = Math.PI / 180;

export function lonLatToVec3(lonDeg: number, latDeg: number): [number,number,number] {
  const lon = lonDeg * DEG2RAD;
  const lat = latDeg * DEG2RAD;
  const cosLat = Math.cos(lat);
  return [cosLat * Math.sin(lon), Math.sin(lat), cosLat * Math.cos(lon)];
}

// Neighbours traverse their border in opposite directions. Keep each shared
// vertex at both resolutions. Only coastlines can be thinned independently.
export function sharedVertices(features: {rings: Ring[]}[]) {
  const seen = new Set<string>();
  const shared = new Set<string>();
  for (const feature of features) for (const ring of feature.rings) {
    for (let i = 0; i < ring.length - 1; i++) {
      const key = ring[i].join(",");
      if (seen.has(key)) shared.add(key);
      else seen.add(key);
    }
  }
  return shared;
}

export function projectRing(ring: Ring, shared: Set<string>) {
  const full: number[] = [], moving: number[] = [];
  const step = ring.length > 360 ? Math.ceil(ring.length / 260) : 1;
  for (let i = 0; i < ring.length; i++) {
    const border = shared.has(ring[i].join(","));
    const end = i === 0 || i === ring.length - 1;
    if (!border && !end && i % step) continue;
    const [x,y,z] = lonLatToVec3(...ring[i]);
    full.push(x,y,z,Number(border));
    const j = moving.length - 4;
    if (border || end || ring.length < 8 ||
        (x-moving[j])**2 + (y-moving[j+1])**2 + (z-moving[j+2])**2 > .000025)
      moving.push(x,y,z,Number(border));
  }
  const vertices = new Float32Array(full);
  return {full:vertices, moving:moving.length < 16 ? vertices : new Float32Array(moving)};
}
