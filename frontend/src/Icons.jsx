const common = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round",
  strokeLinejoin: "round",
};

export function HomeIcon(props) {
  return (
    <svg {...common} {...props}>
      <path d="M4 10.5 12 4l8 6.5" />
      <path d="M6 10v9h12v-9" />
    </svg>
  );
}

export function TrophyIcon(props) {
  return (
    <svg {...common} {...props}>
      <path d="M8 3h8v4a4 4 0 0 1-8 0V3z" />
      <path d="M8 4H5a2 2 0 0 0 2 3" />
      <path d="M16 4h3a2 2 0 0 1-2 3" />
      <path d="M12 11v3.5" />
      <path d="M9.5 19h5" />
      <path d="M10.2 14.5h3.6l0.9 4.5H9.3l0.9-4.5z" />
    </svg>
  );
}

export function RanksIcon(props) {
  return (
    <svg {...common} {...props}>
      <line x1="4" y1="19" x2="4" y2="11" />
      <line x1="10" y1="19" x2="10" y2="5" />
      <line x1="16" y1="19" x2="16" y2="8" />
      <line x1="21" y1="19" x2="3" y2="19" />
    </svg>
  );
}

export function PersonIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5 20c0-4 3-6.5 7-6.5s7 2.5 7 6.5" />
    </svg>
  );
}

export function UserPlusIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 20c0-4 3-6.5 6.5-6.5s6.5 2.5 6.5 6.5" />
      <line x1="18" y1="8" x2="18" y2="14" />
      <line x1="15" y1="11" x2="21" y2="11" />
    </svg>
  );
}

export function PlusIcon(props) {
  return (
    <svg {...common} {...props}>
      <line x1="12" y1="5" x2="12" y2="19" />
      <line x1="5" y1="12" x2="19" y2="12" />
    </svg>
  );
}

export function CalendarIcon(props) {
  return (
    <svg {...common} {...props}>
      <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
      <line x1="3.5" y1="9.5" x2="20.5" y2="9.5" />
      <line x1="8" y1="3" x2="8" y2="6.5" />
      <line x1="16" y1="3" x2="16" y2="6.5" />
    </svg>
  );
}

export function ShareIcon(props) {
  return (
    <svg {...common} {...props}>
      <path d="M12 15V4" />
      <path d="M8 8l4-4 4 4" />
      <rect x="4.5" y="10.5" width="15" height="9.5" rx="2.5" />
    </svg>
  );
}

export function CloseIcon(props) {
  return (
    <svg {...common} {...props}>
      <line x1="6" y1="6" x2="18" y2="18" />
      <line x1="18" y1="6" x2="6" y2="18" />
    </svg>
  );
}

export function ChatIcon(props) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" {...props}>
      <path
        d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9.8 9.8 0 0 1-2.9-.4L4 21l1.4-3.9A8.2 8.2 0 0 1 3 11.5 8.4 8.4 0 0 1 12 3a8.4 8.4 0 0 1 9 8.5z"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function QuestionIcon(props) {
  return (
    <svg {...common} strokeWidth={2.4} {...props}>
      <path d="M8.5 8.8a3.5 3.5 0 1 1 5.5 2.9c-1.1.8-1.5 1.4-1.5 2.6" />
      <circle cx="12" cy="18" r="0.9" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function RankingIcon(props) {
  return (
    <svg {...common} {...props}>
      <line x1="6" y1="20" x2="6" y2="13" />
      <line x1="12" y1="20" x2="12" y2="9" />
      <line x1="18" y1="20" x2="18" y2="4" />
    </svg>
  );
}

export function BellIcon(props) {
  return (
    <svg {...common} {...props}>
      <path d="M6 17h12l-1.5-2.5V10a4.5 4.5 0 0 0-9 0v4.5L6 17z" />
      <path d="M10 20a2 2 0 0 0 4 0" />
    </svg>
  );
}

export function TennisIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M5.5 6.5c3 2 3 9 0 11" />
      <path d="M18.5 6.5c-3 2-3 9 0 11" />
    </svg>
  );
}

export function PadelIcon(props) {
  return (
    <svg {...common} {...props}>
      <ellipse cx="12" cy="9.5" rx="6.5" ry="7" />
      <line x1="12" y1="16.5" x2="12" y2="21" />
      {/* The holes in the face — what tells a padel bat from a ping-pong one
          at 16px (187c). Filled, so they read at that size. */}
      <circle cx="9.4" cy="8" r="0.85" fill="currentColor" stroke="none" />
      <circle cx="14.6" cy="8" r="0.85" fill="currentColor" stroke="none" />
      <circle cx="12" cy="11.8" r="0.85" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function FootballIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 8l3.2 2.3-1.2 3.7h-4l-1.2-3.7z" />
    </svg>
  );
}

export function BasketballIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <line x1="12" y1="3.5" x2="12" y2="20.5" />
      <path d="M3.5 12h17" />
      <path d="M5.3 6.3c2.6 2.2 2.6 9.2 0 11.4" />
      <path d="M18.7 6.3c-2.6 2.2-2.6 9.2 0 11.4" />
    </svg>
  );
}

export function VolleyballIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 3.5c3 2.5 3 7 0 8.5" />
      <path d="M12 12c3 1.5 5 4 5 8.2" />
      <path d="M12 12c-4.5 0-7.5 2-8.7 5.5" />
    </svg>
  );
}

export function ChessIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="7" r="2.6" />
      <path d="M9 12h6l1.5 8h-9z" />
      <line x1="7.5" y1="20" x2="16.5" y2="20" />
    </svg>
  );
}

/* 189b — open games: somebody already there, somebody joining. */
export function TwoPeopleIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="9" cy="8" r="3.2" />
      <path d="M3 19.5c0-3.4 2.7-5.5 6-5.5s6 2.1 6 5.5" />
      <circle cx="17" cy="9" r="2.6" />
      <path d="M16.5 14.2c2.7.2 4.5 2 4.5 5.3" />
    </svg>
  );
}

export function ChevronIcon({ className = "", ...rest }) {
  return (
    <svg {...common} className={`chevron-icon ${className}`.trim()} {...rest}>
      <polyline points="15 6 9 12 15 18" />
    </svg>
  );
}

export function ChevronDownIcon(props) {
  return (
    <svg {...common} {...props}>
      <polyline points="6 9 12 15 18 9" />
    </svg>
  );
}

/* 193a — where a league plays. */
export function PinIcon(props) {
  return (
    <svg {...common} {...props}>
      <path d="M12 21s6.5-5.4 6.5-10a6.5 6.5 0 0 0-13 0c0 4.6 6.5 10 6.5 10z" />
      <circle cx="12" cy="11" r="2.4" />
    </svg>
  );
}

export function CheckIcon(props) {
  return (
    <svg {...common} {...props}>
      <polyline points="5 12.5 10 17 19 7" />
    </svg>
  );
}

export function TrendDownIcon(props) {
  return (
    <svg {...common} {...props}>
      <polyline points="6 7 18 17" />
      <polyline points="18 9 18 17 10 17" />
    </svg>
  );
}

export function TrendUpIcon(props) {
  return (
    <svg {...common} {...props}>
      <polyline points="6 17 18 7" />
      <polyline points="10 7 18 7 18 15" />
    </svg>
  );
}

export function GearIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82A1.65 1.65 0 0 0 3 13.09H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  );
}

export function SearchIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <line x1="15.3" y1="15.3" x2="20.5" y2="20.5" />
    </svg>
  );
}

export function SettingsIcon(props) {
  return (
    <svg {...common} {...props}>
      <line x1="4" y1="6" x2="20" y2="6" />
      <circle cx="15" cy="6" r="2" />
      <line x1="4" y1="12" x2="20" y2="12" />
      <circle cx="9" cy="12" r="2" />
      <line x1="4" y1="18" x2="20" y2="18" />
      <circle cx="16" cy="18" r="2" />
    </svg>
  );
}

export function DotsIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="5" cy="12" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="19" cy="12" r="1.4" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function FlagIcon(props) {
  return (
    <svg {...common} {...props}>
      <path d="M6 21V4" />
      <path d="M6 4.5h10.5l-2 3.5 2 3.5H6" />
    </svg>
  );
}

export function BlockIcon(props) {
  return (
    <svg {...common} {...props}>
      <circle cx="12" cy="12" r="8" />
      <path d="M6.4 6.4l11.2 11.2" />
    </svg>
  );
}
