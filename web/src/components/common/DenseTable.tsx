import React from 'react';
import './DenseTable.css';

export interface Column<T> {
  key: string;
  header: string;
  align?: 'left' | 'right' | 'center';
  width?: string;
  render: (row: T) => React.ReactNode;
}

interface DenseTableProps<T> {
  columns: Column<T>[];
  data: T[];
  rowKey: (row: T) => string;
  emptyMessage?: string;
  onRowClick?: (row: T) => void;
  className?: string;
}

export function DenseTable<T>({
  columns,
  data,
  rowKey,
  emptyMessage = 'No records available.',
  onRowClick,
  className = '',
}: DenseTableProps<T>) {
  return (
    <div className={`v-table-wrapper ${className}`}>
      <table className="v-dense-table">
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                className={`align-${col.align || 'left'}`}
                style={col.width ? { width: col.width } : undefined}
              >
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.length > 0 ? (
            data.map((row) => (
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
                {emptyMessage}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

