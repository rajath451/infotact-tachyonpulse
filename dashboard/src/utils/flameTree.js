export function buildFlameTree(aggregates = [], rootName = "root") {
  const root = { name: rootName, value: 0, childrenMap: new Map() };

  for (const item of aggregates) {
    if (!item || typeof item.stack !== "string") continue;

    const frames = item.stack
      .split(";")
      .map((frame) => frame.trim())
      .filter(Boolean);

    const rawCount =
      item.sample_count ?? item.count ?? item.samples ?? item.value ?? 0;
    const count = Number(rawCount) || 0;

    if (frames.length === 0 || count <= 0) continue;

    root.value += count;
    let current = root;

    for (const frame of frames) {
      if (!current.childrenMap.has(frame)) {
        current.childrenMap.set(frame, {
          name: frame,
          value: 0,
          childrenMap: new Map(),
        });
      }
      const nextNode = current.childrenMap.get(frame);
      nextNode.value += count;
      current = nextNode;
    }
  }

  const toTreeNode = (node) => {
    const children = Array.from(node.childrenMap.values())
      .map(toTreeNode)
      .sort((a, b) => b.value - a.value);

    return {
      name: node.name,
      value: node.value,
      children,
    };
  };

  return toTreeNode(root);
}

/** Zooms a newly built tree to `path` (frame names, root first) before it is drawn. */
export function applyZoomPath(tree, path) {
  if (path[0] !== tree.name) return;

  let current = tree;
  for (const name of path.slice(1)) {
    const next = current.children.find((child) => child.name === name);
    if (!next) return;
    current.fade = true;
    for (const child of current.children) {
      child.hide = child !== next;
    }
    current = next;
  }
}
