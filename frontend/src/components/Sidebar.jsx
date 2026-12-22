import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Files,
  Upload,
  Scale,
  History,
  Settings,
} from 'lucide-react';
import { Brand } from './Navbar';
const links = [
  ['dashboard', 'Dashboard', LayoutDashboard],
  ['contracts', 'Contracts', Files],
  ['upload', 'Upload', Upload],
  ['analysis', 'Analysis', Scale],
  ['history', 'History', History],
  ['settings', 'Settings', Settings],
];
export default function Sidebar() {
  return (
    <aside>
      <Brand />
      <nav>
        {links.map(([path, label, Icon]) => (
          <NavLink key={path} aria-label={label} title={label} to={'/' + path}>
            <Icon />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
