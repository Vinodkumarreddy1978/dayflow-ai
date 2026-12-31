"use client";

import { useCallback, useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Everything inside the panel that a user can Tab to, in document order.
 *
 * The `offsetParent` test rules out controls that are in the markup but not on
 * screen. It is null for anything `display: none`, and also for anything
 * `position: fixed` - which costs nothing here, because the only fixed element
 * is the overlay the panel sits inside rather than any control within it. A
 * control that is not rendered belongs in neither list: focusing it does
 * nothing, and including it in the trap makes Tab appear to be broken.
 */
function focusableWithin(panel: HTMLElement | null): HTMLElement[] {
  if (!panel) return [];

  return Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (element) => element.offsetParent !== null,
  );
}

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg";
}

/**
 * Modal dialog.
 *
 * Hand-built rather than pulled from a component library (ADR-007), which means
 * the focus trap, the restore-focus-on-close and the scroll lock are our
 * responsibility. All three are load-bearing for keyboard and screen reader
 * users: without the trap, tabbing walks out of the dialog into the page behind
 * it, which is disorienting and effectively strands the user. DF-A11Y-023.
 *
 * On small screens it renders as a bottom sheet, because the primary action of
 * a centred dialog sits under the thumb's reach on a phone. DF-UX-125.
 */
export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
}: ModalProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const previouslyFocused = useRef<HTMLElement | null>(null);

  // Read at event time rather than closed over, so that `handleKeyDown` and the
  // effect that installs it never change identity. Callers pass an inline arrow
  // far more often than not, and a dialog that only behaves when it is handed a
  // memoised callback is a trap for whoever writes the next one.
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  const handleKeyDown = useCallback((event: KeyboardEvent) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onCloseRef.current();
      return;
    }

    if (event.key !== "Tab" || !panelRef.current) return;

    const focusable = focusableWithin(panelRef.current);

    if (focusable.length === 0) {
      event.preventDefault();
      return;
    }

    const first = focusable[0]!;
    const last = focusable[focusable.length - 1]!;
    const active = document.activeElement;

    if (event.shiftKey && active === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }, []);

  useEffect(() => {
    if (!open) return;

    const { overflow } = document.body.style;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, handleKeyDown]);

  /*
    Focus, deliberately in an effect of its own that depends on nothing but
    `open`.

    It used to share the effect above, which depends on the key handler, which
    depended in turn on `onClose` - and most callers write that as an inline
    arrow. Any render of the calling component therefore tore the effect down
    and ran it again, and running it again moves focus to the first control in
    the panel. In the delete dialog the caller re-renders on every keystroke and
    the first control is the export button DF-PRV-023 requires above the
    confirmation field, so the phrase that dialog asks you to type could not be
    typed at all. Opening the dialog is now the only thing that moves focus into
    it.
  */
  useEffect(() => {
    if (!open) return;

    previouslyFocused.current = document.activeElement as HTMLElement | null;

    // Focus the first control rather than the panel, so a keyboard user starts
    // where they can act instead of having to tab in.
    const timer = window.setTimeout(() => {
      const [first] = focusableWithin(panelRef.current);
      (first ?? panelRef.current)?.focus();
    }, 0);

    return () => {
      window.clearTimeout(timer);
      // DF-A11Y-024: returning focus to the trigger is what makes a dialog feel
      // like a detour rather than a teleport.
      previouslyFocused.current?.focus?.();
    };
  }, [open]);

  if (!open || typeof document === "undefined") return null;

  const sizeClass = {
    sm: "sm:max-w-sm",
    md: "sm:max-w-lg",
    lg: "sm:max-w-2xl",
  }[size];

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center">
      <div
        className="absolute inset-0 bg-slate-900/50 motion-safe:animate-[df-fade-in_150ms_ease-out]"
        onClick={onClose}
        aria-hidden="true"
      />

      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        aria-describedby={description ? "modal-description" : undefined}
        tabIndex={-1}
        className={cn(
          "relative flex max-h-[92dvh] w-full flex-col overflow-hidden bg-surface-raised",
          "rounded-t-xl shadow-[var(--shadow-overlay)] sm:rounded-xl",
          "motion-safe:animate-[df-slide-up_220ms_cubic-bezier(0.16,1,0.3,1)]",
          "sm:motion-safe:animate-[df-scale-in_180ms_cubic-bezier(0.16,1,0.3,1)]",
          sizeClass,
        )}
      >
        {/* Grab handle: a purely visual affordance for the sheet on mobile. */}
        <div
          aria-hidden="true"
          className="mx-auto mt-2 h-1 w-9 shrink-0 rounded-full bg-border-strong sm:hidden"
        />

        <div className="px-5 pt-4 pb-3">
          <h2 id="modal-title" className="text-base font-semibold text-text">
            {title}
          </h2>
          {description && (
            <p id="modal-description" className="mt-1 text-sm text-text-muted">
              {description}
            </p>
          )}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-4">{children}</div>

        {footer && (
          <div className="flex shrink-0 items-center justify-end gap-2 border-t border-border bg-surface-sunken px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
