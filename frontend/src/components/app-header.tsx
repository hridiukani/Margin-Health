import { Link } from '@tanstack/react-router';
import { ArrowUpRight, FlaskConical, PanelLeft, ChartNoAxesCombined } from 'lucide-react';

export function AppHeader() {
  return <header className="app-header">
    <Link to="/" className="brand" aria-label="Margin home"><span className="brand-mark"><span /><span /><span /></span>margin<span className="demo-tag">DEMO</span></Link>
    <nav aria-label="Main navigation">
      <Link to="/demo" activeOptions={{ exact: true, includeSearch: false }} activeProps={{ className: 'nav-link active' }} className="nav-link"><PanelLeft size={16} />Review</Link>
      <Link to="/demo/evaluation" activeProps={{ className: 'nav-link active' }} className="nav-link"><ChartNoAxesCombined size={16} />Evaluation</Link>
    </nav>
    <div className="safety-label"><FlaskConical size={14} /><span>Synthetic data, demo only, not for clinical or billing use</span></div>
    <span className="header-end" title="A frontend-only demonstration">Research preview <ArrowUpRight size={12} /></span>
  </header>;
}