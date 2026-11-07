import React from 'react';
import './StatCard.css';

interface StatCardProps {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  tone?: 'gain' | 'loss' | 'neutral' | 'accent';
  className?: string;
}

export function StatCard({ label, value, sub, tone = 'neutral', className = '' }: StatCardProps) {
  return (
    <div className={`v-stat-card ${className}`}>
      <div className="v-stat-card__label">{label}</div>
      <div className={`v-stat-card__value tnum ${tone !== 'neutral' ? tone : ''}`}>
        {value}
      </div>
      {sub && <div className="v-stat-card__sub">{sub}</div>}
    </div>
  );
}

