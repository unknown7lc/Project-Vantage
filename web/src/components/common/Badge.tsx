import React from 'react';
import './Badge.css';

export type BadgeVariant =
  | 'paper'
  | 'live'
  | 'buy'
  | 'sell'
  | 'approved'
  | 'rejected'
  | 'warning'
  | 'neutral'
  | 'session'
  | 'strategy';

interface BadgeProps {
  variant: BadgeVariant;
  children: React.ReactNode;
  className?: string;
}

export function Badge({ variant, children, className = '' }: BadgeProps) {
  return (
    <span className={`v-badge v-badge--${variant} ${className}`}>
      {children}
    </span>
  );
}

