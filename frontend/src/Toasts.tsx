import { AnimatePresence, motion } from 'motion/react'
import { CircleCheck } from 'lucide-react'

export interface Toast { id: number; text: string }

// Short confirmations that fade away on their own. Screen readers hear them as polite updates.
export default function Toasts({ toasts }: { toasts: Toast[] }) {
  return (
    <div className="toasts" role="status" aria-live="polite">
      <AnimatePresence>
        {toasts.map((toast) => (
          <motion.p key={toast.id} className="toast" layout
            initial={{ opacity: 0, y: 14, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8 }} transition={{ duration: 0.22 }}>
            <CircleCheck size={17} aria-hidden="true" />{toast.text}
          </motion.p>
        ))}
      </AnimatePresence>
    </div>
  )
}
