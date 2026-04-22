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

const STATE_COLORS: Record<ControlState, string> = {
  active: '#22c55e',
  firing: '#eab308',
  blocking: '#ef4444',
  idle: '#374151',
};

export default function ControlOrb({ qNumber, name, state, position, ringColor, onClick }: ControlOrbProps) {
  const meshRef = useRef<THREE.Mesh>(null!);
  const [hovered, setHovered] = useState(false);

  useFrame(({ clock }) => {
    if (!meshRef.current) return;
    const t = clock.getElapsedTime();
    const mat = meshRef.current.material as THREE.MeshStandardMaterial;
    const targetColor = STATE_COLORS[state];

    mat.color.lerp(new THREE.Color(targetColor), 0.1);
    mat.emissive.lerp(new THREE.Color(targetColor), 0.1);

    if (state === 'active') {
      mat.emissiveIntensity = 0.3 + Math.sin(t * 2 + position[0]) * 0.1;
      meshRef.current.scale.setScalar(1);
    } else if (state === 'firing') {
      mat.emissiveIntensity = 0.8 + Math.sin(t * 6) * 0.4;
      const pulse = 1 + Math.sin(t * 5) * 0.2;
      meshRef.current.scale.setScalar(pulse);
    } else if (state === 'blocking') {
      mat.emissiveIntensity = 1.0 + Math.sin(t * 8) * 0.5;
      const pulse = 1.2 + Math.sin(t * 10) * 0.15;
      meshRef.current.scale.setScalar(pulse);
    } else {
      mat.emissiveIntensity = 0.05;
      meshRef.current.scale.setScalar(0.7);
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
          color="#374151"
          emissive="#374151"
          emissiveIntensity={0.05}
          roughness={0.3}
          metalness={0.6}
        />
      </Sphere>

      {/* Tooltip on hover */}
      {hovered && (
        <Html distanceFactor={10} style={{ pointerEvents: 'none' }}>
          <div
            style={{
              background: 'rgba(15, 17, 23, 0.95)',
              border: `1px solid ${ringColor}`,
              borderRadius: 6,
              padding: '4px 10px',
              color: '#e2e5ed',
              fontSize: 11,
              whiteSpace: 'nowrap',
              fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif',
            }}
          >
            <b style={{ color: ringColor }}>{qNumber}</b> {name}
            {onClick && (
              <div style={{ color: '#9096ab', fontSize: 9, marginTop: 2 }}>click to re-probe</div>
            )}
          </div>
        </Html>
      )}
    </group>
  );
}
