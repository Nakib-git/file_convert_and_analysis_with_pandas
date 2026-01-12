// Utility functions for file management

/**
 * Format file size from bytes to human-readable format
 */
export const formatFileSize = (bytes: number): string => {
  if (!bytes) return 'N/A';
  const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
  if (bytes === 0) return '0 Bytes';
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  const formattedSize = Math.round(bytes / Math.pow(1024, i) * 100) / 100;
  return `${formattedSize} ${sizes[i]}`;
};

/**
 * Format file date to localized string
 */
export const formatFileDate = (dateString: string): string => {
  if (!dateString) return 'N/A';
  try {
    return new Date(dateString).toLocaleString();
  } catch {
    return dateString;
  }
};

/**
 * Generate timestamp for file names
 */
export const generateTimestamp = (): string => {
  return new Date().toISOString().slice(0, 19).replace(/[-:]/g, '');
};

/**
 * Download file blob to browser
 */
export const downloadBlob = (blob: Blob, filename: string): void => {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  window.URL.revokeObjectURL(url);
  document.body.removeChild(a);
};

/**
 * Validate file extension
 */
export const isValidFileExtension = (filename: string, allowedExtensions: string[]): boolean => {
  const extension = filename.split('.').pop()?.toLowerCase();
  return extension ? allowedExtensions.includes(extension) : false;
};

/**
 * Generate file key for selection tracking
 */
export const generateFileKey = (folder: string, filename: string): string => {
  return `${folder}/${filename}`;
};

/**
 * Parse file key back to folder and filename
 */
export const parseFileKey = (fileKey: string): { folder: string; filename: string } => {
  const [folder, ...filenameParts] = fileKey.split('/');
  return {
    folder,
    filename: filenameParts.join('/') // Handle filenames with slashes
  };
};

/**
 * Debounce function for search/filter inputs
 */
export const debounce = <T extends (...args: any[]) => any>(
  func: T,
  wait: number
): ((...args: Parameters<T>) => void) => {
  let timeout: NodeJS.Timeout;
  return (...args: Parameters<T>) => {
    clearTimeout(timeout);
    timeout = setTimeout(() => func.apply(null, args), wait);
  };
};

/**
 * API configuration
 */
export const getApiBaseUrl = (): string => {
  return process.env.NODE_ENV === 'production' 
    ? '/api' 
    : 'http://localhost:5000/api';
};

/**
 * Error message formatter
 */
export const formatErrorMessage = (error: unknown): string => {
  if (error instanceof Error) {
    return error.message;
  }
  if (typeof error === 'string') {
    return error;
  }
  return 'An unknown error occurred';
};

/**
 * Pagination utility functions
 */
export const calculatePagination = (
  totalItems: number,
  currentPage: number,
  itemsPerPage: number
) => {
  const totalPages = Math.ceil(totalItems / itemsPerPage);
  const validCurrentPage = Math.max(1, Math.min(currentPage, totalPages));
  const startIndex = (validCurrentPage - 1) * itemsPerPage;
  const endIndex = Math.min(startIndex + itemsPerPage, totalItems);
  
  return {
    currentPage: validCurrentPage,
    totalPages,
    startIndex,
    endIndex,
    hasNext: validCurrentPage < totalPages,
    hasPrev: validCurrentPage > 1,
    itemsPerPage,
    totalItems
  };
};

/**
 * Slice array data for pagination
 */
export const paginateArray = <T>(
  array: T[],
  currentPage: number,
  itemsPerPage: number
): T[] => {
  const { startIndex, endIndex } = calculatePagination(
    array.length,
    currentPage,
    itemsPerPage
  );
  return array.slice(startIndex, endIndex);
};

/**
 * Get page numbers array for pagination controls
 */
export const getPageNumbers = (
  currentPage: number,
  totalPages: number,
  maxVisible: number = 5
): number[] => {
  if (totalPages <= maxVisible) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }

  const half = Math.floor(maxVisible / 2);
  let start = Math.max(1, currentPage - half);
  let end = Math.min(totalPages, start + maxVisible - 1);

  if (end - start + 1 < maxVisible) {
    start = Math.max(1, end - maxVisible + 1);
  }

  return Array.from({ length: end - start + 1 }, (_, i) => start + i);
};