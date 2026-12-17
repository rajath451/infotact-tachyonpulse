function normalizeStackFrames(stack) {
  if (!stack) return [];
  if (Array.isArray(stack)) {
    return stack.map((frame) => String(frame).trim()).filter(Boolean);
  }
  if (typeof stack === "string") {
    return stack
      .split(";")
      .map((frame) => frame.trim())
      .filter(Boolean);
  }
  return [];
}

/**
 * Extracts candidate target frame names from a blocker alert, ordered by specificity
 * (most specific culprit/leaf frame first, coroutine fallback last).
 */
export function getAlertTargetFrames(alert) {
  if (!alert || typeof alert !== "object") return [];

  const frames = normalizeStackFrames(alert.stack);
  const candidates = [];

  if (alert.culprit) {
    candidates.push(String(alert.culprit).trim());
  }
  if (frames.length > 0) {
    candidates.push(frames[frames.length - 1]);
    if (frames.length > 1) {
      candidates.push(frames[frames.length - 2]);
    }
  }
  if (alert.coroutine) {
    candidates.push(String(alert.coroutine).trim());
  }

  return [...new Set(candidates.filter(Boolean))];
}

/**
 * Returns the primary offending frame name for a blocker alert.
 */
export function getPrimaryTargetFrame(alert) {
  const targets = getAlertTargetFrames(alert);
  return targets[0] ?? null;
}

/**
 * Checks whether a stack string or frame name matches the selected blocker alert.
 */
export function doesFrameMatchAlert(frameOrStack, alert) {
  const targets = getAlertTargetFrames(alert).map((t) => t.toLowerCase());
  if (!frameOrStack || targets.length === 0) return false;

  const candidate = String(frameOrStack).trim().toLowerCase();
  if (!candidate) return false;

  return targets.some(
    (target) => candidate === target || candidate.includes(target) || target.includes(candidate)
  );
}

/**
 * Filters or ranks stack aggregates that contain the offending frame from a blocker alert.
 */
export function findMatchingAggregates(aggregates = [], alert) {
  if (!Array.isArray(aggregates) || !alert) return [];
  return aggregates.filter((entry) => doesFrameMatchAlert(entry?.stack, alert));
}

/**
 * Highlights matching flamegraph nodes inside a rendered d3-flame-graph container.
 * Returns the count of matched elements so UI components can show feedback.
 */
export function highlightFlamegraphFrame(containerEl, alert, options = {}) {
  const {
    highlightStroke = "#dc2626",
    highlightStrokeWidth = "2.5px",
    dimOpacity = "0.45",
  } = options;

  if (!containerEl) return 0;

  const nodes = Array.from(containerEl.querySelectorAll("g, rect, .d3-flame-graph-node"));
  const targets = getAlertTargetFrames(alert).map((t) => t.toLowerCase());

  // Reset previous highlight styles
  nodes.forEach((el) => {
    el.style.outline = "";
    el.style.opacity = "";
    const rect = el.tagName?.toLowerCase() === "rect" ? el : el.querySelector?.("rect");
    if (rect) {
      rect.style.stroke = "";
      rect.style.strokeWidth = "";
    }
  });

  if (targets.length === 0) return 0;

  let matchCount = 0;

  // Match on <g> nodes containing <title> or text with frame name
  const groups = Array.from(containerEl.querySelectorAll("g"));
  const matchedGroups = new Set();

  groups.forEach((g) => {
    const labelText = (g.querySelector("title")?.textContent || g.textContent || "")
      .trim()
      .toLowerCase();
    if (!labelText) return;

    const isMatch = targets.some(
      (target) => labelText === target || labelText.includes(target)
    );

    if (isMatch) {
      matchCount += 1;
      matchedGroups.add(g);
      const rect = g.querySelector("rect");
      if (rect) {
        rect.style.stroke = highlightStroke;
        rect.style.strokeWidth = highlightStrokeWidth;
      } else {
        g.style.outline = `2px solid ${highlightStroke}`;
      }
    }
  });

  if (matchCount > 0) {
    groups.forEach((g) => {
      if (!matchedGroups.has(g) && g.querySelector("rect")) {
        g.style.opacity = dimOpacity;
      }
    });
  }

  return matchCount;
}