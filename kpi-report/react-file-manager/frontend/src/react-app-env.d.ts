/// <reference types="react-scripts" />
/// <reference types="react" />
/// <reference types="react-dom" />

declare namespace NodeJS {
  interface ProcessEnv {
    NODE_ENV: 'development' | 'production' | 'test';
    PUBLIC_URL: string;
    REACT_APP_API_URL?: string;
  }
}

// Extend Window interface if needed
declare global {
  interface Window {
    // Add any global properties here if needed
  }
}