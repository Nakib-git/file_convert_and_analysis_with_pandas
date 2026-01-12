import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { FolderOpen } from 'lucide-react';

const Sidebar: React.FC = () => {
  const location = useLocation();

  const sidebarItems = [
    {
      id: 'files',
      label: 'File Manager', 
      icon: <FolderOpen size={20} />,
      path: '/files',
      active: location.pathname === '/files'
    }
  ];

  return (
    <div className="sidebar">
      <div className="sidebar-header">
        <div className="sidebar-brand">
          <FolderOpen size={24} />
          <span className="sidebar-title">FTP Manager</span>
        </div>
      </div>
      
      <nav className="sidebar-menu">
        {sidebarItems.map((item) => (
          <Link
            key={item.id}
            to={item.path}
            className={`sidebar-item ${item.active ? 'active' : ''}`}
          >
            <div className="sidebar-icon">{item.icon}</div>
            <span className="sidebar-label">{item.label}</span>
          </Link>
        ))}
      </nav>
    </div>
  );
};

export default Sidebar;