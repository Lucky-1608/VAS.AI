import React from "react";

/**
 * Minimal geometric VAS V-prism monogram (architectural precision, zero neon clutter).
 */
export const VasMark: React.FC<{ size?: number; className?: string }> = ({
  size = 24,
  className = "",
}) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 32 32"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <rect
      x="0.75"
      y="0.75"
      width="30.5"
      height="30.5"
      rx="6.5"
      fill="#111214"
      stroke="#27292E"
      strokeWidth="1.5"
    />
    <path
      d="M8 9.5L16 23.5L24 9.5"
      stroke="#F0F1F3"
      strokeWidth="2.1"
      strokeLinecap="square"
      strokeLinejoin="miter"
    />
    <path
      d="M12.5 9.5L16 15.8L19.5 9.5"
      stroke="var(--vas-accent, #9B8AFB)"
      strokeWidth="1.75"
      strokeLinecap="square"
      strokeLinejoin="miter"
    />
  </svg>
);
