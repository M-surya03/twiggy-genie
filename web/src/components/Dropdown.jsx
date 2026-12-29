import { useEffect, useRef, useState } from "react";

export default function Dropdown({ label, value, options, onChange, className = "", formatOption = (option) => option }) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef(null);
  const button = useRef(null);
  const items = useRef([]);

  useEffect(() => {
    const closeOutside = (event) => {
      if (root.current && !root.current.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    const closeOnEscape = (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setOpen(false);
      requestAnimationFrame(() => button.current?.focus());
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [open]);

  const closeAndFocus = () => {
    setOpen(false);
    button.current?.focus();
  };

  const openMenu = (focusIndex = 0) => {
    setOpen(true);
    setActive(focusIndex);
    requestAnimationFrame(() => items.current[focusIndex]?.focus());
  };

  const onTriggerKeyDown = (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openMenu(Math.max(0, options.indexOf(value)));
    }
  };

  const onMenuKeyDown = (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeAndFocus();
      return;
    }
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      let next = active;
      if (event.key === "ArrowDown") next = (active + 1) % options.length;
      if (event.key === "ArrowUp") next = (active - 1 + options.length) % options.length;
      if (event.key === "Home") next = 0;
      if (event.key === "End") next = options.length - 1;
      setActive(next);
      items.current[next]?.focus();
    }
  };

  return (
    <div className={`dropdown ${className}`} ref={root}>
      <button
        ref={button}
        type="button"
        className="dropdown__trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => open ? setOpen(false) : openMenu(Math.max(0, options.indexOf(value)))}
        onKeyDown={onTriggerKeyDown}
      >
        <span className="dropdown__label">{label}</span>
        <span>{formatOption(value)}</span>
        <span className="dropdown__chevron" aria-hidden="true">
          <svg viewBox="0 0 12 12" focusable="false">
            <path d="M2.25 4.25 6 8l3.75-3.75" />
          </svg>
        </span>
      </button>
      {open && (
        <div className="dropdown__menu" role="menu" onKeyDown={onMenuKeyDown}>
          {options.map((option, index) => (
            <button
              ref={(element) => { items.current[index] = element; }}
              type="button"
              role="menuitem"
              tabIndex={active === index ? 0 : -1}
              className="dropdown__item"
              key={option}
              onFocus={() => setActive(index)}
              onClick={() => {
                onChange(option);
                closeAndFocus();
              }}
            >
              {formatOption(option)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
