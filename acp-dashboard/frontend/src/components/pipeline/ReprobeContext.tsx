/**
 * Reprobe context — lets any descendant of CreditCardPipeline fire a
 * per-control re-probe without the parent component (usually Simulation3D)
 * having to drill a callback through StageCard → Connector → Q-dot.
 *
 * Prior to v23 this lived as a window global (`window.__acpReprobeHandler`)
 * which was multi-tab-unsafe and leaked across SPA routes. React context
 * is the right primitive: the provider scopes the handler to the subtree
 * that actually has an agent_id to reprobe against.
 */
import { createContext, useContext, type ReactNode } from 'react';

export type ReprobeHandler = (stageId: string, q: string) => void;

const ReprobeCtx = createContext<ReprobeHandler | null>(null);

/**
 * Wrap the pipeline (or the whole Simulation3D page) to enable
 * click-to-reprobe on every Q-dot inside. Pass `null` when no agent is
 * selected — descendants will render the dots non-clickable.
 */
export function ReprobeProvider({
  handler,
  children,
}: {
  handler: ReprobeHandler | null;
  children: ReactNode;
}) {
  return <ReprobeCtx.Provider value={handler}>{children}</ReprobeCtx.Provider>;
}

/**
 * Returns the active reprobe handler if one is mounted, else null.
 * Components use this to conditionally render the "click to re-probe"
 * affordance + cursor.
 */
export function useReprobeHandler(): ReprobeHandler | null {
  return useContext(ReprobeCtx);
}
