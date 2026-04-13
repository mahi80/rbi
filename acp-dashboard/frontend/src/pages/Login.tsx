import { useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../api/hooks/useAuth';

// AEGIS shield + hexagon SVG logo
const AegisLogo = () => (
  <svg viewBox="0 0 380 105" style={{ width: 260, color: '#1a1a1a' }}>
    <g transform="translate(5, 3)">
      <line x1="10" y1="5" x2="95" y2="5" stroke="currentColor" strokeWidth="4" strokeLinecap="square"/>
      <path d="M18 5 L18 55 C18 70, 30 82, 52 95 C74 82, 86 70, 86 55 L86 5"
            fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round"/>
      <polygon points="52,22 70,33 70,55 52,66 34,55 34,33"
               fill="none" stroke="currentColor" strokeWidth="1.2" opacity="0.45"/>
      <circle cx="52" cy="44" r="4.5" fill="currentColor"/>
      {[[52,22],[70,33],[70,55],[52,66],[34,55],[34,33]].map(([cx,cy],i) => (
        <g key={i}>
          <circle cx={cx} cy={cy} r="3" fill="currentColor"/>
          <line x1="52" y1="44" x2={cx} y2={cy} stroke="currentColor" strokeWidth="1.3"/>
        </g>
      ))}
    </g>
    <text x="120" y="55" fontFamily="system-ui" fontSize="46" fontWeight="900" letterSpacing="16" fill="currentColor">AEGIS</text>
    <line x1="120" y1="66" x2="365" y2="66" stroke="currentColor" strokeWidth="2"/>
    <text x="122" y="84" fontFamily="system-ui" fontSize="11" letterSpacing="5" fill="currentColor" opacity="0.45">AI GOVERNANCE · RUNTIME ENFORCEMENT</text>
  </svg>
);

// Google icon
const GoogleIcon = () => (
  <svg viewBox="0 0 24 24" style={{ width: 20, height: 20 }}>
    <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z"/>
    <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
    <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
    <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
  </svg>
);

// Microsoft icon
const MsIcon = () => (
  <svg viewBox="0 0 21 21" style={{ width: 20, height: 20 }}>
    <rect x="1" y="1" width="9" height="9" fill="#f25022"/><rect x="11" y="1" width="9" height="9" fill="#7fba00"/>
    <rect x="1" y="11" width="9" height="9" fill="#00a4ef"/><rect x="11" y="11" width="9" height="9" fill="#ffb900"/>
  </svg>
);

// D3 controls visualization data
const frameworks = [
  { id: 'rbi', name: 'RBI FREE-AI', short: 'RBI', color: '#f97316', country: 'India' },
  { id: 'eu', name: 'EU AI Act', short: 'EU', color: '#3b82f6', country: 'Europe' },
  { id: 'uk', name: 'UK Framework', short: 'UK', color: '#ef4444', country: 'United Kingdom' },
  { id: 'nist', name: 'US NIST AI RMF', short: 'US', color: '#06b6d4', country: 'United States' },
  { id: 'iso', name: 'ISO 42001', short: 'ISO', color: '#22c55e', country: 'International' },
];

const controlsData = [
  { id: 'c1', shortName: 'Model Gov', name: 'Model Governance', acp: 'Q3, Q16', rbi: 'Model Inventory, AI Register', eu: 'Technical Documentation', uk: 'Appropriate transparency', nist: 'Legal reqs, Purpose documented', iso: 'AI system docs' },
  { id: 'c2', shortName: 'Fairness', name: 'Bias & Fairness', acp: 'Q14, Q7', rbi: 'Bias Detection, Fairness', eu: 'Bias examination', uk: 'Fairness principle', nist: 'Bias identification', iso: 'Bias assessment' },
  { id: 'c3', shortName: 'Oversight', name: 'Human Oversight', acp: 'Q6, Q1, Q12', rbi: 'Kill Switch, Fallback', eu: 'Human Oversight', uk: 'Contestability', nist: 'Accountability', iso: 'Human oversight' },
  { id: 'c4', shortName: 'Privacy', name: 'Data Privacy', acp: 'Q8, Q19, Q18', rbi: 'Data Lifecycle', eu: 'Data Governance, GDPR', uk: 'UK GDPR, DPIA', nist: 'Data quality, Privacy', iso: 'Data provenance' },
  { id: 'c5', shortName: 'Security', name: 'Cybersecurity', acp: 'Q23, Q8', rbi: 'Prompt Injection, Red Team', eu: 'Accuracy & Robustness', uk: 'NCSC AI Guidelines', nist: 'Threat modeling', iso: 'AI security' },
  { id: 'c6', shortName: 'Transparency', name: 'Transparency', acp: 'Q15, Q4', rbi: 'Explainability', eu: 'Right to explanation', uk: 'Appropriate transparency', nist: 'Explainability', iso: 'Communication' },
  { id: 'c7', shortName: 'Incidents', name: 'Incident Reporting', acp: 'Q4, Q10', rbi: 'Incident Definition', eu: 'Serious incident (15d)', uk: 'Incident reporting', nist: 'Incident plan', iso: 'Incident response' },
  { id: 'c8', shortName: 'Audit', name: 'Audit & Assurance', acp: 'Q4, Q13', rbi: 'Audit types', eu: 'Quality Mgmt', uk: 'AI audit framework', nist: 'Audit plan', iso: 'Internal audit' },
  { id: 'c9', shortName: 'Consumer', name: 'Consumer Protection', acp: 'Q19, Q15', rbi: 'AI Disclosure, Grievance', eu: 'Decision rights', uk: 'Consumer Duty', nist: 'Stakeholder engagement', iso: 'Complaints' },
  { id: 'c10', shortName: 'Risk', name: 'Risk Categorization', acp: 'Q6, Q7', rbi: 'Risk Categorisation', eu: 'High-risk classification', uk: 'Context-dependent', nist: 'Risk mapping', iso: 'Risk assessment' },
  { id: 'c11', shortName: 'Vendor', name: 'Vendor / Third-Party', acp: 'Q16, Q20', rbi: 'Dependency Mapping', eu: 'Distributor obligations', uk: 'Third-party risk', nist: 'Supply chain', iso: 'Supplier mgmt' },
  { id: 'c12', shortName: 'Monitoring', name: 'Continuous Monitoring', acp: 'Q10, Q22', rbi: 'Performance Monitoring', eu: 'Post-market monitoring', uk: 'Outcomes monitoring', nist: 'Continuous', iso: 'Monitoring' },
  { id: 'c13', shortName: 'Cost', name: 'Cost Control', acp: 'Q11', rbi: 'Not explicit', eu: 'Not addressed', uk: 'Not addressed', nist: 'Not addressed', iso: 'Resource mgmt' },
  { id: 'c14', shortName: 'Multi-Agent', name: 'Multi-Agent', acp: 'Q24, Q5', rbi: 'A2A Coverage', eu: 'A2A misuse', uk: 'Not yet addressed', nist: 'System interaction', iso: 'Not yet addressed' },
];

function D3Visualization() {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    // Dynamically load d3
    const script = document.createElement('script');
    script.src = 'https://d3js.org/d3.v7.min.js';
    script.onload = () => initD3(containerRef.current!);
    document.head.appendChild(script);
    return () => { script.remove(); };
  }, []);

  return (
    <>
      <div style={{ textAlign: 'center', marginBottom: 16, position: 'relative', zIndex: 1 }}>
        <h2 style={{ fontSize: 14, fontWeight: 600, letterSpacing: 3, color: '#888880', textTransform: 'uppercase' as const }}>
          Governance Controls Framework
        </h2>
      </div>
      <div ref={containerRef} style={{ position: 'relative', zIndex: 1 }} />
      <div style={{ textAlign: 'center', marginTop: 12, fontSize: 12, color: '#888880', animation: 'pulse-hint 2s ease-in-out infinite' }}>
        Click a framework to explore controls
      </div>
      <div id="login-tooltip" style={{
        position: 'absolute', padding: '10px 14px', background: '#fff', border: '1px solid #d8d8d0',
        borderRadius: 8, fontSize: 12, pointerEvents: 'none' as const, opacity: 0, transition: 'opacity 0.2s',
        maxWidth: 280, zIndex: 100, boxShadow: '0 4px 20px rgba(0,0,0,0.1)',
      }} />
    </>
  );
}

function initD3(container: HTMLElement) {
  const d3 = (window as any).d3;
  if (!d3) return;

  const W = container.parentElement!.clientWidth - 20;
  const H = window.innerHeight - 80;
  const centerX = W / 2, centerY = H / 2;

  const svg = d3.select(container).append('svg').attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`);
  const defs = svg.append('defs');
  const filter = defs.append('filter').attr('id', 'glow');
  filter.append('feGaussianBlur').attr('stdDeviation', '3').attr('result', 'blur');
  filter.append('feMerge').selectAll('feMergeNode').data(['blur', 'SourceGraphic']).enter().append('feMergeNode').attr('in', (d: string) => d);
  defs.append('marker').attr('id', 'arrow').attr('viewBox', '0 0 10 6').attr('refX', 10).attr('refY', 3)
    .attr('markerWidth', 8).attr('markerHeight', 6).attr('orient', 'auto')
    .append('path').attr('d', 'M0,0 L10,3 L0,6').attr('fill', '#b0b0a8');
  defs.append('marker').attr('id', 'arrow-ctrl').attr('viewBox', '0 0 10 6').attr('refX', 10).attr('refY', 3)
    .attr('markerWidth', 7).attr('markerHeight', 5).attr('orient', 'auto')
    .append('path').attr('d', 'M0,0 L10,3 L0,6').attr('fill', '#b0b0a8');

  const tooltip = document.getElementById('login-tooltip')!;
  let activeFramework: string | null = null;
  const fwRadius = Math.min(W, H) * 0.30;
  const nodes: any[] = [{ id: 'center', name: 'AEGIS', type: 'center', r: 52, x: centerX, y: centerY, fx: centerX, fy: centerY, color: '#6366f1' }];
  const links: any[] = [];

  frameworks.forEach((fw, i) => {
    const angle = (i / frameworks.length) * Math.PI * 2 - Math.PI / 2;
    nodes.push({ id: fw.id, name: fw.short, fullName: fw.name, type: 'framework', r: 40, color: fw.color, country: fw.country,
      x: centerX + Math.cos(angle) * fwRadius, y: centerY + Math.sin(angle) * fwRadius });
    links.push({ source: 'center', target: fw.id });
  });

  const simulation = d3.forceSimulation(nodes)
    .force('link', d3.forceLink(links).id((d: any) => d.id).distance(fwRadius).strength(0.3))
    .force('charge', d3.forceManyBody().strength(-150))
    .force('center', d3.forceCenter(centerX, centerY))
    .force('collision', d3.forceCollide().radius((d: any) => d.r + 4))
    .alphaDecay(0.02);

  const linkGroup = svg.append('g');
  let linkEls = linkGroup.selectAll('line').data(links).enter().append('line')
    .attr('stroke', '#c8c8c0').attr('stroke-width', 1.5).attr('stroke-dasharray', '4,4').attr('marker-end', 'url(#arrow)');

  const clipLine = (sx: number, sy: number, tx: number, ty: number, sr: number, tr: number) => {
    const dx = tx - sx, dy = ty - sy, dist = Math.sqrt(dx * dx + dy * dy) || 1;
    const ux = dx / dist, uy = dy / dist;
    return { x1: sx + ux * sr, y1: sy + uy * sr, x2: tx - ux * (tr + 4), y2: ty - uy * (tr + 4) };
  };

  const nodeGroup = svg.append('g');
  let nodeEls = nodeGroup.selectAll('g').data(nodes, (d: any) => d.id).enter().append('g')
    .attr('cursor', (d: any) => d.type === 'framework' ? 'pointer' : 'default')
    .call(d3.drag().on('start', dragStart).on('drag', dragged).on('end', dragEnd));

  nodeEls.append('circle').attr('r', (d: any) => d.r)
    .attr('fill', (d: any) => d.color + (d.type === 'center' ? '15' : '12'))
    .attr('stroke', (d: any) => d.color).attr('stroke-width', (d: any) => d.type === 'center' ? 2.5 : 2)
    .attr('filter', (d: any) => d.type === 'center' ? 'url(#glow)' : null);

  nodeEls.append('text').attr('text-anchor', 'middle').attr('dy', '0.35em')
    .attr('font-size', (d: any) => d.type === 'center' ? '18px' : '14px')
    .attr('font-weight', '700').attr('fill', (d: any) => d.color)
    .attr('letter-spacing', (d: any) => d.type === 'center' ? '3px' : '1px')
    .text((d: any) => d.name);

  nodeEls.filter((d: any) => d.type === 'framework').append('text')
    .attr('text-anchor', 'middle').attr('dy', '1.8em').attr('font-size', '9px').attr('fill', '#71717a')
    .text((d: any) => d.country);

  nodeEls.filter((d: any) => d.type === 'framework')
    .on('click', function(_event: any, d: any) { _event.stopPropagation(); toggleFramework(d); })
    .on('mouseenter', function(ev: any, d: any) { d3.select(ev.currentTarget).select('circle').transition().duration(200).attr('r', d.r + 4).attr('fill', d.color + '22'); })
    .on('mouseleave', function(ev: any, d: any) { d3.select(ev.currentTarget).select('circle').transition().duration(200).attr('r', d.r).attr('fill', d.color + '12'); });

  simulation.on('tick', () => {
    nodes.forEach(d => { if (!d.fx) d.x = Math.max(d.r + 5, Math.min(W - d.r - 5, d.x)); if (!d.fy) d.y = Math.max(d.r + 5, Math.min(H - d.r - 5, d.y)); });
    linkEls.each(function(d: any, i: number, elems: any) { const c = clipLine(d.source.x, d.source.y, d.target.x, d.target.y, d.source.r, d.target.r); d3.select(elems[i]).attr('x1', c.x1).attr('y1', c.y1).attr('x2', c.x2).attr('y2', c.y2); });
    nodeEls.attr('transform', (d: any) => `translate(${d.x},${d.y})`);
  });

  function dragStart(event: any, d: any) { if (!event.active) simulation.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y; }
  function dragged(event: any, d: any) { d.fx = event.x; d.fy = event.y; }
  function dragEnd(event: any, d: any) { if (!event.active) simulation.alphaTarget(0); if (d.type !== 'center') { d.fx = null; d.fy = null; } }

  function toggleFramework(fw: any) {
    if (activeFramework === fw.id) { removeControlNodes(); activeFramework = null; return; }
    removeControlNodes();
    activeFramework = fw.id;
    const fwNode = nodes.find((n: any) => n.id === fw.id);
    const ctrlR = Math.min(W, H) * 0.32;
    controlsData.forEach((ctrl: any, i) => {
      const angle = (i / controlsData.length) * Math.PI * 2 - Math.PI / 2;
      const detail = ctrl[fw.id as keyof typeof ctrl] || '—';
      const nn = { id: `ctrl-${ctrl.id}`, name: ctrl.name, shortName: ctrl.shortName, fullName: ctrl.name, type: 'control', r: 32, color: fw.color,
        x: fwNode.x + Math.cos(angle) * ctrlR, y: fwNode.y + Math.sin(angle) * ctrlR, acp: ctrl.acp, detail };
      nodes.push(nn);
      links.push({ source: fw.id, target: nn.id });
    });
    updateGraph(); simulation.alpha(0.5).restart();
  }

  function removeControlNodes() {
    for (let i = nodes.length - 1; i >= 0; i--) if (nodes[i].type === 'control') nodes.splice(i, 1);
    for (let i = links.length - 1; i >= 0; i--) { const t = typeof links[i].target === 'object' ? links[i].target.id : links[i].target; if (t.startsWith('ctrl-')) links.splice(i, 1); }
    updateGraph(); simulation.alpha(0.3).restart();
  }

  function updateGraph() {
    linkEls = linkGroup.selectAll('line').data(links, (d: any) => { const s = typeof d.source === 'object' ? d.source.id : d.source; const t = typeof d.target === 'object' ? d.target.id : d.target; return s + '-' + t; });
    linkEls.exit().transition().duration(200).attr('stroke-opacity', 0).remove();
    linkEls = linkEls.enter().append('line')
      .attr('stroke', (d: any) => { const tgt = typeof d.target === 'object' ? d.target : nodes.find(n => n.id === d.target); return tgt?.type === 'control' ? tgt.color + '55' : '#c8c8c0'; })
      .attr('stroke-width', 1).attr('stroke-dasharray', '3,3').attr('marker-end', 'url(#arrow-ctrl)').merge(linkEls);

    nodeEls = nodeGroup.selectAll('g').data(nodes, (d: any) => d.id);
    nodeEls.exit().transition().duration(200).attr('opacity', 0).remove();
    const enter = nodeEls.enter().append('g')
      .attr('cursor', (d: any) => d.type !== 'center' ? 'pointer' : 'default').attr('opacity', 0)
      .call(d3.drag().on('start', dragStart).on('drag', dragged).on('end', dragEnd));
    enter.transition().duration(300).attr('opacity', 1);

    enter.filter((d: any) => d.type === 'control').each(function(d: any, i: number, elems: any) {
      const g = d3.select(elems[i]);
      g.append('circle').attr('r', d.r).attr('fill', d.color + '15').attr('stroke', d.color + '77').attr('stroke-width', 1.5);
      g.append('text').attr('text-anchor', 'middle').attr('dy', '0.35em').attr('font-size', '10px').attr('font-weight', '700').attr('fill', d.color).text(d.shortName);
    });

    enter.filter((d: any) => d.type === 'control')
      .on('mouseenter', function(event: any, d: any) {
        tooltip.innerHTML = `<div style="font-weight:700;color:${d.color};margin-bottom:4px">${d.fullName}</div><div>ACP: ${d.acp}</div><div>${d.detail}</div>`;
        tooltip.style.opacity = '1'; tooltip.style.left = (event.pageX + 12) + 'px'; tooltip.style.top = (event.pageY - 20) + 'px';
        d3.select(event.currentTarget).select('circle').transition().duration(150).attr('r', d.r + 3);
      })
      .on('mousemove', function(event: any) { tooltip.style.left = (event.pageX + 12) + 'px'; tooltip.style.top = (event.pageY - 20) + 'px'; })
      .on('mouseleave', function(ev: any, d: any) { tooltip.style.opacity = '0'; d3.select(ev.currentTarget).select('circle').transition().duration(150).attr('r', d.r); });

    enter.filter((d: any) => d.type === 'framework')
      .on('click', function(e: any, d: any) { e.stopPropagation(); toggleFramework(d); })
      .on('mouseenter', function(ev: any, d: any) { d3.select(ev.currentTarget).select('circle').transition().duration(200).attr('r', d.r + 4).attr('fill', d.color + '22'); })
      .on('mouseleave', function(ev: any, d: any) { d3.select(ev.currentTarget).select('circle').transition().duration(200).attr('r', d.r).attr('fill', d.color + '12'); });

    nodeEls = enter.merge(nodeEls);
    simulation.nodes(nodes); simulation.force('link').links(links);
  }

  svg.on('click', () => { if (activeFramework) { removeControlNodes(); activeFramework = null; } });
}

export default function Login() {
  const [params] = useSearchParams();
  const error = params.get('error');
  const { data: auth } = useAuth();

  // If already authenticated, redirect to dashboard
  useEffect(() => {
    if (auth?.authenticated) {
      window.location.href = '/';
    }
  }, [auth]);

  return (
    <div style={{ display: 'flex', minHeight: '100vh', background: '#f5f5f0', fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif", color: '#1a1a1a' }}>
      {/* Left: D3 Visualization */}
      <div style={{
        flex: 6, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
        padding: 30, position: 'relative', overflow: 'hidden',
        background: 'linear-gradient(135deg, #f5f5f0 0%, #eeeee8 50%, #f5f5f0 100%)',
      }}>
        <D3Visualization />
      </div>

      {/* Right: Login Card */}
      <div style={{
        flex: 4, minWidth: 380, maxWidth: 480, display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: 40, borderLeft: '1px solid #e0e0d8', background: '#fff',
      }}>
        <div style={{ width: '100%', textAlign: 'center' }}>
          <div style={{ marginBottom: 32 }}><AegisLogo /></div>

          {error && (
            <div style={{ background: 'rgba(239,68,68,0.12)', border: '1px solid rgba(239,68,68,0.3)', color: '#ef4444', borderRadius: 8, padding: '12px 16px', fontSize: 13, marginBottom: 20 }}>
              {error === 'unauthorized' ? 'Access denied. Your account is not authorized to use this dashboard.' : 'Authentication failed. Please try again.'}
            </div>
          )}

          <a href="/auth/google" style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, width: '100%', padding: '14px 20px',
            borderRadius: 10, fontSize: 15, fontWeight: 600, cursor: 'pointer', textDecoration: 'none', marginBottom: 14,
            background: '#fff', color: '#1f1f1f', border: '1px solid #dadce0',
          }}>
            <GoogleIcon /> Sign in with Google
          </a>

          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, width: '100%', padding: '14px 20px',
            borderRadius: 10, fontSize: 15, fontWeight: 600, marginBottom: 14,
            background: '#2f2f2f', color: '#fff', border: '1px solid #3f3f3f', opacity: 0.45,
          }}>
            <MsIcon /> Sign in with Microsoft
            <span style={{ fontSize: 10, fontWeight: 700, letterSpacing: 1, background: 'rgba(74,74,66,0.1)', color: '#6b6b60', padding: '2px 8px', borderRadius: 4, marginLeft: 8 }}>ENTERPRISE</span>
          </div>

          <div style={{ marginTop: 32, fontSize: 12, color: '#888880' }}>
            <p>24 Controls | 6 Frameworks | Runtime Enforcement</p>
          </div>
        </div>
      </div>

      <style>{`@keyframes pulse-hint { 0%,100% { opacity: 0.5; } 50% { opacity: 1; } }`}</style>
    </div>
  );
}
