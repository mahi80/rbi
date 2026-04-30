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
import { Billboard, Float, OrbitControls, Sphere, Stars, Text } from '@react-three/drei';
import * as THREE from 'three';

export interface GuideSection {
  num: number;
  code: string;   // 2-letter chapter abbreviation (GS, OS, ON…) drawn on the sphere
  id: string;     // anchor id in the page
  title: string;
  color: string;
}

interface SectionNodeProps {
  section: GuideSection;
  position: [number, number, number];
  onSelect: (id: string) => void;
  selected: boolean;
  dimmed: boolean;
}

function SectionNode({
  section,
  position,
  onSelect,
  selected,
  dimmed,
}: SectionNodeProps) {
  const meshRef = useRef<THREE.Mesh>(null!);
  const matRef = useRef<THREE.MeshStandardMaterial>(null!);
  const [hovered, setHovered] = useState(false);

  useFrame(({ clock }) => {
    if (!meshRef.current || !matRef.current) return;
    const t = clock.getElapsedTime();
    const baseScale = selected ? 1.3 : hovered ? 1.25 : dimmed ? 0.78 : 1.0;
    const pulse = selected ? 1 + Math.sin(t * 3) * 0.06 : 1;
    const targetScale = baseScale * pulse;
    meshRef.current.scale.lerp(
      new THREE.Vector3(targetScale, targetScale, targetScale),
      0.14,
    );
    meshRef.current.position.y =
      position[1] + Math.sin(t * 1.2 + section.num) * 0.18;
    const targetEmissive = selected ? 1.6 : hovered ? 1.4 : dimmed ? 0.25 : 0.85;
    matRef.current.emissiveIntensity = THREE.MathUtils.lerp(
      matRef.current.emissiveIntensity,
      targetEmissive,
      0.12,
    );
    matRef.current.opacity = THREE.MathUtils.lerp(
      matRef.current.opacity,
      dimmed ? 0.45 : 1.0,
      0.12,
    );
    matRef.current.transparent = dimmed;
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
        <sphereGeometry args={[0.7, 32, 32]} />
        <meshStandardMaterial
          ref={matRef}
          color="#ffffff"
          emissive={section.color}
          emissiveIntensity={0.85}
          roughness={0.3}
          metalness={0.4}
          transparent={false}
          opacity={1}
        />
      </mesh>
      {/* Chapter code (2 letters) drawn on a Billboard so it always faces
          the camera, even as the orbit ring rotates. */}
      <Billboard follow position={[0, 0, 0.75]}>
        <Text
          fontSize={0.4}
          color={dimmed ? '#3a3d4d' : '#0a0b10'}
          anchorX="center"
          anchorY="middle"
          outlineWidth={0.015}
          outlineColor="rgba(255,255,255,0.1)"
        >
          {section.code}
        </Text>
      </Billboard>
      {(hovered || selected) && (
        <Text
          position={[0, 1.2, 0]}
          fontSize={selected ? 0.36 : 0.32}
          color={selected ? '#ffffff' : '#e2e5ed'}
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
  selectedId: string | null;
  onSelect: (id: string) => void;
}

function OrbitingSections({
  sections,
  selectedId,
  onSelect,
}: OrbitingSectionsProps) {
  const groupRef = useRef<THREE.Group>(null!);

  useFrame(({ clock }) => {
    if (!groupRef.current) return;
    // Half the previous rotation speed — gives the user time to read codes
    // and click without the ring sliding under their cursor.
    const speed = selectedId ? 0.02 : 0.04;
    groupRef.current.rotation.y = clock.getElapsedTime() * speed;
  });

  // Bigger radius + wavy Y per chapter index gives every sphere clear
  // breathing room. With 12 chapters at radius 7, neighbours sit ~3.6 units
  // apart on the ring — easy to distinguish even at the camera angle.
  const radius = 7;
  const tilt = -0.18;

  return (
    <group ref={groupRef} rotation={[tilt, 0, 0]}>
      {sections.map((section, i) => {
        const angle = (i / sections.length) * Math.PI * 2;
        const x = Math.cos(angle) * radius;
        const z = Math.sin(angle) * radius;
        // Wavy ring — alternating spheres sit higher / lower so they don't
        // overlap visually when camera flattens the scene. Two full waves
        // around the ring means every other chapter is at +/- 0.8y.
        const y = Math.sin(angle * 2) * 0.8;
        const isSelected = selectedId === section.id;
        const isDimmed = !!selectedId && !isSelected;
        return (
          <Float
            key={section.id}
            speed={0.8}
            rotationIntensity={0.15}
            floatIntensity={0.25}
          >
            <SectionNode
              section={section}
              position={[x, y, z]}
              onSelect={onSelect}
              selected={isSelected}
              dimmed={isDimmed}
            />
          </Float>
        );
      })}
    </group>
  );
}

interface GuideOrbSceneProps {
  sections: GuideSection[];
  selectedId: string | null;
  liveAgentCount: number;
  onSelect: (id: string) => void;
}

export default function GuideOrbScene({
  sections,
  selectedId,
  liveAgentCount,
  onSelect,
}: GuideOrbSceneProps) {
  return (
    <Canvas
      // Camera pulled further back + slightly higher to fit the bigger
      // radius-7 ring with the wavy Y stagger comfortably in frame.
      camera={{ position: [0, 5, 16], fov: 55 }}
      style={{ background: '#0a0b10' }}
      gl={{ antialias: true, alpha: false }}
    >
      <ambientLight intensity={0.7} />
      <pointLight position={[10, 10, 10]} intensity={1.2} color="#ffffff" />
      <pointLight position={[-10, -5, -10]} intensity={0.7} color="#6366f1" />

      <Stars radius={50} depth={40} count={500} factor={3} fade speed={0.5} />

      <CenterAgentOrb liveAgentCount={liveAgentCount} />
      <OrbitingSections
        sections={sections}
        selectedId={selectedId}
        onSelect={onSelect}
      />

      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -3.2, 0]}>
        <planeGeometry args={[40, 40]} />
        <meshStandardMaterial color="#0a0b10" transparent opacity={0.3} />
      </mesh>

      <OrbitControls
        enablePan={false}
        minDistance={10}
        maxDistance={24}
        autoRotate
        autoRotateSpeed={selectedId ? 0.04 : 0.09}
        target={[0, 0, 0]}
      />
    </Canvas>
  );
}
