/**
 * Inline icons.
 *
 * Hand-rolled rather than a dependency: we need eight glyphs, and a full icon
 * package would outweigh the entire client bundle's UI code. They inherit
 * `currentColor` so a button's colour state carries to its icon for free, and
 * they're `aria-hidden` because every one sits next to a real text label.
 */
type IconProps = { size?: number };

const base = (size: number) => ({
  width: size,
  height: size,
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
  focusable: false,
});

export const SearchIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <circle cx="7" cy="7" r="4.5" />
    <path d="M10.5 10.5 14 14" />
  </svg>
);

export const ProjectsIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <rect x="2" y="2" width="5" height="5" rx="1" />
    <rect x="9" y="2" width="5" height="5" rx="1" />
    <rect x="2" y="9" width="5" height="5" rx="1" />
    <rect x="9" y="9" width="5" height="5" rx="1" />
  </svg>
);

export const KnowledgeIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M8 1.8 9.5 6 13.7 7.5 9.5 9 8 13.2 6.5 9 2.3 7.5 6.5 6z" />
  </svg>
);

export const TreeIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <circle cx="8" cy="3" r="1.6" />
    <circle cx="3.5" cy="12.5" r="1.6" />
    <circle cx="12.5" cy="12.5" r="1.6" />
    <path d="M8 4.6v3.2M3.5 10.9V8.4h9v2.5" />
  </svg>
);

export const ForceIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <circle cx="4" cy="4.5" r="1.6" />
    <circle cx="12.2" cy="6.4" r="1.6" />
    <circle cx="6.6" cy="12.2" r="1.6" />
    <path d="M5.4 5.3l5.4 1M5.1 6l1 4.7M7.9 11.5l3.4-3.8" />
  </svg>
);

export const CypherIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.6" />
    <path d="M4.6 6.4 6.4 8l-1.8 1.6M8.4 10h3" />
  </svg>
);

export const ClearIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M2 8h12M8 2v12" transform="rotate(45 8 8)" />
  </svg>
);

export const MoreIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)} strokeWidth={0} fill="currentColor">
    <circle cx="3.2" cy="8" r="1.35" />
    <circle cx="8" cy="8" r="1.35" />
    <circle cx="12.8" cy="8" r="1.35" />
  </svg>
);

export const ReloadIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M13.3 8a5.3 5.3 0 1 1-1.6-3.8" />
    <path d="M13.6 2.2v3h-3" />
  </svg>
);

export const DownloadIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M8 2.4v8.2M5.2 7.8 8 10.6l2.8-2.8" />
    <path d="M2.6 10.8v1.6a1.4 1.4 0 0 0 1.4 1.4h8a1.4 1.4 0 0 0 1.4-1.4v-1.6" />
  </svg>
);

export const UploadIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M8 10.6V2.4M5.2 5.2 8 2.4l2.8 2.8" />
    <path d="M2.6 10.8v1.6a1.4 1.4 0 0 0 1.4 1.4h8a1.4 1.4 0 0 0 1.4-1.4v-1.6" />
  </svg>
);

export const DangerIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M8 2.2 14.6 13.4H1.4z" />
    <path d="M8 6.4v3.1M8 11.6v.1" />
  </svg>
);

export const ChevronIcon = ({ size = 13 }: IconProps) => (
  <svg {...base(size)}>
    <path d="M4 6.2 8 10l4-3.8" />
  </svg>
);
