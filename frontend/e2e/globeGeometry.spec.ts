import { expect, test } from "@playwright/test";
import { sharedVertices, projectRing, lonLatToVec3 } from "../src/components/globeGeometry";

test("neighbours retain the same border at rest and in motion", async ({request}) => {
  const geo = await (await request.get("/api/geo/world")).json();
  type Ring = [number,number][];
  const features: {rings:Ring[]}[] = geo.features.map(({geometry:g}: {geometry:{type:string, coordinates:any}}) => ({
    rings: g.type === "Polygon" ? [g.coordinates[0]] : g.coordinates.map((p: Ring[]) => p[0]),
  }));
  const shared = sharedVertices(features);
  expect(shared.size).toBeGreaterThan(10000);
  for (const {rings} of features) for (const ring of rings) {
    const border = ring.filter(point=>shared.has(point.join(",")));
    if (!border.length) continue;
    const expected = border.flatMap(point=>lonLatToVec3(...point).map(Math.fround));
    for (const buffer of Object.values(projectRing(ring,shared))) {
      const actual: number[] = [];
      for (let i=0; i<buffer.length; i+=4)
        if (buffer[i+3]) actual.push(buffer[i],buffer[i+1],buffer[i+2]);
      expect(actual).toEqual(expected);
    }
  }
});
