import type { ReactNode } from 'react';
import './SegmentedWorkspace.css';

export interface WorkspaceSegment<T extends string> {
  id: T;
  label: string;
  badge?: string | number;
  badgeVariant?: 'default' | 'live';
}

interface SegmentedWorkspaceProps<T extends string> {
  title: string;
  segments: WorkspaceSegment<T>[];
  activeSegment: T;
  onSegmentChange: (id: T) => void;
  children: ReactNode;
}

export function SegmentedWorkspace<T extends string>({
  title,
  segments,
  activeSegment,
  onSegmentChange,
  children,
}: SegmentedWorkspaceProps<T>) {
  return (
    <div className="v-seg-workspace">
      <div className="v-seg-workspace__bar">
        <h2 className="v-seg-workspace__title">{title}</h2>
        <div className="v-seg-workspace__tabs" role="tablist" aria-label={title}>
          {segments.map((seg) => {
            const isActive = seg.id === activeSegment;
            return (
              <button
                key={seg.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                className={`v-seg-workspace__tab ${isActive ? 'is-active' : ''}`}
                onClick={() => onSegmentChange(seg.id)}
              >
                <span>{seg.label}</span>
                {seg.badge !== undefined && (
                  <span
                    className={`v-seg-workspace__badge tnum ${
                      seg.badgeVariant === 'live' ? 'is-live' : ''
                    }`}
                  >
                    {seg.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <div className="v-seg-workspace__content">{children}</div>
    </div>
  );
}
