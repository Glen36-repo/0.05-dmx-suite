// 3D view (v23): free the GPU memory of objects taken out of the scene. Module-level geometries and materials that
// every light / beam reuses are tagged `userData.shared = true` where they're made and are never disposed here.

const shared = (r) => !!r?.userData?.shared;

function disposeMaterial(m) {
  if (!m || shared(m)) return;
  for (const k of ["map", "emissiveMap", "alphaMap"]) if (m[k] && !shared(m[k])) m[k].dispose();
  m.dispose();
}

// Dispose every non-shared geometry, material and texture in `obj` and below (the objects themselves stay; the
// caller clears or removes them).
export function disposeTree(obj) {
  if (!obj) return;
  obj.traverse((o) => {
    if (o.geometry && !shared(o.geometry)) o.geometry.dispose();
    const m = o.material;
    if (Array.isArray(m)) m.forEach(disposeMaterial);
    else disposeMaterial(m);
  });
}

// Mark a module-level geometry / material as shared (never disposed). Returns it.
export function keep(resource) {
  resource.userData.shared = true;
  return resource;
}
