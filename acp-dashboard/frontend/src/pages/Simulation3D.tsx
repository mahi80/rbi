/**
 * Simulation3D page — full-screen 3D governance simulation.
 * Shows an agent orb surrounded by 32 control orbs in orbital rings.
 * 4 scenario buttons demonstrate what happens when controls fire.
 */
import SimulationScene from '../components/simulation/SimulationScene';
import StatusHUD from '../components/simulation/StatusHUD';

export default function Simulation3D() {
  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', overflow: 'hidden' }}>
      <SimulationScene />
      <StatusHUD />
    </div>
  );
}
