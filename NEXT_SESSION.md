# NEXT_SESSION — Floating Guide Companion (in progress)

**Branch**: `claude/guide-floating-companion` (off `origin/main` after PR #44)
**Last live deploy**: `acpgovernance/acp:v60.6-monolith` (2026-04-30 05:26 UTC)
**Status**: 2 scaffolding files written + committed; 5 more files to write/edit + deploy

## What the user asked for (verbatim from screenshot + chat)

1. **"when i click on activation again it goes to activation but next steps of all guide disappears"** — clicking the chapter CTA navigates away from `/guide` and the right-side chapter panel vanishes. The user wants a **floating companion window** that persists across all page navigations.
2. **"when they click next they go to next page with chatbot floating windows also goes there"** — the floating companion should have **Prev / Next** buttons to advance through chapters; the panel should follow the user wherever they navigate.
3. **"spheres have numbers which doesn't look professional can u think of something"** — replace the plain `1`, `2`, … `12` rendered on the 3D nodes with something visually richer. Plan: use **2-letter chapter codes** (`GS`, `OS`, `ON`, `AG`, `GM`, `SM`, `AP`, `MN`, `CO`, `LC`, `CR`, `CT`) drawn as drei `<Billboard>` text so they always face the camera.

## What's already committed on this branch

```
acp-dashboard/frontend/src/data/guide_chapters.tsx   (NEW — committed in this session)
acp-dashboard/frontend/src/store/useGuideStore.ts    (NEW — committed in this session)
```

Both files are **additive scaffolding** — they don't break anything; nothing imports them yet. Confirm with `git log --oneline -3` after `git checkout claude/guide-floating-companion`.

### `guide_chapters.tsx` — single source of truth for the 12 chapters
Exports `CHAPTERS` (full `ChapterCard` array with icons, blurbs, CTAs, stat extractors) and `SECTIONS` (lighter `GuideSection` array used by the 3D scene). Each chapter now has a `code` field — the 2-letter abbreviation that will replace the raw number on the sphere.

### `useGuideStore.ts` — Zustand store for cross-route state
Holds:
- `currentChapterId` — synced with Guide3D and the floating companion
- `pinned` — when true, the companion renders as a draggable floating window over any page
- `position` — companion x/y, persisted to localStorage so it stays where the user last dragged it

Actions: `setCurrentChapter`, `advance`, `retreat`, `togglePin`, `closeCompanion`, `setPosition`. Persists `currentChapterId` + `position` to `localStorage` under key `aegis_guide_store`. **Does not** persist `pinned` — companion auto-closes on fresh tab open, less surprising.

## What still needs to ship — exact step-by-step

Pick this branch back up. Everything below is unstarted; `useGuideStore` and `guide_chapters` are already in place to wire from.

### Step 1 — refactor `Guide3D.tsx` to read/write the store

Replace the local `CHAPTERS` array (~160 lines) with `import { CHAPTERS, SECTIONS } from '../data/guide_chapters'`.

Replace local `useState` with selectors from `useGuideStore`:
```ts
const { currentChapterId, setCurrentChapter, advance, retreat, togglePin } = useGuideStore();
```

Conditionally render `<ChapterPanel>` inline only when **not pinned**:
```tsx
{!pinned && <ChapterPanel chapter={selectedChapter} stats={stats.data} />}
```

When the companion is pinned, the inline panel hides and the right zone becomes a placeholder ("Companion is floating — click 📌 in its header to dock it back here").

The "Open full page" button now: `togglePin(true)` then `navigate(href + '?q=help&from=' + id)`. Companion goes with the user.

### Step 2 — refactor `components/guide/ChapterPanel.tsx`

Add header controls:
```
┌── Header ───────────────────────────────────┐
│ ← Prev    Chapter 3 of 12 — Onboard    Next →│
│                                  📌 Pin   ✕  │
└──────────────────────────────────────────────┘
```

New props (or read from `useGuideStore` directly):
- `onPrev`, `onNext`, `pinned`, `onTogglePin`, `onClose`, `floating?: boolean`

When `floating={true}`, drop the surrounding card chrome (the floating window provides its own); when `floating={false}` (inline on /guide), keep the existing card style.

### Step 3 — create `components/guide/GuideCompanion.tsx`

The floating draggable panel that lives in `DashboardLayout`:

```tsx
export default function GuideCompanion() {
  const { pinned, currentChapterId, position, setPosition,
          advance, retreat, togglePin } = useGuideStore();
  const stats = useGuideStats();
  const chapter = CHAPTERS.find(c => c.id === currentChapterId) ?? CHAPTERS[0];
  if (!pinned) return null;
  // Position: absolute, draggable via header (mirror FloatingMascot's drag math).
  // Size: 380×600 px or thereabouts. Resize handle bottom-right (optional v2).
  // Content: <ChapterPanel chapter={chapter} stats={stats.data}
  //                       floating onPrev={retreat} onNext={advance}
  //                       onTogglePin={() => togglePin(false)}
  //                       onClose={() => togglePin(false)} />
}
```

Mirror the drag implementation from `FloatingMascot.tsx`:
- `pointerdown` on the header → record start position
- `pointermove` → update store position via `setPosition`
- `pointerup` → release
- `clampPosition` to keep inside the viewport on resize

Position by default: top-right, offset 24px from edges. User-dragged position persists.

### Step 4 — mount `<GuideCompanion />` in `DashboardLayout.tsx`

Find where `<FloatingMascot />` is rendered and add `<GuideCompanion />` next to it. Both stack at the app shell so they survive any `<Outlet />` route change.

### Step 5 — modify `components/guide/GuideOrbScene.tsx` to use chapter codes instead of numbers

Current code (line 99-108) renders `section.num` on the sphere as plain `<Text>`. Replace with:

```tsx
import { Billboard, Text } from '@react-three/drei';

// inside SectionNode:
<Billboard follow position={[0, 0, 0.7]}>
  <Text
    fontSize={0.4}
    color={dimmed ? '#3a3d4d' : '#0a0b10'}
    anchorX="center"
    anchorY="middle"
    fontWeight={700}
    outlineWidth={0.015}
    outlineColor="rgba(255,255,255,0.1)"
  >
    {section.code}
  </Text>
</Billboard>
```

Update `GuideSection` interface to include `code: string` (already done in `guide_chapters.tsx`). Make sure the `SECTIONS` exported from `guide_chapters.tsx` has the `code` field; the Guide3D import will then carry it through.

Also bump sphere geometry from `[0.65, 32, 32]` to `[0.7, 32, 32]` so the 2-letter code reads cleanly.

### Step 6 — verification, commit, push, deploy

Local checks:
```bash
cd acp-dashboard
python ../scripts/check_probe_paths.py     # expect green, 29 paths
python ../scripts/check_frontend_api.py    # expect green, 142 calls
```

Then:
```bash
git add -A
git commit -m "feat(guide): floating companion + chapter codes on spheres"
git push -u origin claude/guide-floating-companion
gh pr create --title "feat(guide): floating companion + chapter-code spheres" --base main
gh pr merge <PR#> --squash --admin
git push origin --delete claude/guide-floating-companion

# Deploy
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
  --command-id RunShellScript \
  --scripts 'sudo /usr/local/bin/acp-deploy.sh v60.7-monolith 2>&1 | tail -25' \
  --query "value[0].message" -o tsv
```

Verify post-deploy:
```bash
curl -sS https://dashboard.acpgovernance.com/health     # expect 200 healthy
```
Then hit `/guide` (Ctrl+Shift+R), click chapter 9 (Compliance) → Pin → click "Open full page" → confirm the companion follows to `/eu-ai-act`. Click Next/Prev in the companion → confirm chapter content updates without leaving the page.

## Quick architecture recap (the mental model)

```
DashboardLayout (app shell — always mounted)
├── FloatingMascot          (already there — Q chat panel)
├── GuideCompanion (NEW)    ← floating chapter window, only renders when pinned
└── <Outlet />              (page-specific content, unmounts on route change)
    ├── /guide → Guide3D    (3D stage; renders ChapterPanel inline IF !pinned)
    ├── /onboard → OnboardAgent
    ├── /eu-ai-act → EuAiAct
    └── ... etc

State managed by:
  - useGuideStore (Zustand, persisted)  → chapter selection, pin state, position
  - useGuideStats (TanStack Query)      → live stats every 30s
  - useAiAsk      (existing)            → Q chat turns inside ChapterPanel's Q card
```

The pin button is the user's escape hatch — when pinned, the inline panel on /guide hides and the floating companion takes over. When unpinned, the companion vanishes and the inline panel reappears.

## Other context the new session needs

- **GH Actions billing failing** — every PR's CI fails immediately because GitHub spending limit is exhausted on `mahi80`'s account. We've been merging via `gh pr merge --admin` to bypass. Mention this so the new session doesn't waste cycles debugging CI.
- **Deploy script** — `/usr/local/bin/acp-deploy.sh` on vm-mirofish. Step 5 (DR sync) now skips cleanly thanks to PR #39. No noisy errors in the deploy log anymore.
- **Live deployments** — production is `v60.6-monolith`; no live disruption from any of this work since the merge model is "ship safe additive changes, then deploy."
- **alembic head** = 044 (no schema changes in this PR — it's all frontend + zustand).
- **No new deps needed** — `zustand` is already in `package.json`. drei `<Billboard>` is already imported in `Simulation3D` (just not yet in `GuideOrbScene`).

## Files involved

| File | Status |
|---|---|
| `acp-dashboard/frontend/src/data/guide_chapters.tsx` | ✅ done |
| `acp-dashboard/frontend/src/store/useGuideStore.ts` | ✅ done |
| `acp-dashboard/frontend/src/components/guide/ChapterPanel.tsx` | ⏳ refactor (Prev/Next/Pin header) |
| `acp-dashboard/frontend/src/components/guide/GuideCompanion.tsx` | ⏳ NEW (floating draggable panel) |
| `acp-dashboard/frontend/src/components/guide/GuideOrbScene.tsx` | ⏳ replace number `<Text>` with `<Billboard>`+code |
| `acp-dashboard/frontend/src/pages/Guide3D.tsx` | ⏳ refactor to use store + import from guide_chapters |
| `acp-dashboard/frontend/src/layouts/DashboardLayout.tsx` | ⏳ mount `<GuideCompanion />` next to `<FloatingMascot />` |

## Resume command

```bash
cd /c/Users/msb80/Documents/itc/project_rbi/.claude/worktrees/nervous-northcutt-583a62
git fetch origin
git checkout claude/guide-floating-companion
git rebase origin/main   # in case main moved
# Read this file: NEXT_SESSION.md
# Start at Step 1.
```
