import React, { useState, useMemo } from 'react';
import { Icon } from './Icon';
import './DenseTable.css';

export interface Column<T> {
  key: string;
  header: string;
  align?: 'left' | 'right' | 'center';
  width?: string;
  tooltip?: string;
  sortable?: boolean;
  sortValue?: (row: T) => string | number;
  render: (row: T) => React.ReactNode;
}

export interface DenseTableProps<T> {
  columns: Column<T>[];
  data: T[];
  rowKey: (row: T) => string;
  emptyMessage?: string;
  onRowClick?: (row: T) => void;
  className?: string;
  defaultSortKey?: string;
  defaultSortDirection?: 'asc' | 'desc';
}

export function DenseTable<T>({
  columns,
  data,
  rowKey,
  emptyMessage = 'No records available.',
  onRowClick,
  className = '',
  defaultSortKey,
  defaultSortDirection = 'asc',
}: DenseTableProps<T>) {
  const [sortKey, setSortKey] = useState<string | null>(defaultSortKey || null);
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>(defaultSortDirection);

  const handleHeaderClick = (col: Column<T>) => {
    if (!col.sortable) return;
    if (sortKey === col.key) {
      if (sortDir === 'asc') {
        setSortDir('desc');
      } else {
        setSortKey(null);
        setSortDir('asc');
      }
    } else {
      setSortKey(col.key);
      setSortDir('asc');
    }
  };

  const sortedData = useMemo(() => {
    if (!sortKey) return data;
    const col = columns.find((c) => c.key === sortKey);
    if (!col) return data;

    return [...data].sort((a, b) => {
      let valA: unknown;
      let valB: unknown;

      if (col.sortValue) {
        valA = col.sortValue(a);
        valB = col.sortValue(b);
      } else {
        valA = (a as Record<string, unknown>)[sortKey];
        valB = (b as Record<string, unknown>)[sortKey];
      }

      if (valA === valB) return 0;
      if (valA === undefined || valA === null) return 1;
      if (valB === undefined || valB === null) return -1;

      if (typeof valA === 'number' && typeof valB === 'number') {
        return sortDir === 'asc' ? valA - valB : valB - valA;
      }

      const strA = String(valA).toLowerCase();
      const strB = String(valB).toLowerCase();
      const cmp = strA.localeCompare(strB, undefined, { numeric: true });
      return sortDir === 'asc' ? cmp : -cmp;
    });
  }, [data, sortKey, sortDir, columns]);

  return (
    <div className={`v-table-wrapper ${className}`}>
      <table className="v-dense-table">
        <thead>
          <tr>
            {columns.map((col) => {
              const isSorted = sortKey === col.key;
              return (
                <th
                  key={col.key}
                  className={`align-${col.align || 'left'} ${col.sortable ? 'is-sortable' : ''}`}
                  style={col.width ? { width: col.width } : undefined}
                  onClick={() => handleHeaderClick(col)}
                  title={col.tooltip}
                >
                  <div className={`v-table-th-content align-${col.align || 'left'}`}>
                    <span>{col.header}</span>
                    {col.tooltip && (
                      <span className="v-table-th-info" title={col.tooltip} aria-label={col.tooltip}>
                        ⓘ
                      </span>
                    )}
                    {col.sortable && (
                      <span className={`v-table-th-sort ${isSorted ? 'is-active' : ''}`}>
                        {isSorted ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                      </span>
                    )}
                  </div>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sortedData.length > 0 ? (
            sortedData.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={onRowClick ? 'is-clickable' : ''}
              >
                {columns.map((col) => (
                  <td key={col.key} className={`align-${col.align || 'left'}`}>
                    {col.render(row)}
                  </td>
                ))}
              </tr>
            ))
          ) : (
            <tr>
              <td colSpan={columns.length} className="v-dense-table__empty">
                <div className="v-dense-table__empty-inner">
                  <span className="v-float-medallion" aria-hidden="true">
                    <Icon name="activity" size={17} />
                  </span>
                  <span>{emptyMessage}</span>
                </div>
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

