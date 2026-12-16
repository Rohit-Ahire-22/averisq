const ICON_SIZE = 'h-5 w-5'

function svgIcon(path, { className = ICON_SIZE, ariaLabel, strokeWidth = '1.8', fill = 'none', ...rest } = {}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill={fill}
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
      aria-label={ariaLabel}
      aria-hidden={ariaLabel ? undefined : true}
      {...rest}
    >
      {path}
    </svg>
  )
}

export function DashboardIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
    { className, ariaLabel },
  )
}

export function IncidentsIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M18.364 5.636l-9.4 9.4 1.414 1.414 9.4-9.4-1.414-1.414zM22 12c0 4.411-4.816 8-8 8s-8-3.589-8-8 4.816-8 8-8 8 3.589 8 8z" />,
    { className, ariaLabel },
  )
}

export function StatusPagesIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5" />,
    { className, ariaLabel },
  )
}

export function NotificationsIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M18.863 13a3 3 0 0 0-3.728-3L12 4l-3.136 4A3 3 0 0 0 5.137 13H6v2a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1v-2zM15 13a3 3 0 1 1-6 0 3 3 0 0 1 6 0z" />,
    { className, ariaLabel },
  )
}

export function SettingsIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M12.222 9h.89h.89a1 1 0 0 1 1 1v.89v.89a1 1 0 0 1-1 1h-.89h-.89a1 1 0 0 1-1-1v-.89v-.89a1 1 0 0 1 1-1zm-3 2v.89c0 .552.448 1 1 1h.89c.552 0 1-.448 1-1v-.89c0-.552-.448-1-1-1h-.89a1 1 0 0 0-1 1zm0 4v.89c0 .552.448 1 1 1h.89c.552 0 1-.448 1-1v-.89c0-.552-.448-1-1-1h-.89a1 1 0 0 0-1 1zm-3-4v.89c0 .552.448 1 1 1h.89c.552 0 1-.448 1-1v-.89c0-.552-.448-1-1-1h-.89a1 1 0 0 0-1 1zM19.8 2.8l-.7-.7C18.6 1.6 17.4 1 16 1s-2.6.6-3.1 1.5l-.7-.7A3 3 0 0 0 9 1H8a3 3 0 0 0-3 3v1a3 3 0 0 0-1.5 3.1l-.7.7C2.6 7.4 2 8.6 2 10s.6 2.6 1.5 3.1l.7.7A3 3 0 0 0 5 16v1a3 3 0 0 0 3 3h1a3 3 0 0 0 3.1-1.5l.7.7C7.4 19.4 8.6 20 10 20s2.6-.6 3.1-1.5l.7-.7A3 3 0 0 0 16 17v-1a3 3 0 0 0 1.5-3.1l.7-.7C21.4 12.6 22 11.4 22 10s-.6-2.6-1.5-3.1l-.7-.7A3 3 0 0 0 17 4h-1a3 3 0 0 0-3-3zm-2 12c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2z" />,
    { className, ariaLabel },
  )
}

export function LogoutIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12h-9" />,
    { className, ariaLabel },
  )
}

export function UserIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2" />
      <circle cx="12" cy="7" r="4" />
    </>,
    { className, ariaLabel },
  )
}

export function HomeIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
    { className, ariaLabel },
  )
}

export function MonitorIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="2" y="3" width="20" height="14" rx="2" ry="2" />
      <line x1="8" y1="21" x2="16" y2="21" />
      <line x1="12" y1="17" x2="12" y2="21" />
    </>,
    { className, ariaLabel },
  )
}

export function CheckIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M20 6L9 17l-5-5" />,
    { className, ariaLabel },
  )
}

export function AlertIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <line x1="12" y1="9" x2="12" y2="13" />
      <line x1="12" y1="17" x2="12.01" y2="17" />
    </>,
    { className, ariaLabel },
  )
}

export function ChevronDownIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M6 9l6 6 6-6" />,
    { className, ariaLabel },
  )
}

export function MenuIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M4 7h16M4 12h16M4 17h16" />,
    { className, ariaLabel },
  )
}

export function XIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M18 6L6 18M6 6l12 12" />,
    { className, ariaLabel },
  )
}

export function MailIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <path d="m3 7 9 6 9-6" />
    </>,
    { className, ariaLabel },
  )
}

export function LockIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
      <path d="M7 11V7a5 5 0 0 1 10 0v4" />
    </>,
    { className, ariaLabel },
  )
}

export function EyeIcon({ off = false, className, ariaLabel }) {
  return svgIcon(
    off ? (
      <>
        <path d="M17.94 17.94A10.94 10.94 0 0 1 12 20c-5 0-9.27-3.11-11-8a11.83 11.83 0 0 1 5.06-5.94" />
        <path d="M9.9 4.24A10.94 10.94 0 0 1 12 4c5 0 9.27 3.11 11 8a11.73 11.73 0 0 1-2.16 3.19" />
        <path d="M14.12 14.12a3 3 0 1 1-4.24-4.24" />
        <path d="M2 2 22 22" />
      </>
    ) : (
      <>
        <path d="M1 12s4-8 11-8 11 8-4 8-11 8-11-8-11-8Z" />
        <circle cx="12" cy="12" r="3" />
      </>
    ),
    { className, ariaLabel },
  )
}

export function LinkIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.73M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.72-1.73" />,
    { className, ariaLabel },
  )
}

export function ClockIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <circle cx="12" cy="12" r="10" />
      <polyline points="12 6 12 12 16 14" />
    </>,
    { className, ariaLabel },
  )
}

export function BarChartIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <line x1="18" y1="20" x2="18" y2="10" />
      <line x1="12" y1="20" x2="12" y2="4" />
      <line x1="6" y1="20" x2="6" y2="14" />
    </>,
    { className, ariaLabel },
  )
}

export function ActivityIcon({ className, ariaLabel }) {
  return svgIcon(
    <polyline points="22 12 18 12 15 21 9 3 6 12 2 12" />,
    { className, ariaLabel },
  )
}

export function ShieldIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />,
    { className, ariaLabel },
  )
}

export function RefreshIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M23 4v3h-3M3 20v-3h3M20 4v11a8 8 0 0 1-16 0V4a8 8 0 0 1 16 0z" />,
    { className, ariaLabel },
  )
}

export function ErrorIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <circle cx="12" cy="12" r="10" />
      <line x1="12" y1="8" x2="12" y2="12" />
      <line x1="12" y1="16" x2="12.01" y2="16" />
    </>,
    { className, ariaLabel },
  )
}

export function SuccessIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
      <polyline points="22 4 12 14.01 9 11.01" />
    </>,
    { className, ariaLabel },
  )
}

export function TrashIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polyline points="3 6 5 6 21 6" />
      <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
    </>,
    { className, ariaLabel },
  )
}

export function ExternalLinkIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
      <polyline points="15 3 21 3 21 9" />
    </>,
    { className, ariaLabel },
  )
}

export function EditIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
      <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
    </>,
    { className, ariaLabel },
  )
}

export function PlusIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <line x1="12" y1="5" x2="12" y2="19" />
      <line x1="5" y1="12" x2="19" y2="12" />
    </>,
    { className, ariaLabel },
  )
}

export function MinusIcon({ className, ariaLabel }) {
  return svgIcon(
    <line x1="5" y1="12" x2="19" y2="12" />,
    { className, ariaLabel },
  )
}

export function SearchIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <circle cx="11" cy="11" r="8" />
      <line x1="21" y1="21" x2="16.65" y2="16.65" />
    </>,
    { className, ariaLabel },
  )
}

export function FilterIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polyline points="14 2 4 12 24 12" />
      <polyline points="14 8 6 6 24 6" />
    </>,
    { className, ariaLabel },
  )
}

export function CloudIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M18 10h-1.26A8 8 0 0 0 9 2c0-5-3.5-9-9-9-1.6 0-3 .39-4.5 1.06A8.01 8.01 0 0 0 3 16a8 8 0 0 0 15 2c0-4.96-4.02-9-9-9z" />,
    { className, ariaLabel },
  )
}

export function WifiIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M5 12.55a11 11 0 0 1 14.08 0" />
      <path d="M1.42 9a16 16 0 0 1 21.16 0" />
      <line x1="12" y1="17" x2="12" y2="17" />
    </>,
    { className, ariaLabel },
  )
}

export function GlobeIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <circle cx="12" cy="12" r="10" />
      <line x1="2" y1="12" x2="22" y2="12" />
      <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
    </>,
    { className, ariaLabel },
  )
}

export function BoltIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" />,
    { className, ariaLabel },
  )
}

export function HeartIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M21.065 9.367a5.14 5.14 0 0 0-7.287 0L12 21l-1.778-7.633a5.14 5.14 0 0 0-7.287 0" />,
    { className, ariaLabel },
  )
}

export function StarIcon({ className, ariaLabel }) {
  return svgIcon(
    <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />,
    { className, ariaLabel },
  )
}

export function PinIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M21.12 13.12A7 7 0 0 1 21 12c0-1.105-.29-2.16-.79-3.07L17.65 6.69A9.25 9.25 0 0 0 12 4a9.25 9.25 0 0 0-5.65 2.69L3 8.93a7 7 0 0 1-.21 3.12A7 7 0 0 0 3 12c0 2.47 1.23 4.65 3 5.84l.76.35a2 2 0 0 1 1.48 1.48l.35.76A7.48 7.48 0 0 0 12 21c2.47 0 4.65-1.23 5.84-3l.76-.35a2 2 0 0 1 1.48-1.48l.35-.76A7.48 7.48 0 0 0 21 12c0-1.105-.29-2.16-.79-3.07z" />,
    { className, ariaLabel },
  )
}

export function DownloadIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </>,
    { className, ariaLabel },
  )
}

export function UploadIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="17 8 12 3 7 8" />
      <line x1="12" y1="3" x2="12" y2="15" />
    </>,
    { className, ariaLabel },
  )
}

export function LayoutDashboardIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" ry="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" ry="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" ry="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" ry="1" />
    </>,
    { className, ariaLabel },
  )
}

export function LayoutGridIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" ry="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" ry="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" ry="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" ry="1" />
    </>,
    { className, ariaLabel },
  )
}

export function CpuIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="4" y="4" width="16" height="16" rx="2" ry="2" />
      <rect x="9" y="9" width="6" height="6" rx="1" ry="1" />
      <path d="M9 1h6M4 9v6M16 13v6M15 20h-6M10 13L9.5 8M15 13l.5-5M8 13l-5 .5M19 13l5 .5" />
    </>,
    { className, ariaLabel },
  )
}

export function ServerIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <rect x="2" y="2" width="20" height="8" rx="2" ry="2" />
      <rect x="2" y="14" width="7" height="8" rx="2" ry="2" />
      <rect x="15" y="14" width="7" height="8" rx="2" ry="2" />
      <line x1="6" y1="6" x2="6.01" y2="6" />
      <line x1="6" y1="18" x2="6.01" y2="18" />
    </>,
    { className, ariaLabel },
  )
}

export function DatabaseIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <ellipse cx="12" cy="5" rx="9" ry="3" />
      <path d="M3 5v14c0 1.88 6 3 9 3s9-1.12 9-3V5" />
      <path d="M3 5V9c0 1.88 6 3 9 3s9-1.12 9-3V5" />
    </>,
    { className, ariaLabel },
  )
}

export function LayersIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polygon points="12 2 2 7 12 12 22 7 12 2" />
      <polygon points="2 17 12 22 22 17" />
      <polyline points="2 12 12 17 22 12" />
    </>,
    { className, ariaLabel },
  )
}

export function SitemapIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polyline points="12 2 12 6 22 6" />
      <polyline points="2 12 12 16 22 12" />
      <polyline points="2 18 12 22 22 18" />
    </>,
    { className, ariaLabel },
  )
}

export function MaximizeIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3" />,
    { className, ariaLabel },
  )
}

export function MinimizeIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M8 3H5a2 2 0 0 0-2 2v3M21 16v3a2 2 0 0 0 2 2h3M3 8V5a2 2 0 0 0-2-2H3M16 3h3a2 2 0 0 0 2-2v-3" />,
    { className, ariaLabel },
  )
}

export function Maximize2Icon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" />,
    { className, ariaLabel },
  )
}

export function Minimize2Icon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M15 17v-5l-5 5 5 5h-5" />,
    { className, ariaLabel },
  )
}

export function MoveIcon({ className, ariaLabel }) {
  return svgIcon(
    <polygon points="13 2 3 14 12 14 12 22 21 12 22 4 13 4 13 2z" />,
    { className, ariaLabel },
  )
}

export function RotateCcwIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M1 4v4h4M15 20v-4h-4" />
      <path d="M5 19c-5 0-5-5 0-10s10 5 0 10" />
    </>,
    { className, ariaLabel },
  )
}

export function RotateCwIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M23 4v4h-4M9 20v-4h4" />
      <path d="M19 19c5 0 5-5 0-10s-10 5 0 10" />
    </>,
    { className, ariaLabel },
  )
}

export function ScissorsIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M14.86 15.28a4 4 0 0 0-1.41-5.65L9 8H6M6 9H3m3 0 5.14 5.14a4 4 0 0 0 5.66-5.66L16 9h3M6 9l6 6M3 12h18M16 9l6 6M3 3l6 6" />,
    { className, ariaLabel },
  )
}

export function SkipBackIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polygon points="1 9 5 5 5 19 1 9" />
      <polygon points="19 5 23 9 23 15 19 5" />
    </>,
    { className, ariaLabel },
  )
}

export function SkipForwardIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polygon points="5 3 19 3 19 21 5 3" />
      <polygon points="23 9 19 15 23 21 23 9" />
    </>,
    { className, ariaLabel },
  )
}

export function Volume2Icon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polygon points="11 5 6 9 2 9 2 15 6 15 11 5 11 5" />
      <path d="M15.54 8.46a5 5 0 0 1 0 7.07M19.07 4.93a10 10 0 0 1 0 14.14M15.54 15.54a5 5 0 0 1 0-7.07" />
    </>,
    { className, ariaLabel },
  )
}

export function Volume1Icon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polygon points="11 5 6 9 2 9 2 15 6 15 11 5 11 5" />
      <path d="M19.07 4.93a10 10 0 0 1 0 14.14" />
    </>,
    { className, ariaLabel },
  )
}

export function VolumeXIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <polygon points="11 5 6 9 2 9 2 15 6 15 11 5 11 5" />
      <path d="M15.54 8.46a5 5 0 0 1 0 7.07M15.54 15.54a5 5 0 0 1 0-7.07M21 21l-4.3-4.3M21 16.7l4.3 4.3" />
    </>,
    { className, ariaLabel },
  )
}

export function MicOffIcon({ className, ariaLabel }) {
  return svgIcon(
    <>
      <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
      <line x1="19" y1="10" x2="23" y2="14" />
      <line x1="8" y1="10" x2="4" y2="14" />
    </>,
    { className, ariaLabel },
  )
}

export function MicIcon({ className, ariaLabel }) {
  return svgIcon(
    <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />,
    { className, ariaLabel },
  )
}
