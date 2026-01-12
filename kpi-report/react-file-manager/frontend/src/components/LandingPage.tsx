import React from 'react';
import { Link } from 'react-router-dom';
import { 
  FolderOpen
} from 'lucide-react';

// Simple text-based icons
const CheckIcon = ({ size }: { size: number }) => (
  <span style={{ fontSize: size, fontWeight: 'bold', color: '#10b981' }}>✓</span>
);

const ArrowIcon = ({ size }: { size: number }) => (
  <span style={{ fontSize: size, fontWeight: 'bold' }}>→</span>
);

const ShieldIcon = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>🛡️</span>
);

const LandingPage: React.FC = () => {

  return (
    <div className="landing-page">
      {/* Hero Section */}
      <section className="hero">
        <div className="hero-content">
          <div className="hero-text">
            <h1 className="hero-title">
              Welcome to <span className="hero-highlight">FTP File Manager</span>
            </h1>
            <p className="hero-subtitle">
              Efficiently manage, browse, and download files from your FTP server 
              with our modern, TypeScript-powered file management solution.
            </p>
            
            <div className="hero-features">
              <div className="hero-feature">
                <CheckIcon size={20} />
                <span>Pagination Support</span>
              </div>
              <div className="hero-feature">
                <CheckIcon size={20} />
                <span>Bulk Downloads</span>
              </div>
            </div>
            
            <div className="hero-actions">
              <Link to="/files" className="btn btn-primary btn-large">
                <FolderOpen size={20} />
                Browse Files
                <ArrowIcon size={20} />
              </Link>
              
              <button className="btn btn-secondary btn-large">
                <ShieldIcon size={20} />
                Learn More
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="cta-section">
        <div className="container">
          <div className="cta-content">
            <h2 className="cta-title">Ready to Manage Your Files?</h2>
            <p className="cta-description">
              Start browsing your FTP server files with our powerful management interface
            </p>
            <Link to="/files" className="btn btn-primary btn-large">
              <FolderOpen size={20} />
              Get Started
              <ArrowIcon size={20} />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
};

export default LandingPage;