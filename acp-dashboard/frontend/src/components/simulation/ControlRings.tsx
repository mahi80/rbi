/**
 * ControlRings — arranges 32 control orbs in 3 concentric rings
 * (Safety inner, Compliance middle, Monitor outer). Each ring
 * rotates at a different speed.
 */
import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import ControlOrb from './ControlOrb';
import { CONTROLS, useSimStore } from './ScenarioController';
import type { ControlState } from './ScenarioController';

interface Props {
  onControlClick?: (qNumber: string, state: ControlState) => void;
}

const RING_CONFIG = {
  safety:     { radius: 3.0, speed: 0.08, color: '#22c55e', y: 0 },
  compliance: { radius: 4.5, speed: -0.05, color: '#6366f1', y: 0.3 },
  monitor:    { radius: 6.0, speed: 0.03, color: '#06b6d4', y: -0.3 },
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
        {/* Ring line */}
        <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, cfg.y, 0]}>
          <torusGeometry args={[cfg.radius, 0.008, 8, 128]} />
          <meshBasicMaterial color={cfg.color} transparent opacity={0.2} />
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

  return (
    <>
      {renderRing('safety', safetyRef)}
      {renderRing('compliance', complianceRef)}
      {renderRing('monitor', monitorRef)}
    </>
  );
}
