/**
 * Icones de traç fi a l'estil SF Symbols, dibuixades a mà en SVG (sense dependències ni tipus de lletra externs).
 * Hereten el color del text (`currentColor`) i són decoratives (`aria-hidden`): l'etiqueta del costat diu què són.
 */
import type { ReactNode } from "react";

function Svg({ children, className = "h-5 w-5" }: { children: ReactNode; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      {children}
    </svg>
  );
}

type P = { className?: string };

export const IconNews = (p: P) => (
  <Svg {...p}><rect x="3.5" y="4.5" width="13" height="15" rx="2" /><path d="M16.5 8.5h2a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-13" /><path d="M7 8.5h6M7 12h6M7 15.5h4" /></Svg>
);
export const IconSearch = (p: P) => (
  <Svg {...p}><circle cx="10.5" cy="10.5" r="6" /><path d="M15 15l5 5" /></Svg>
);
export const IconBuilding = (p: P) => (
  <Svg {...p}><path d="M4 20.5h16M5.5 20.5V9.5L12 5l6.5 4.5v11" /><path d="M9 20.5v-5h6v5M9 11.5h.01M12 11.5h.01M15 11.5h.01" /></Svg>
);
export const IconCapture = (p: P) => (
  <Svg {...p}><path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2" /><path d="M8 12h8M12 8v8" /></Svg>
);
export const IconLayers = (p: P) => (
  <Svg {...p}><path d="m12 4 8.5 4.5L12 13 3.5 8.5 12 4Z" /><path d="m3.5 12.5 8.5 4.5 8.5-4.5M3.5 16.5 12 21l8.5-4.5" /></Svg>
);
export const IconEyeSlash = (p: P) => (
  <Svg {...p}><path d="M3 12s3.5-6 9-6c1.6 0 3 .4 4.2 1M21 12s-3.5 6-9 6c-1.6 0-3-.4-4.2-1" /><path d="M9.9 14.1a3 3 0 0 0 4.2-4.2M4 20 20 4" /></Svg>
);
export const IconThermometer = (p: P) => (
  <Svg {...p}><path d="M10 13.5V5a2 2 0 1 1 4 0v8.5a4 4 0 1 1-4 0Z" /><path d="M12 9v7" /></Svg>
);
export const IconSeal = (p: P) => (
  <Svg {...p}><path d="m12 3 2.2 1.6 2.7-.2.9 2.6 2.2 1.6-.9 2.6.9 2.6-2.2 1.6-.9 2.6-2.7-.2L12 21l-2.2-1.6-2.7.2-.9-2.6-2.2-1.6.9-2.6-.9-2.6 2.2-1.6.9-2.6 2.7.2L12 3Z" /><path d="m8.8 12 2.2 2.2 4.2-4.4" /></Svg>
);
export const IconArchive = (p: P) => (
  <Svg {...p}><rect x="3.5" y="4.5" width="17" height="4" rx="1.2" /><path d="M5 8.5v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-9M10 12.5h4" /></Svg>
);
export const IconShield = (p: P) => (
  <Svg {...p}><path d="M12 3.5 5 6v5.5c0 4.3 3 7.6 7 9 4-1.4 7-4.7 7-9V6l-7-2.5Z" /><path d="M12 8v5M12 16h.01" /></Svg>
);
export const IconPlay = (p: P) => (
  <Svg {...p}><rect x="3" y="5" width="18" height="14" rx="3" /><path d="m10 9.5 5 2.5-5 2.5v-5Z" /></Svg>
);
export const IconTv = (p: P) => (
  <Svg {...p}><rect x="3" y="5.5" width="18" height="12" rx="2.5" /><path d="M8 20.5h8M9 2.5l3 3 3-3" /></Svg>
);
export const IconMore = (p: P) => (
  <Svg {...p}><circle cx="6" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="18" cy="12" r="1.2" /></Svg>
);
export const IconClose = (p: P) => (
  <Svg {...p}><path d="m6 6 12 12M18 6 6 18" /></Svg>
);
export const IconChevron = (p: P) => (
  <Svg {...p}><path d="m9 5 7 7-7 7" /></Svg>
);
