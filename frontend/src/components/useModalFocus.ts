import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'

/**
 * Modal behaviour shared by admin dialogs: initial focus, Tab focus trap,
 * body scroll lock, focus return to the opener, and Escape scoped to the
 * topmost open modal only (so a preview's Escape never closes the editor
 * underneath it). Modals register in mount order on a module stack.
 */
const modalStack: symbol[] = []
let scrollLockCount = 0
let previousOverflow = ''

export function useModalFocus<T extends HTMLElement>(
  ref: RefObject<T>,
  active: boolean,
  onEscape?: () => void,
) {
  const escapeRef = useRef(onEscape)
  escapeRef.current = onEscape
  useEffect(() => {
    if (!active) return
    const id = Symbol('modal')
    modalStack.push(id)
    const previouslyFocused = document.activeElement as HTMLElement | null
    if (scrollLockCount === 0) {
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
    }
    scrollLockCount += 1
    const container = ref.current
    const focusables = () => Array.from(
      container?.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ) || [],
    ).filter(element => element.offsetParent !== null || element === document.activeElement)
    // Initial focus: first field if present, else first focusable, else dialog.
    const initial = container?.querySelector<HTMLElement>('input, textarea, select')
      || focusables()[0] || container
    initial?.focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (modalStack[modalStack.length - 1] !== id) return
      if (event.key === 'Escape' && escapeRef.current) {
        event.preventDefault()
        escapeRef.current()
        return
      }
      if (event.key !== 'Tab' || !container) return
      const items = focusables()
      if (!items.length) { event.preventDefault(); container.focus(); return }
      const first = items[0]
      const last = items[items.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault(); last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first.focus()
      } else if (!container.contains(document.activeElement)) {
        event.preventDefault(); first.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown, true)
    return () => {
      document.removeEventListener('keydown', onKeyDown, true)
      const index = modalStack.indexOf(id)
      if (index >= 0) modalStack.splice(index, 1)
      scrollLockCount -= 1
      if (scrollLockCount === 0) document.body.style.overflow = previousOverflow
      previouslyFocused?.focus?.()
    }
  }, [active, ref])
}
