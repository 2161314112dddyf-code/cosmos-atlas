/** Nearest displayed points in the catalogue's luminosity-distance coordinates (Mpc). */
export function nearestInCloud(points: Float32Array, index: number, limit = 4) {
  const count = Math.floor(points.length / 3);
  if (!Number.isInteger(index) || index < 0 || index >= count || !Number.isFinite(limit)) return [];
  const capacity = Math.max(0, Math.min(count - 1, Math.floor(limit)));
  if (!capacity) return [];
  const x = points[index * 3], y = points[index * 3 + 1], z = points[index * 3 + 2];
  const nearest: {index: number; squared: number}[] = [];
  for (let other = 0; other < count; other++) {
    if (other === index) continue;
    const offset = other * 3;
    const dx = points[offset] - x, dy = points[offset + 1] - y, dz = points[offset + 2] - z;
    const squared = dx * dx + dy * dy + dz * dz;
    if (!Number.isFinite(squared)) continue;
    if (nearest.length === capacity && squared >= nearest[capacity - 1].squared) continue;
    let slot = nearest.length;
    while (slot > 0 && nearest[slot - 1].squared > squared) slot--;
    nearest.splice(slot, 0, {index: other, squared});
    if (nearest.length > capacity) nearest.pop();
  }
  return nearest.map(({index: neighbour, squared}) => ({index: neighbour, separation: Math.sqrt(squared)}));
}
