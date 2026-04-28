/**
 * ControlRings — arranges 36 control orbs in 3 concentric rings of 12
 * (Safety inner, Compliance middle, Monitor outer). Each ring rotates
 * at a different speed. Orb positions are computed from the CONTROLS
 * array length, so adding/removing controls auto-rebalances the ring.
 */
import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Html } from '@react-three/drei';
import * as THREE from 'three';
import ControlOrb from './ControlOrb';
import { CONTROLS, useSimStore } from './ScenarioController';
import type { ControlState } from './ScenarioController';

interface Props {
  onControlClick?: (qNumber: string, state: ControlState) => void;
}

// v25: tier colors remapped to follow danger/healthy semantics so the
// ring color itself tells a story (red=danger zone, indigo=compliance,
// green=healthy/monitoring). Opacity up from 0.2 so rings are legible.
const RING_CONFIG = {
  safety:     { radius: 3.0, speed: 0.08,  color: '#ef4444', y: 0,    label: 'SAFETY' },
  compliance: { radius: 4.5, speed: -0.05, color: '#6366f1', y: 0.3,  label: 'COMPLIANCE' },
  monitor:    { radius: 6.0, speed: 0.03,  color: '#22c55e', y: -0.3, label: 'MONITOR' },
};

export default function ControlRings({ onControlClick }: Props = {}) {
  const safetyRef = useRef<THREE.Group>(null!);
  const complianceRef = useRef<THREE.Group>(null!);
  const monitorRef = useRef<THREE.Group>(null!);
  const controlStates = useSimStore((s) => s.controlStates);

  useFrame(() => {
    if (safetyRef.current) safetyRef.current.rotation.y += RING_CONFIG.safety.speed * 0.01;
    if (complianceRef.current) complianceRef.current.rotation.y += RING_CONFIG.compliance.speed * 0.01;
    if (monitorRef.current) monitorRef.current.rotation.y += RING_CONFIG.monitor.speed * 0.01;
  });

  const renderRing = (
    ring: 'safety' | 'compliance' | 'monitor',
    ref: React.RefObject<THREE.Group>,
  ) => {
    const cfg = RING_CONFIG[ring];
    const controls = CONTROLS.filter((c) => c.ring === ring);

    return (
      <group ref={ref}>
        {/* Ring line — v25: opacity 0.2 → 0.5 so the tier ring reads */}
        <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, cfg.y, 0]}>
          <torusGeometry args={[cfg.radius, 0.012, 8, 128]} />
          <meshBasicMaterial color={cfg.color} transparent opacity={0.5} />
        </mesh>

        {/* Control orbs */}
        {controls.map((ctrl, i) => {
          const angle = (i / controls.length) * Math.PI * 2;
          const x = Math.cos(angle) * cfg.radius;
          const z = Math.sin(angle) * cfg.radius;
          return (
            <ControlOrb
              key={ctrl.q}
              qNumber={ctrl.q}
              name={ctrl.name}
              state={controlStates[ctrl.q] || 'idle'}
              position={[x, cfg.y, z]}
              ringColor={cfg.color}
              onClick={onControlClick}
            />
          );
        })}
      </group>
    );
  };

  // v25: static tier labels positioned at the "front" of each ring (−z so
  // they face the default camera at [0, 5, 12]). They sit OUTSIDE the
  // rotating ring groups so they don't spin — they're category titles, not
  // orbital decoration.
  const tierLabel = (ring: 'safety' | 'compliance' | 'monitor') => {
    const cfg = RING_CONFIG[ring];
    return (
      <Html
        key={ring}
        position={[0, cfg.y + 0.5, -cfg.radius]}
        center
        distanceFactor={10}
        style={{ pointerEvents: 'none' }}
      >
        <div style={{
          color: cfg.color,
          fontSize: 16,
          fontWeight: 700,
          letterSpacing: 3,
          textShadow: `0 0 12px ${cfg.color}`,
          fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif',
          userSelect: 'none',
        }}>
          {cfg.label}
        </div>
      </Html>
    );
  };

  return (
    <>
      {renderRing('safety', safetyRef)}
      {renderRing('compliance', complianceRef)}
      {renderRing('monitor', monitorRef)}
      {tierLabel('safety')}
      {tierLabel('compliance')}
      {tierLabel('monitor')}
    </>
  );
}
