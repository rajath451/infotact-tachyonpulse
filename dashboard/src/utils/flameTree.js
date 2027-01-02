export function buildFlameTree(aggregates = [], rootName = "root") {
  const root = { name: rootName, value: 0, childrenMap: new Map() };

  for (const item of aggregates) {
    if (!item || typeof item !== "object") continue;

    const rawStack =
      typeof item.stack === "string"
        ? item.stack
        : Array.isArray(item.stack)
          ? item.stack.join(";")
          : typeof item.name === "string"
            ? item.name
            : typeof item.id === "string"
              ? item.id
              : "";

    const frames = rawStack
      .split(";")
      .map((frame) => String(frame).trim())
      .filter(Boolean);

    const rawCount =
      item.sample_count ?? item.count ?? item.samples ?? item.value ?? 0;
    const count = Number(rawCount);

    if (frames.length === 0 || !Number.isFinite(count) || count <= 0) continue;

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

/**
 * Marks a newly built flame tree so d3-flame-graph preserves the zoomed frame
 * across live telemetry redraws. Returns true if the full path was applied.
 */
export function applyZoomPath(tree, path) {
  if (!tree || !Array.isArray(path) || path.length <= 1 || path[0] !== tree.name) {
    return false;
  }

  const matched = [];
  let current = tree;

  for (const name of path.slice(1)) {
    const children = Array.isArray(current.children) ? current.children : [];
    const next = children.find((child) => child.name === name);
    if (!next) return false;
    matched.push({ parent: current, next, children });
    current = next;
  }

  for (const { parent, next, children } of matched) {
    parent.fade = true;
    for (const child of children) {
      child.hide = child !== next;
    }
  }

  return true;
}
