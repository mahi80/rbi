/**
 * AgentOrb — central 3D sphere representing the governed agent.
 * Changes color, scale, and animation based on agent state.
 */
import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Sphere, Text } from '@react-three/drei';
import * as THREE from 'three';
import { useSimStore } from './ScenarioController';

// v25: emissive-only mapping. Base color stays white in every state so the
// orb is always visible against the dark background; the state glow shifts
// to telegraph what's happening.
const EMISSIVE_COLORS: Record<string, string> = {
  idle: '#6366f1',     // indigo — ACP brand halo, "the agent we govern"
  running: '#22c55e',  // green — working normally
  paused: '#eab308',   // amber — caution
  blocked: '#ef4444',  // red — stopped something
  killed: '#7f1d1d',   // dark maroon — terminal
};

export default function AgentOrb() {
  const meshRef = useRef<THREE.Mesh>(null!);
  const glowRef = useRef<THREE.Mesh>(null!);
  const agentState = useSimStore((s) => s.agentState);
  const message = useSimStore((s) => s.message);

  useFrame(({ clock }) => {
    if (!meshRef.current) return;
    const t = clock.getElapsedTime();
    const mat = meshRef.current.material as THREE.MeshStandardMaterial;
    const emissiveColor = EMISSIVE_COLORS[agentState] || '#6366f1';
    // Base color pinned to white; emissive shifts with state.
    mat.color.lerp(new THREE.Color('#ffffff'), 0.2);
    mat.emissive.lerp(new THREE.Color(emissiveColor), 0.2);

    if (agentState === 'running') {
      const pulse = 1 + Math.sin(t * 3) * 0.08;
      meshRef.current.scale.setScalar(pulse);
      mat.emissiveIntensity = 0.7 + Math.sin(t * 4) * 0.2;
    } else if (agentState === 'paused') {
      meshRef.current.rotation.y += 0.005;
      meshRef.current.scale.lerp(new THREE.Vector3(0.8, 0.8, 0.8), 0.05);
      mat.emissiveIntensity = 0.5;
      mat.opacity = 0.7;
      mat.transparent = true;
    } else if (agentState === 'blocked') {
      meshRef.current.scale.setScalar(1);
      mat.emissiveIntensity = 1.0 + Math.sin(t * 8) * 0.4;
      mat.transparent = false;
    } else if (agentState === 'killed') {
      meshRef.current.scale.lerp(new THREE.Vector3(0.1, 0.1, 0.1), 0.04);
      mat.emissiveIntensity = 1.5;
      mat.transparent = true;
      mat.opacity = Math.max(0, mat.opacity - 0.01);
    } else {
      // idle — breathing indigo halo so the agent reads as "alive, waiting"
      meshRef.current.scale.lerp(new THREE.Vector3(1, 1, 1), 0.05);
      mat.emissiveIntensity = 0.6 + Math.sin(t * 1.5) * 0.1;
      mat.transparent = false;
      mat.opacity = 1;
    }

    // Glow ring
    if (glowRef.current) {
      glowRef.current.rotation.z += 0.01;
      const gMat = glowRef.current.material as THREE.MeshBasicMaterial;
      if (agentState === 'blocked') {
        gMat.color.set('#ef4444');
        gMat.opacity = 0.7 + Math.sin(t * 6) * 0.3;
        glowRef.current.scale.setScalar(1.8);
      } else if (agentState === 'killed') {
        gMat.opacity = Math.max(0, gMat.opacity - 0.02);
      } else {
        gMat.color.set(emissiveColor);
        gMat.opacity = agentState === 'running' ? 0.6 : 0.35;
        glowRef.current.scale.setScalar(1.5);
      }
    }
  });

  return (
    <group>
      {/* Main agent sphere — v25: white base, indigo emissive halo */}
      <Sphere ref={meshRef} args={[0.8, 32, 32]}>
        <meshStandardMaterial
          color="#ffffff"
          emissive="#6366f1"
          emissiveIntensity={0.6}
          roughness={0.2}
          metalness={0.8}
        />
      </Sphere>

      {/* Glow ring — v25: brighter idle opacity so the halo reads */}
      <mesh ref={glowRef} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.2, 0.03, 16, 64]} />
        <meshBasicMaterial color="#6366f1" transparent opacity={0.35} />
      </mesh>

      {/* Agent label */}
      <Text
        position={[0, 1.5, 0]}
        fontSize={0.25}
        color="#e2e5ed"
        anchorX="center"
        anchorY="middle"
        font={undefined}
      >
        {agentState.toUpperCase()}
      </Text>

      {/* Message below */}
      <Text
        position={[0, -1.4, 0]}
        fontSize={0.15}
        color="#9ca3af"
        anchorX="center"
        anchorY="middle"
        maxWidth={6}
        font={undefined}
      >
        {message}
      </Text>
    </group>
  );
}
