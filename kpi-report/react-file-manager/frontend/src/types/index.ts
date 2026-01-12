// API Response Types
export interface FileItem {
  name: string;
  size: number;
  date: string;
  path: string;
}

export interface FilesResponse {
  hourly: FileItem[];
  daily: FileItem[];
  totalFiles: number;
}

export interface SelectedFile {
  folder: string;
  name: string;
}

export interface SelectedFiles {
  [key: string]: SelectedFile;
}

export interface ApiError {
  error: string;
  details?: string;
}

export interface HealthResponse {
  status: 'healthy';
  timestamp: string;
  ftpConfig: {
    host: string;
    port: number;
    baseDir: string;
  };
}

// Pagination Types
export interface PaginationState {
  currentPage: number;
  itemsPerPage: number;
  totalItems: number;
  totalPages: number;
}

export interface PaginatedData<T> {
  data: T[];
  pagination: PaginationState;
}

export interface PaginationConfig {
  itemsPerPage: number;
  showPageNumbers: number; // Number of page buttons to show
}

export interface PaginationProps {
  currentPage: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  itemsPerPage: number;
  totalItems: number;
  onItemsPerPageChange?: (itemsPerPage: number) => void;
  className?: string;
}

// Component Props Types
export interface FileTableProps {
  folderName: string;
  folderFiles: FileItem[];
  icon: React.ReactNode;
  selectedFiles: SelectedFiles;
  onFileSelect: (folder: string, fileName: string, checked: boolean) => void;
  onSelectAllFolder: (folder: string, checked: boolean) => void;
  onDownloadFile: (folder: string, fileName: string) => void;
}

export interface StatCardProps {
  label: string;
  value: number;
}

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'success' | 'danger';
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
}

// API Endpoints
export type ApiEndpoints = {
  files: '/api/files';
  download: '/api/download/:folder/:filename';
  downloadMultiple: '/api/download-multiple';
  health: '/api/health';
};

// Environment Variables
export interface EnvConfig {
  NODE_ENV: 'development' | 'production' | 'test';
  API_BASE_URL?: string;
}