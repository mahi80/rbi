/**
 * SimulationScene — the main R3F Canvas with camera, lights, stars,
 * agent orb, control rings, and particle streams.
 */
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Stars } from '@react-three/drei';
import AgentOrb from './AgentOrb';
import ControlRings from './ControlRings';
import ParticleStream from './ParticleStream';
import type { ControlState } from './ScenarioController';

interface Props {
  onControlClick?: (qNumber: string, state: ControlState) => void;
}

export default function SimulationScene({ onControlClick }: Props = {}) {
  return (
    <Canvas
      camera={{ position: [0, 5, 12], fov: 55 }}
      style={{ background: '#0a0b10' }}
      gl={{ antialias: true, alpha: false }}
    >
      {/* Lighting — v25: boosted so emission-based orbs read without bloom */}
      <ambientLight intensity={0.7} />
      <pointLight position={[10, 10, 10]} intensity={1.2} color="#ffffff" />
      <pointLight position={[-10, -5, -10]} intensity={0.7} color="#6366f1" />

      {/* Space background */}
      <Stars radius={50} depth={40} count={1500} factor={3} fade speed={0.5} />

      {/* Scene content */}
      <AgentOrb />
      <ControlRings onControlClick={onControlClick} />
      <ParticleStream />

      {/* Ground plane hint */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -2, 0]}>
        <planeGeometry args={[30, 30]} />
        <meshStandardMaterial color="#0a0b10" transparent opacity={0.3} />
      </mesh>

      {/* Camera controls */}
      <OrbitControls
        enablePan={false}
        minDistance={6}
        maxDistance={20}
        autoRotate
        autoRotateSpeed={0.3}
        target={[0, 0, 0]}
      />
    </Canvas>
  );
}
