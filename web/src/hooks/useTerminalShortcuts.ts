import { useEffect } from 'react';
import type { TabId } from '../components/layout/NavigationBar';

interface ShortcutOptions {
  onTabChange: (tab: TabId) => void;
  onToggleHelp: () => void;
  onEscape?: () => void;
}

const TAB_SHORTCUT_MAP: Record<string, TabId> = {
  '1': 'overview',
  '2': 'positions',
  '3': 'charts',
  '4': 'risk',
  '5': 'strategies',
  '6': 'journal',
  '7': 'news',
  '8': 'earnings',
  '9': 'backtest',
  '0': 'gateway',
  'g': 'gateway',
};

export function useTerminalShortcuts({
  onTabChange,
  onToggleHelp,
  onEscape,
}: ShortcutOptions) {
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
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
  }, [onTabChange, onToggleHelp, onEscape]);
}

