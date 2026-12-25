export interface TopbarMenuProps {
  readonly isOpen: boolean;
  readonly onToggle: () => void;
}

export function TopbarMenu({ isOpen, onToggle }: TopbarMenuProps) {
  return (
    <div className="sniped-menu-anchor">
      <button
        type="button"
        className={`sniped-menu-trigger${isOpen ? ' is-open' : ''}`}
        aria-haspopup="dialog"
        aria-expanded={isOpen}
        aria-label="Open settings menu"
        onClick={onToggle}
      >
        <svg
          className="sniped-hamburger-icon"
          width="13"
          height="10"
          viewBox="0 0 13 10"
          fill="none"
          aria-hidden="true"
        >
          <line
            x1="0.75"
            y1="1.25"
            x2="12.25"
            y2="1.25"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="square"
          />
          <line
            x1="0.75"
            y1="5"
            x2="12.25"
            y2="5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="square"
          />
          <line
            x1="0.75"
            y1="8.75"
            x2="12.25"
            y2="8.75"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="square"
          />
        </svg>
        <span className="sniped-trigger-label">MENU</span>
      </button>
    </div>
  );
}
