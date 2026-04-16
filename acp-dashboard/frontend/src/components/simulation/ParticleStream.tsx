/**
 * ParticleStream — animated particles flowing between the agent orb
 * and the currently-active control orb. Uses instanced points for
 * performance.
 */
import { useRef, useMemo } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import { CONTROLS, useSimStore } from './ScenarioController';

const PARTICLE_COUNT = 60;

const RING_RADII = { safety: 3.0, compliance: 4.5, monitor: 6.0 };
const RING_Y = { safety: 0, compliance: 0.3, monitor: -0.3 };

function getControlPosition(q: string): THREE.Vector3 {
  const ctrl = CONTROLS.find((c) => c.q === q);
  if (!ctrl) return new THREE.Vector3(3, 0, 0);

  const ring = ctrl.ring;
  const radius = RING_RADII[ring];
  const y = RING_Y[ring];
  const controls = CONTROLS.filter((c) => c.ring === ring);
  const idx = controls.findIndex((c) => c.q === q);
  const angle = (idx / controls.length) * Math.PI * 2;

  return new THREE.Vector3(
    Math.cos(angle) * radius,
    y,
    Math.sin(angle) * radius,
  );
}

export default function ParticleStream() {
  const pointsRef = useRef<THREE.Points>(null!);
  const target = useSimStore((s) => s.activeParticleTarget);
  const color = useSimStore((s) => s.particleColor);

  const particles = useMemo(() => {
    const positions = new Float32Array(PARTICLE_COUNT * 3);
    const progress = new Float32Array(PARTICLE_COUNT);
    for (let i = 0; i < PARTICLE_COUNT; i++) {
      progress[i] = i / PARTICLE_COUNT;
    }
    return { positions, progress };
  }, []);

  useFrame(() => {
    if (!pointsRef.current) return;
    const mat = pointsRef.current.material as THREE.PointsMaterial;

    if (!target) {
      mat.opacity = Math.max(0, mat.opacity - 0.05);
      return;
    }

    mat.opacity = Math.min(0.9, mat.opacity + 0.1);
    mat.color.lerp(new THREE.Color(color), 0.15);

    const targetPos = getControlPosition(target);
    const origin = new THREE.Vector3(0, 0, 0);
    const positions = pointsRef.current.geometry.attributes.position;

    for (let i = 0; i < PARTICLE_COUNT; i++) {
      particles.progress[i] = (particles.progress[i] + 0.015 + Math.random() * 0.005) % 1;
      const t = particles.progress[i];

      // Curved path: origin → bezier midpoint → target
      const mid = new THREE.Vector3()
        .addVectors(origin, targetPos)
        .multiplyScalar(0.5)
        .add(new THREE.Vector3(
          Math.sin(i * 0.5) * 0.5,
          0.8 + Math.sin(i * 0.3) * 0.3,
          Math.cos(i * 0.5) * 0.5,
        ));

      const curve = new THREE.QuadraticBezierCurve3(origin, mid, targetPos);
      const point = curve.getPoint(t);

      // Small jitter for organic feel
      point.x += (Math.random() - 0.5) * 0.08;
      point.y += (Math.random() - 0.5) * 0.08;
      point.z += (Math.random() - 0.5) * 0.08;

      positions.setXYZ(i, point.x, point.y, point.z);
    }

    positions.needsUpdate = true;
  });

  return (
    <points ref={pointsRef}>
      <bufferGeometry>
        <bufferAttribute
          attach="attributes-position"
          args={[particles.positions, 3]}
        />
      </bufferGeometry>
      <pointsMaterial
        size={0.06}
        color="#22c55e"
        transparent
        opacity={0}
        sizeAttenuation
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </points>
  );
}
