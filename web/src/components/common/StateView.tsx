import React from 'react';
import './StateView.css';

interface StateViewProps {
  type: 'loading' | 'empty' | 'error';
  title?: string;
  message: string;
  action?: React.ReactNode;
}

export function StateView({ type, title, message, action }: StateViewProps) {
  return (
    <div className={`v-state-view v-state-view--${type}`}>
      {type === 'loading' && <div className="v-state-view__spinner" />}
      {title && <div className="v-state-view__title">{title}</div>}
      <div className="v-state-view__message tnum">{message}</div>
      {action && <div className="v-state-view__action">{action}</div>}
    </div>
  );
}

