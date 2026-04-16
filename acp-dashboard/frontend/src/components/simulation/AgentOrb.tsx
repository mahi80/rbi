/**
 * AgentOrb — central 3D sphere representing the governed agent.
 * Changes color, scale, and animation based on agent state.
 */
import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Sphere, Text } from '@react-three/drei';
import * as THREE from 'three';
import { useSimStore } from './ScenarioController';

const STATE_COLORS: Record<string, string> = {
  idle: '#4b5563',
  running: '#22c55e',
  paused: '#eab308',
  blocked: '#ef4444',
  killed: '#7f1d1d',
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
    const color = STATE_COLORS[agentState] || '#4b5563';
    mat.color.lerp(new THREE.Color(color), 0.08);
    mat.emissive.lerp(new THREE.Color(color), 0.08);

    if (agentState === 'running') {
      const pulse = 1 + Math.sin(t * 3) * 0.08;
      meshRef.current.scale.setScalar(pulse);
      mat.emissiveIntensity = 0.4 + Math.sin(t * 4) * 0.2;
    } else if (agentState === 'paused') {
      meshRef.current.rotation.y += 0.005;
      meshRef.current.scale.lerp(new THREE.Vector3(0.8, 0.8, 0.8), 0.05);
      mat.emissiveIntensity = 0.3;
      mat.opacity = 0.7;
      mat.transparent = true;
    } else if (agentState === 'blocked') {
      meshRef.current.scale.setScalar(1);
      mat.emissiveIntensity = 0.8 + Math.sin(t * 8) * 0.4;
      mat.transparent = false;
    } else if (agentState === 'killed') {
      meshRef.current.scale.lerp(new THREE.Vector3(0.1, 0.1, 0.1), 0.04);
      mat.emissiveIntensity = 1.5;
      mat.transparent = true;
      mat.opacity = Math.max(0, mat.opacity - 0.01);
    } else {
      meshRef.current.scale.lerp(new THREE.Vector3(1, 1, 1), 0.05);
      mat.emissiveIntensity = 0.15;
      mat.transparent = false;
      mat.opacity = 1;
    }

    // Glow ring
    if (glowRef.current) {
      glowRef.current.rotation.z += 0.01;
      const gMat = glowRef.current.material as THREE.MeshBasicMaterial;
      if (agentState === 'blocked') {
        gMat.color.set('#ef4444');
        gMat.opacity = 0.6 + Math.sin(t * 6) * 0.3;
        glowRef.current.scale.setScalar(1.8);
      } else if (agentState === 'killed') {
        gMat.opacity = Math.max(0, gMat.opacity - 0.02);
      } else {
        gMat.color.set(color);
        gMat.opacity = agentState === 'running' ? 0.15 : 0.05;
        glowRef.current.scale.setScalar(1.5);
      }
    }
  });

  return (
    <group>
      {/* Main agent sphere */}
      <Sphere ref={meshRef} args={[0.8, 32, 32]}>
        <meshStandardMaterial
          color="#4b5563"
          emissive="#4b5563"
          emissiveIntensity={0.15}
          roughness={0.2}
          metalness={0.8}
        />
      </Sphere>

      {/* Glow ring */}
      <mesh ref={glowRef} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.2, 0.03, 16, 64]} />
        <meshBasicMaterial color="#22c55e" transparent opacity={0.1} />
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
