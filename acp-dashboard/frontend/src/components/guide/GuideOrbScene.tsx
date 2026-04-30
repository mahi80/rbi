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
import { useEffect, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Billboard, Float, Html, OrbitControls, Sphere, Stars, Text } from '@react-three/drei';
import * as THREE from 'three';
import { useNavigate } from 'react-router-dom';
import { useGuideStore } from '../../store/useGuideStore';

export interface GuideSection {
  num: number;
  code: string;   // 2-letter chapter abbreviation (GS, OS, ON…) drawn on the sphere
  id: string;     // anchor id in the page
  title: string;
  color: string;
  /** "What's this used for" — single line shown in the sphere popup. */
  purpose: string;
  /** Q-control IDs this chapter governs. */
  controls: string[];
  /** Regulatory clauses this chapter satisfies. */
  regulations: string[];
  /** Destination route used by the popup's "Open" button. */
  href: string;
  /** Button text for the popup CTA. */
  cta: string;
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
  // Independent spin: each sphere has its own group that rotates around Y
  // at its own pace. The Billboard text sits OUTSIDE this group so the
  // chapter code+number never rotates with the sphere — they stay
  // camera-facing and readable.
  const spinRef = useRef<THREE.Group>(null!);
  const [hovered, setHovered] = useState(false);
  // Popup card visibility — shows when the sphere is selected, can be
  // dismissed with ✕. Re-selecting the sphere brings it back.
  const [popupDismissed, setPopupDismissed] = useState(false);
  useEffect(() => {
    if (selected) setPopupDismissed(false);
  }, [selected]);
  const showPopup = selected && !popupDismissed;

  // Per-sphere spin speed — varied per chapter so the 12 don't all rotate
  // in lockstep. Range ~0.18..0.55 rad/s. Even chapters spin one way, odd
  // chapters spin the other for visual variety.
  const spinSpeed =
    (section.num % 2 === 0 ? 1 : -1) * (0.18 + (section.num % 5) * 0.07);

  useFrame((_state, delta) => {
    if (!meshRef.current || !matRef.current || !spinRef.current) return;
    const t = _state.clock.getElapsedTime();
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
    // Independent spin — runs even when dimmed so the user sees motion
    // continuously across the whole scene.
    spinRef.current.rotation.y += delta * spinSpeed;
  });

  return (
    <group position={position}>
      {/* spinRef wraps the sphere + a small "satellite" marker dot. Rotating
          this group makes the dot orbit the sphere visibly, so the user sees
          each sphere spinning at its own rate (the sphere itself is uniform
          white emissive — the satellite is what makes the spin readable). */}
      <group ref={spinRef}>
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
        {/* Satellite marker — orbits the sphere as it spins. Small bright
            dot in the chapter color so it's visually distinct from the
            sphere's emissive halo. */}
        <mesh position={[0.95, 0.15, 0]}>
          <sphereGeometry args={[0.08, 12, 12]} />
          <meshStandardMaterial
            color="#ffffff"
            emissive={section.color}
            emissiveIntensity={1.6}
            roughness={0.2}
            metalness={0.6}
          />
        </mesh>
      </group>
      {/* Chapter number + code on a camera-facing Billboard. Sits OUTSIDE
          spinRef so the labels never rotate with the sphere. The number sits
          in a colored chip above the code so it reads from any camera
          distance — previously fontSize 0.18 was too small to spot. */}
      <Billboard follow position={[0, 0, 0.85]}>
        {/* Filled chip behind the number — chapter color so it pops against
            the white sphere even when dimmed. */}
        <mesh position={[0, 0.4, -0.01]}>
          <circleGeometry args={[0.16, 24]} />
          <meshBasicMaterial color={dimmed ? '#3a3d4d' : section.color} />
        </mesh>
        <Text
          fontSize={0.22}
          position={[0, 0.4, 0]}
          color={dimmed ? '#1a1d2e' : '#0a0b10'}
          anchorX="center"
          anchorY="middle"
        >
          {section.num}
        </Text>
        <Text
          fontSize={0.42}
          position={[0, -0.05, 0]}
          color={dimmed ? '#3a3d4d' : '#0a0b10'}
          anchorX="center"
          anchorY="middle"
          outlineWidth={0.015}
          outlineColor="rgba(255,255,255,0.1)"
        >
          {section.code}
        </Text>
      </Billboard>
      {(hovered || selected) && !showPopup && (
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
      {showPopup && (
        <Html
          position={[0, 1.6, 0]}
          center
          distanceFactor={9}
          zIndexRange={[100, 0]}
          style={{ pointerEvents: 'auto', userSelect: 'none' }}
        >
          <SpherePopup
            section={section}
            onClose={() => setPopupDismissed(true)}
          />
        </Html>
      )}
    </group>
  );
}

interface SpherePopupProps {
  section: GuideSection;
  onClose: () => void;
}

function SpherePopup({ section, onClose }: SpherePopupProps) {
  const navigate = useNavigate();
  const goToPage = () => {
    useGuideStore.getState().setActiveTab('guide');
    navigate(`${section.href}?q=help&tab=guide&from=${section.id}`);
  };
  return (
    <div
      style={{
        width: 300,
        background: 'linear-gradient(180deg, rgba(20, 22, 32, 0.97) 0%, rgba(14, 15, 22, 0.97) 100%)',
        border: `1px solid ${section.color}55`,
        borderTop: `3px solid ${section.color}`,
        borderRadius: 14,
        boxShadow: '0 16px 48px rgba(0, 0, 0, 0.55)',
        backdropFilter: 'blur(12px)',
        WebkitBackdropFilter: 'blur(12px)',
        padding: '14px 16px 16px',
        color: '#e2e5ed',
        fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      }}
      onClick={(e) => e.stopPropagation()}
    >
      {/* Header: code badge + title + close */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
        <div
          style={{
            background: section.color,
            color: '#0a0b10',
            fontWeight: 700,
            fontSize: 11,
            letterSpacing: 0.5,
            padding: '3px 8px',
            borderRadius: 6,
            flexShrink: 0,
          }}
        >
          {section.code} · {section.num}
        </div>
        <div style={{ fontSize: 13, fontWeight: 600, color: '#ffffff', flex: 1, minWidth: 0 }}>
          {section.title}
        </div>
        <button
          onClick={onClose}
          aria-label="Close"
          style={{
            background: 'transparent',
            border: 'none',
            color: '#9096ab',
            cursor: 'pointer',
            fontSize: 16,
            lineHeight: 1,
            padding: 0,
            width: 18,
            height: 18,
          }}
        >
          ×
        </button>
      </div>

      {/* Purpose */}
      <div
        style={{
          fontSize: 12,
          lineHeight: 1.55,
          color: '#c7cad6',
          marginBottom: 12,
        }}
      >
        {section.purpose}
      </div>

      {/* Controls */}
      <PopupSection label="Controls" color={section.color}>
        {section.controls.map((c) => (
          <PopupChip key={c} color={section.color}>
            {c}
          </PopupChip>
        ))}
      </PopupSection>

      {/* Regulations */}
      <PopupSection label="Required by" color={section.color}>
        {section.regulations.map((r) => (
          <div
            key={r}
            style={{
              fontSize: 11,
              color: '#9096ab',
              marginTop: 3,
              paddingLeft: 10,
              position: 'relative',
            }}
          >
            <span
              style={{
                position: 'absolute',
                left: 0,
                top: 6,
                width: 4,
                height: 4,
                borderRadius: '50%',
                background: section.color,
                opacity: 0.7,
              }}
            />
            {r}
          </div>
        ))}
      </PopupSection>

      {/* CTA */}
      <button
        onClick={goToPage}
        style={{
          marginTop: 14,
          width: '100%',
          background: section.color,
          color: '#0a0b10',
          border: 'none',
          padding: '8px 12px',
          borderRadius: 8,
          fontWeight: 600,
          fontSize: 12,
          cursor: 'pointer',
          letterSpacing: 0.2,
        }}
      >
        {section.cta} →
      </button>
    </div>
  );
}

function PopupSection({
  label,
  color,
  children,
}: {
  label: string;
  color: string;
  children: React.ReactNode;
}) {
  return (
    <div style={{ marginTop: 8 }}>
      <div
        style={{
          fontSize: 9,
          fontWeight: 700,
          letterSpacing: 1.2,
          textTransform: 'uppercase',
          color,
          marginBottom: 4,
          opacity: 0.85,
        }}
      >
        {label}
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>{children}</div>
    </div>
  );
}

function PopupChip({ color, children }: { color: string; children: React.ReactNode }) {
  return (
    <span
      style={{
        background: `${color}22`,
        color: '#ffffff',
        border: `1px solid ${color}55`,
        padding: '2px 8px',
        borderRadius: 999,
        fontSize: 10,
        fontWeight: 500,
        letterSpacing: 0.2,
      }}
    >
      {children}
    </span>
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

  // Group rotation is intentionally OFF — each sphere spins independently
  // via its own spinRef inside SectionNode. Killing the ring rotation means
  // chapter spheres stay in fixed positions, easier to click and read.
  // Camera autoRotate (below) provides ambient parallax motion.
  useFrame(() => {
    if (!groupRef.current) return;
    // intentionally no-op — see comment above.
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
