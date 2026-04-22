/**
 * ControlOrb — a single governance control sphere positioned on a ring.
 * Glows and animates based on its state (active, firing, blocking, idle).
 */
import { useRef, useState } from 'react';
import { useFrame } from '@react-three/fiber';
import { Sphere, Html } from '@react-three/drei';
import * as THREE from 'three';
import type { ControlState } from './ScenarioController';

interface ControlOrbProps {
  qNumber: string;
  name: string;
  state: ControlState;
  position: [number, number, number];
  ringColor: string;
  onClick?: (qNumber: string, state: ControlState) => void;
}

// v25: emissive-only state map. idle is handled separately below — it uses
// the ring's tier color so the orb telegraphs its category at a glance.
const STATE_EMISSIVE: Record<Exclude<ControlState, 'idle'>, string> = {
  active: '#22c55e',
  firing: '#eab308',
  blocking: '#ef4444',
};

export default function ControlOrb({ qNumber, name, state, position, ringColor, onClick }: ControlOrbProps) {
  const meshRef = useRef<THREE.Mesh>(null!);
  const [hovered, setHovered] = useState(false);

  useFrame(({ clock }) => {
    if (!meshRef.current) return;
    const t = clock.getElapsedTime();
    const mat = meshRef.current.material as THREE.MeshStandardMaterial;
    // Base color pinned white; emissive shifts: ringColor when idle,
    // state color when active/firing/blocking.
    const emissiveTarget = state === 'idle' ? ringColor : STATE_EMISSIVE[state];
    mat.color.lerp(new THREE.Color('#ffffff'), 0.2);
    mat.emissive.lerp(new THREE.Color(emissiveTarget), 0.2);

    if (state === 'active') {
      mat.emissiveIntensity = 0.5 + Math.sin(t * 2 + position[0]) * 0.1;
      meshRef.current.scale.setScalar(1);
    } else if (state === 'firing') {
      mat.emissiveIntensity = 0.9 + Math.sin(t * 6) * 0.4;
      const pulse = 1 + Math.sin(t * 5) * 0.2;
      meshRef.current.scale.setScalar(pulse);
    } else if (state === 'blocking') {
      mat.emissiveIntensity = 1.2 + Math.sin(t * 8) * 0.5;
      const pulse = 1.2 + Math.sin(t * 10) * 0.15;
      meshRef.current.scale.setScalar(pulse);
    } else {
      // idle — tier-colored breathing; amplitude doubled in v26 so the
      // pulse is unmistakably "alive" without the heartbeat flash.
      // Position offset desynchronises neighbouring orbs so the ring
      // reads as a living shimmer, not a synchronized strobe.
      mat.emissiveIntensity = 0.35 + Math.sin(t * 1.5 + position[0] * 1.3) * 0.18;
      const breathScale = 0.9 + Math.sin(t * 1.5 + position[0] * 1.3) * 0.04;
      meshRef.current.scale.setScalar(breathScale);
    }
  });

  return (
    <group position={position}>
      <Sphere
        ref={meshRef}
        args={[0.2, 16, 16]}
        onPointerOver={(e) => { e.stopPropagation(); setHovered(true); document.body.style.cursor = onClick ? 'pointer' : 'auto'; }}
        onPointerOut={() => { setHovered(false); document.body.style.cursor = 'auto'; }}
        onClick={onClick ? (e) => { e.stopPropagation(); onClick(qNumber, state); } : undefined}
      >
        <meshStandardMaterial
          color="#ffffff"
          emissive="#ffffff"
          emissiveIntensity={0.3}
          roughness={0.3}
          metalness={0.6}
        />
      </Sphere>

      {/* Label — v25: always visible (Q-number only in idle, full name on hover) */}
      <Html distanceFactor={10} style={{ pointerEvents: 'none' }}>
        <div
          style={{
            background: hovered ? 'rgba(15, 17, 23, 0.95)' : 'rgba(15, 17, 23, 0.6)',
            border: `1px solid ${ringColor}`,
            borderRadius: 6,
            padding: hovered ? '4px 10px' : '1px 5px',
            color: '#e2e5ed',
            fontSize: hovered ? 11 : 9,
            whiteSpace: 'nowrap',
            fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif',
            opacity: hovered ? 1 : 0.8,
            transition: 'opacity 0.15s, padding 0.15s',
          }}
        >
          <b style={{ color: ringColor }}>{qNumber}</b>{hovered ? ` ${name}` : ''}
          {hovered && onClick && (
            <div style={{ color: '#9096ab', fontSize: 9, marginTop: 2 }}>click to re-probe</div>
          )}
        </div>
      </Html>
    </group>
  );
}
