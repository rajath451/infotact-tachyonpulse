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