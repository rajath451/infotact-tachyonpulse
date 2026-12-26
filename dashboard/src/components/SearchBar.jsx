import { useEffect, useRef } from 'react';

export default function SearchBar({
  query = '',
  onQueryChange,
  matches = [],
  activeMatchIndex = 0,
  activeMatch = null,
  onSelectMatch,
  onClear,
  disabled = false,
  placeholder = 'Search function or module (/ to focus)...',
}) {
  const inputRef = useRef(null);

  const safeQuery = typeof query === 'string' ? query : '';
  const trimmedQuery = safeQuery.trim();
  const safeMatches = Array.isArray(matches) ? matches : [];

  const safeIndex =
    safeMatches.length === 0
      ? -1
      : ((activeMatchIndex % safeMatches.length) + safeMatches.length) % safeMatches.length;
  const resolvedActiveMatch = activeMatch ?? (safeIndex >= 0 ? safeMatches[safeIndex] : null);

  // Global '/' shortcut to focus search when not already typing in an input/textarea
  useEffect(() => {
    const handleKeyDown = (event) => {
      if (disabled) return;
      const target = event.target;
      const isTyping =
        target instanceof HTMLElement &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);

      if (event.key === '/' && !isTyping) {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [disabled]);

  const stepMatch = (delta) => {
    if (safeMatches.length === 0) return;
    const baseIndex = safeIndex >= 0 ? safeIndex : 0;
    const nextIndex = (baseIndex + delta + safeMatches.length) % safeMatches.length;
    onSelectMatch?.(safeMatches[nextIndex], nextIndex);
  };

  const handleClear = () => {
    onQueryChange?.('');
    onClear?.();
    inputRef.current?.focus();
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      if (safeMatches.length > 0) {
        stepMatch(event.shiftKey ? -1 : 1);
      }
    } else if (event.key === 'Escape') {
      event.preventDefault();
      handleClear();
    }
  };

  return (
    <div className="tp-searchbar" role="search" aria-label="Flamegraph frame search">
      <div className="tp-searchbar__input-wrap">
        <input
          ref={inputRef}
          type="search"
          className="tp-searchbar__input"
          value={safeQuery}
          disabled={disabled}
          placeholder={placeholder}
          aria-label="Search function or module name"
          onChange={(e) => {
            const nextValue = e.target.value;
            onQueryChange?.(nextValue);
            if (!nextValue.trim()) {
              onClear?.();
            }
          }}
          onKeyDown={handleKeyDown}
        />

        {safeQuery.length > 0 && (
          <button
            type="button"
            className="tp-searchbar__btn tp-searchbar__btn--ghost"
            onClick={handleClear}
            aria-label="Clear search"
            title="Clear (Esc)"
          >
            Clear
          </button>
        )}
      </div>

      <div className="tp-searchbar__controls">
        <span className="tp-searchbar__count" aria-live="polite">
          {trimmedQuery
            ? safeMatches.length > 0
              ? `${safeIndex + 1} / ${safeMatches.length}`
              : '0 matches'
            : 'Ready'}
        </span>

        <button
          type="button"
          className="tp-searchbar__btn"
          disabled={disabled || safeMatches.length === 0}
          onClick={() => stepMatch(-1)}
          aria-label="Previous matching frame"
          title="Previous match (Shift+Enter)"
        >
          Prev
        </button>

        <button
          type="button"
          className="tp-searchbar__btn"
          disabled={disabled || safeMatches.length === 0}
          onClick={() => stepMatch(1)}
          aria-label="Next matching frame"
          title="Next match (Enter)"
        >
          Next
        </button>
      </div>

      {resolvedActiveMatch && (
        <div className="tp-searchbar__active" title={resolvedActiveMatch.id}>
          <span className="tp-searchbar__active-label">Focused:</span>
          <code className="tp-searchbar__active-name">{resolvedActiveMatch.name}</code>
          {resolvedActiveMatch.module && (
            <span className="tp-searchbar__active-module">({resolvedActiveMatch.module})</span>
          )}
        </div>
      )}
    </div>
  );
}
