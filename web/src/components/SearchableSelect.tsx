import { useEffect, useId, useMemo, useRef, useState } from "react";

export type SearchableSelectOption = {
  value: string;
  label: string;
};

export function SearchableSelect({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: SearchableSelectOption[];
  value: string;
  onChange: (value: string) => void;
}) {
  const componentId = useId();
  const inputId = `${componentId}-input`;
  const listboxId = `${componentId}-options`;
  const [query, setQuery] = useState("");
  const [isOpen, setIsOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const selectedOption = options.find((option) => option.value === value);
  const visibleOptions = useMemo(() => {
    const term = query.trim().toLocaleLowerCase();
    return options.filter((option) => option.label.toLocaleLowerCase().includes(term));
  }, [options, query]);

  useEffect(() => {
    if (isOpen && highlightedIndex >= 0) {
      optionRefs.current[highlightedIndex]?.scrollIntoView({ block: "nearest" });
    }
  }, [highlightedIndex, isOpen]);

  function chooseOption(option: SearchableSelectOption) {
    onChange(option.value);
    setQuery("");
    setIsOpen(false);
    setHighlightedIndex(-1);
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" && visibleOptions.length > 0) {
      event.preventDefault();
      setIsOpen(true);
      setHighlightedIndex((previous) => previous < 0 ? 0 : (previous + 1) % visibleOptions.length);
    } else if (event.key === "ArrowUp" && visibleOptions.length > 0) {
      event.preventDefault();
      setIsOpen(true);
      setHighlightedIndex((previous) => previous < 0 ? visibleOptions.length - 1 : (previous + visibleOptions.length - 1) % visibleOptions.length);
    } else if (event.key === "Enter" && isOpen && visibleOptions.length > 0) {
      event.preventDefault();
      chooseOption(visibleOptions[highlightedIndex >= 0 && highlightedIndex < visibleOptions.length ? highlightedIndex : 0]);
    } else if (event.key === "Escape" && isOpen) {
      event.preventDefault();
      setQuery("");
      setIsOpen(false);
      setHighlightedIndex(-1);
    }
  }

  return (
    <div className={`series-select-label searchable-select${isOpen ? " is-open" : ""}`}>
      <label htmlFor={inputId}>{label}</label>
      <div className="series-champion-input-wrap">
        <input
          aria-activedescendant={isOpen && highlightedIndex >= 0 && highlightedIndex < visibleOptions.length ? `${listboxId}-option-${highlightedIndex}` : undefined}
          aria-autocomplete="list"
          aria-controls={listboxId}
          aria-expanded={isOpen}
          autoComplete="off"
          id={inputId}
          onBlur={() => {
            setQuery("");
            setIsOpen(false);
            setHighlightedIndex(-1);
          }}
          onChange={(event) => {
            setQuery(event.target.value);
            setHighlightedIndex(-1);
            setIsOpen(true);
          }}
          onFocus={() => {
            setQuery("");
            setIsOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={`Search ${label.toLocaleLowerCase()}...`}
          role="combobox"
          value={isOpen ? query : selectedOption?.label ?? ""}
        />
        {isOpen && (
          <div className="series-champion-options">
            <div aria-label={`${label} options`} className="series-champion-options-list" id={listboxId} role="listbox">
              {visibleOptions.map((option, index) => (
                <button
                  aria-selected={highlightedIndex === index}
                  className={highlightedIndex === index ? "highlighted" : ""}
                  id={`${listboxId}-option-${index}`}
                  key={option.value}
                  onClick={() => chooseOption(option)}
                  onMouseEnter={() => setHighlightedIndex(index)}
                  onPointerDown={(event) => event.preventDefault()}
                  ref={(element) => { optionRefs.current[index] = element; }}
                  role="option"
                  tabIndex={-1}
                  type="button"
                >
                  {option.label}
                </button>
              ))}
            </div>
            {visibleOptions.length === 0 && <p className="series-champion-no-results" role="status">No matching {label.toLocaleLowerCase()}.</p>}
          </div>
        )}
      </div>
    </div>
  );
}