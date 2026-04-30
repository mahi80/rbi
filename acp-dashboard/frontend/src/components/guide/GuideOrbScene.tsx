/**
 * GuideOrbScene — interactive 3D hero for the guide page.
 *
 * A central agent orb pulses in indigo brand color. Around it, 12 numbered
 * section nodes orbit on a tilted plane. Hovering a node lifts and brightens
 * it; clicking smooth-scrolls the page to the section below the canvas.
 *
 * Structurally inspired by SimulationScene but the rings + particle streams
 * are replaced with section nodes representing the guide chapters. Reuses
 * react-three-fiber + drei (already installed for /simulation).
 */
import { useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Float, OrbitControls, Sphere, Stars, Text } from '@react-three/drei';
import * as THREE from 'three';

export interface GuideSection {
  num: number;
  id: string;     // anchor id in the page
  title: string;
  color: string;
}

interface SectionNodeProps {
  section: GuideSection;
  position: [number, number, number];
  onSelect: (id: string) => void;
}

function SectionNode({ section, position, onSelect }: SectionNodeProps) {
  const meshRef = useRef<THREE.Mesh>(null!);
  const [hovered, setHovered] = useState(false);

  useFrame(({ clock }) => {
    if (!meshRef.current) return;
    const t = clock.getElapsedTime();
    // Subtle bob + scale on hover
    const targetScale = hovered ? 1.35 : 1.0;
    meshRef.current.scale.lerp(new THREE.Vector3(targetScale, targetScale, targetScale), 0.12);
    meshRef.current.position.y =
      position[1] + Math.sin(t * 1.2 + section.num) * 0.18;
    const mat = meshRef.current.material as THREE.MeshStandardMaterial;
    mat.emissiveIntensity = hovered ? 1.4 : 0.85;
  });

  return (
    <group position={position}>
      <mesh
        ref={meshRef}
        onPointerOver={(e) => {
          e.stopPropagation();
          setHovered(true);
          document.body.style.cursor = 'pointer';
        }}
        onPointerOut={() => {
          setHovered(false);
          document.body.style.cursor = '';
        }}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(section.id);
        }}
      >
        <sphereGeometry args={[0.65, 32, 32]} />
        <meshStandardMaterial
          color="#ffffff"
          emissive={section.color}
          emissiveIntensity={0.85}
          roughness={0.3}
          metalness={0.4}
        />
      </mesh>
      <Text
        position={[0, 0, 0.7]}
        fontSize={0.55}
        color="#0a0b10"
        anchorX="center"
        anchorY="middle"
        font={undefined}
      >
        {section.num}
      </Text>
      {hovered && (
        <Text
          position={[0, 1.2, 0]}
          fontSize={0.32}
          color="#e2e5ed"
          anchorX="center"
          anchorY="middle"
          outlineWidth={0.02}
          outlineColor="#0a0b10"
          maxWidth={5}
          textAlign="center"
        >
          {section.title}
        </Text>
      )}
    </group>
  );
}

interface CenterAgentOrbProps {
  liveAgentCount: number;
}

function CenterAgentOrb({ liveAgentCount }: CenterAgentOrbProps) {
  const meshRef = useRef<THREE.Mesh>(null!);
  const glowRef = useRef<THREE.Mesh>(null!);

  useFrame(({ clock }) => {
    if (!meshRef.current || !glowRef.current) return;
    const t = clock.getElapsedTime();
    const pulse = 1 + Math.sin(t * 1.5) * 0.06;
    meshRef.current.scale.setScalar(pulse);
    glowRef.current.scale.setScalar(pulse * 1.18);
    const mat = meshRef.current.material as THREE.MeshStandardMaterial;
    mat.emissiveIntensity = 0.9 + Math.sin(t * 2.4) * 0.2;
  });

  return (
    <group>
      {/* Outer glow shell */}
      <mesh ref={glowRef}>
        <sphereGeometry args={[1.6, 48, 48]} />
        <meshBasicMaterial color="#6366f1" transparent opacity={0.1} />
      </mesh>
      {/* Core orb */}
      <mesh ref={meshRef}>
        <sphereGeometry args={[1.2, 48, 48]} />
        <meshStandardMaterial
          color="#ffffff"
          emissive="#6366f1"
          emissiveIntensity={0.9}
          roughness={0.2}
          metalness={0.5}
        />
      </mesh>
      <Text
        position={[0, 0, 1.3]}
        fontSize={0.4}
        color="#0a0b10"
        anchorX="center"
        anchorY="middle"
      >
        ACP
      </Text>
      <Text
        position={[0, -2.3, 0]}
        fontSize={0.3}
        color="#9096ab"
        anchorX="center"
        anchorY="middle"
      >
        {liveAgentCount === 1
          ? '1 governed agent live'
          : `${liveAgentCount} governed agents live`}
      </Text>
    </group>
  );
}

interface OrbitingSectionsProps {
  sections: GuideSection[];
  onSelect: (id: string) => void;
}

function OrbitingSections({ sections, onSelect }: OrbitingSectionsProps) {
  const groupRef = useRef<THREE.Group>(null!);

  useFrame(({ clock }) => {
    if (!groupRef.current) return;
    // Slow orbital rotation
    groupRef.current.rotation.y = clock.getElapsedTime() * 0.08;
  });

  // Place 12 sections on a tilted ring
  const radius = 4.6;
  const tilt = -0.18; // radians

  return (
    <group ref={groupRef} rotation={[tilt, 0, 0]}>
      {sections.map((section, i) => {
        const angle = (i / sections.length) * Math.PI * 2;
        const x = Math.cos(angle) * radius;
        const z = Math.sin(angle) * radius;
        return (
          <Float
            key={section.id}
            speed={1.2}
            rotationIntensity={0.2}
            floatIntensity={0.4}
          >
            <SectionNode
              section={section}
              position={[x, 0, z]}
              onSelect={onSelect}
            />
          </Float>
        );
      })}
    </group>
  );
}

interface GuideOrbSceneProps {
  sections: GuideSection[];
  liveAgentCount: number;
  onSelect: (id: string) => void;
}

export default function GuideOrbScene({
  sections,
  liveAgentCount,
  onSelect,
}: GuideOrbSceneProps) {
  return (
    <Canvas
      camera={{ position: [0, 4, 11], fov: 55 }}
      style={{ background: '#0a0b10' }}
      gl={{ antialias: true, alpha: false }}
    >
      <ambientLight intensity={0.7} />
      <pointLight position={[10, 10, 10]} intensity={1.2} color="#ffffff" />
      <pointLight position={[-10, -5, -10]} intensity={0.7} color="#6366f1" />

      <Stars radius={50} depth={40} count={1200} factor={3} fade speed={0.5} />

      <CenterAgentOrb liveAgentCount={liveAgentCount} />
      <OrbitingSections sections={sections} onSelect={onSelect} />

      {/* Ground hint */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -3.2, 0]}>
        <planeGeometry args={[40, 40]} />
        <meshStandardMaterial color="#0a0b10" transparent opacity={0.3} />
      </mesh>

      <OrbitControls
        enablePan={false}
        minDistance={7}
        maxDistance={18}
        autoRotate
        autoRotateSpeed={0.18}
        target={[0, 0, 0]}
      />
    </Canvas>
  );
}
