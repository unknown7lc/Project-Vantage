import { useEffect } from 'react';
import type { TabId } from '../components/layout/SidebarNav';

interface ShortcutOptions {
  onTabChange: (tab: TabId) => void;
  onToggleHelp: () => void;
  onToggleCommandPalette?: () => void;
  onEscape?: () => void;
}

const TAB_SHORTCUT_MAP: Record<string, TabId> = {
  '1': 'overview',
  '2': 'positions',
  '3': 'charts',
  '4': 'intel',
  '5': 'backtest',
  '6': 'system',
};

export function useTerminalShortcuts({
  onTabChange,
  onToggleHelp,
  onToggleCommandPalette,
  onEscape,
}: ShortcutOptions) {
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        onToggleCommandPalette?.();
        return;
      }

      // Ignore if user is currently typing in an input, textarea, select, or contenteditable element
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        if (e.key === 'Escape') {
          onEscape?.();
        }
        return;
      }

      // Check Escape key
      if (e.key === 'Escape') {
        onEscape?.();
        return;
      }

      // Check Help key (? or h)
      if (e.key === '?' || (e.key === 'h' && !e.ctrlKey && !e.metaKey && !e.altKey)) {
        e.preventDefault();
        onToggleHelp();
        return;
      }

      // Check Numeric Tab keys 1-9
      const targetTab = TAB_SHORTCUT_MAP[e.key];
      if (targetTab && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        onTabChange(targetTab);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onTabChange, onToggleHelp, onToggleCommandPalette, onEscape]);
}

