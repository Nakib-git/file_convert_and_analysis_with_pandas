import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { FolderOpen } from 'lucide-react';

// Simple home icon
const HomeIcon = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>🏠</span>
);

// Simple settings icon
const SettingsIcon = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>⚙️</span>
);

const Navigation: React.FC = () => {
  const location = useLocation();

  const navItems = [
    {
      path: '/',
      label: 'Home',
      icon: <HomeIcon size={20} />
    },
    {
      path: '/files',
      label: 'File Manager',
      icon: <FolderOpen size={20} />
    }
  ];

  return (
    <nav className="navigation">
      <div className="nav-container">
        <div className="nav-brand">
          <FolderOpen size={24} />
          <span className="nav-title">FTP File Manager</span>
        </div>
        
        <div className="nav-menu">
          {navItems.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              className={`nav-link ${
                location.pathname === item.path ? 'active' : ''
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </Link>
          ))}
        </div>
        
        <div className="nav-actions">
          <button className="nav-btn" title="Settings">
            <SettingsIcon size={20} />
          </button>
        </div>
      </div>
    </nav>
  );
};

export default Navigation;