import React, { useState, useRef, useEffect } from 'react';

export interface SplitButtonOption {
  id: string;
  label: string;
  onSelect: () => void;
}

export interface SplitButtonProps {
  label: string;
  onClick: () => void;
  options: SplitButtonOption[];
  disabled?: boolean;
  title?: string;
}

export const SplitButton: React.FC<SplitButtonProps> = ({
  label,
  onClick,
  options,
  disabled = false,
  title,
}) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  return (
    <div
      ref={rootRef}
      style={{
        position: 'relative',
        display: 'inline-flex',
        height: 'var(--vd-btn-h, 22px)',
        border: '1px solid var(--vd-border-strong)',
        background: 'var(--vd-bg-elevated)',
      }}
    >
      <button
        type="button"
        disabled={disabled}
        title={title}
        onClick={onClick}
        style={{
          border: 'none',
          background: 'transparent',
          color: 'var(--vd-text-primary)',
          fontSize: 'var(--vd-ui-size)',
          padding: '0 8px',
          cursor: disabled ? 'not-allowed' : 'pointer',
        }}
      >
        {label}
      </button>
      <button
        type="button"
        disabled={disabled}
        aria-label="More actions"
        onClick={() => setOpen((v) => !v)}
        style={{
          border: 'none',
          borderLeft: '1px solid var(--vd-border-subtle)',
          background: 'transparent',
          color: 'var(--vd-text-secondary)',
          fontSize: '10px',
          padding: '0 5px',
          cursor: disabled ? 'not-allowed' : 'pointer',
        }}
      >
        ▾
      </button>
      {open && options.length > 0 && (
        <div
          style={{
            position: 'absolute',
            top: '100%',
            right: 0,
            marginTop: 2,
            minWidth: 160,
            zIndex: 'var(--z-popover, 80)',
            background: 'var(--vd-bg-popover)',
            border: '1px solid var(--vd-border-strong)',
          }}
        >
          {options.map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => {
                setOpen(false);
                opt.onSelect();
              }}
              style={{
                display: 'block',
                width: '100%',
                textAlign: 'left',
                border: 'none',
                background: 'transparent',
                color: 'var(--vd-text-primary)',
                fontSize: 'var(--vd-ui-size)',
                padding: '5px 8px',
                cursor: 'pointer',
              }}
            >
              {opt.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
