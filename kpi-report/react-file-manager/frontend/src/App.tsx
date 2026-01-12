import React from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import LandingPage from './components/LandingPage';
import ViewManagedFile from './components/ViewManagedFile';
import Sidebar from './components/Sidebar';

const App: React.FC = () => {
  return (
    <Router>
      <div className="App">
        <div className="app-layout">
          <Sidebar />
          <main className="main-content">
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/files" element={<ViewManagedFile />} />
            </Routes>
          </main>
        </div>
      </div>
    </Router>
  );
};

export default App;