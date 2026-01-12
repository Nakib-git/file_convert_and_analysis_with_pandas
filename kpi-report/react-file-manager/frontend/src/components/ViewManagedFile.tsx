import React, { useState, useEffect, ChangeEvent } from 'react';
import { 
  Download, 
  RefreshCw, 
  File, 
  Clock, 
  Calendar,
  CheckSquare,
  Square,
  Archive,
  FolderOpen
} from 'lucide-react';
import { 
  FileItem, 
  FilesResponse, 
  SelectedFiles, 
  ApiError,
  PaginationState 
} from '../types';
import { 
  formatFileSize, 
  formatFileDate, 
  generateTimestamp, 
  downloadBlob, 
  getApiBaseUrl,
  formatErrorMessage,
  paginateArray 
} from '../utils';
import Pagination from './Pagination';

const API_BASE_URL = getApiBaseUrl();

const ViewManagedFile: React.FC = () => {
  const [files, setFiles] = useState<FilesResponse>({ hourly: [], daily: [], totalFiles: 0 });
  const [selectedFiles, setSelectedFiles] = useState<SelectedFiles>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<boolean>(false);
  
  // Date filtering state
  const [fromDate, setFromDate] = useState<string>('');
  const [toDate, setToDate] = useState<string>('');
  const [isFiltering, setIsFiltering] = useState<boolean>(false);
  
  // Pagination state
  const [hourlyPagination, setHourlyPagination] = useState<PaginationState>({
    currentPage: 1,
    itemsPerPage: 10,
    totalItems: 0,
    totalPages: 0
  });
  
  const [dailyPagination, setDailyPagination] = useState<PaginationState>({
    currentPage: 1,
    itemsPerPage: 10,
    totalItems: 0,
    totalPages: 0
  });

  // Fetch files from backend
  const fetchFiles = async (fromDateFilter?: string, toDateFilter?: string, limit: number = 10): Promise<void> => {
    try {
      setLoading(true);
      setError(null);
      
      // Build query parameters
      const queryParams = new URLSearchParams();
      
      if (fromDateFilter && toDateFilter) {
        queryParams.append('fromDate', fromDateFilter);
        queryParams.append('toDate', toDateFilter);
      } else if (!fromDateFilter && !toDateFilter && !isFiltering) {
        // Default: first 10 rows only
        queryParams.append('limit', limit.toString());
      }
      // If filtering without date, get all data (no limit parameter)
      
      const url = `${API_BASE_URL}/files${queryParams.toString() ? `?${queryParams.toString()}` : ''}`;
      const response = await fetch(url);
      
      if (!response.ok) {
        const errorData: ApiError = await response.json();
        throw new Error(errorData.error || 'Failed to fetch files');
      }
      
      const data: FilesResponse = await response.json();
      setFiles(data);
      
      // Update pagination states
      setHourlyPagination(prev => ({
        ...prev,
        totalItems: data.hourly.length,
        totalPages: Math.ceil(data.hourly.length / prev.itemsPerPage)
      }));
      
      setDailyPagination(prev => ({
        ...prev,
        totalItems: data.daily.length,
        totalPages: Math.ceil(data.daily.length / prev.itemsPerPage)
      }));
      
      // Clear selections when new files are loaded
      setSelectedFiles({});
      
    } catch (err) {
      console.error('Error fetching files:', err);
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  // Load files on component mount
  useEffect(() => {
    fetchFiles();
  }, []);
  
  // Pagination handlers
  const handleHourlyPageChange = (page: number): void => {
    setHourlyPagination(prev => ({ ...prev, currentPage: page }));
  };
  
  const handleDailyPageChange = (page: number): void => {
    setDailyPagination(prev => ({ ...prev, currentPage: page }));
  };
  
  const handleItemsPerPageChange = (folder: 'hourly' | 'daily', itemsPerPage: number): void => {
    if (folder === 'hourly') {
      setHourlyPagination(prev => ({
        ...prev,
        itemsPerPage,
        currentPage: 1,
        totalPages: Math.ceil(prev.totalItems / itemsPerPage)
      }));
    } else {
      setDailyPagination(prev => ({
        ...prev,
        itemsPerPage,
        currentPage: 1,
        totalPages: Math.ceil(prev.totalItems / itemsPerPage)
      }));
    }
  };

  // Handle date filter
  const handleDateFilter = async (): Promise<void> => {
    if (!fromDate || !toDate) {
      setError('Please select both from and to dates');
      return;
    }
    
    if (new Date(fromDate) > new Date(toDate)) {
      setError('From date cannot be greater than to date');
      return;
    }
    
    setIsFiltering(true);
    await fetchFiles(fromDate, toDate);
    setHourlyPagination(prev => ({ ...prev, currentPage: 1 }));
    setDailyPagination(prev => ({ ...prev, currentPage: 1 }));
  };
  
  // Clear date filter
  const handleClearFilter = async (): Promise<void> => {
    setFromDate('');
    setToDate('');
    setIsFiltering(false);
    setError(null);
    await fetchFiles(); // Fetch default first 10 rows
    setHourlyPagination(prev => ({ ...prev, currentPage: 1 }));
    setDailyPagination(prev => ({ ...prev, currentPage: 1 }));
  };
  
  // Load all data without date filter
  const handleShowAll = async (): Promise<void> => {
    setFromDate('');
    setToDate('');
    setIsFiltering(true); // Mark as filtering to get all data
    setError(null);
    await fetchFiles(); // Fetch all data without limit
    setHourlyPagination(prev => ({ ...prev, currentPage: 1 }));
    setDailyPagination(prev => ({ ...prev, currentPage: 1 }));
  };

  // Handle refresh - reset to default view
  const handleRefresh = async (): Promise<void> => {
    setFromDate('');
    setToDate('');
    setIsFiltering(false);
    setError(null);
    await fetchFiles(); // Fetch default first 10 rows
    setHourlyPagination(prev => ({ ...prev, currentPage: 1 }));
    setDailyPagination(prev => ({ ...prev, currentPage: 1 }));
  };
  
  // Get paginated file data
  const getPaginatedFiles = (folderFiles: FileItem[], pagination: PaginationState): FileItem[] => {
    return paginateArray(folderFiles, pagination.currentPage, pagination.itemsPerPage);
  };

  // Handle individual file selection
  const handleFileSelect = (folder: string, fileName: string, checked: boolean): void => {
    const fileKey = `${folder}/${fileName}`;
    setSelectedFiles(prev => {
      if (checked) {
        return { ...prev, [fileKey]: { folder, name: fileName } };
      } else {
        const { [fileKey]: removed, ...rest } = prev;
        return rest;
      }
    });
  };

  // Handle select all for a folder (current page only)
  const handleSelectAllFolder = (folder: string, checked: boolean): void => {
    const folderFiles = files[folder.toLowerCase() as keyof Pick<FilesResponse, 'hourly' | 'daily'>] || [];
    const pagination = folder === 'Hourly' ? hourlyPagination : dailyPagination;
    const paginatedFiles = getPaginatedFiles(folderFiles, pagination);
    
    setSelectedFiles(prev => {
      let newSelected = { ...prev };
      
      if (checked) {
        paginatedFiles.forEach(file => {
          const fileKey = `${folder}/${file.name}`;
          newSelected[fileKey] = { folder, name: file.name };
        });
      } else {
        paginatedFiles.forEach(file => {
          const fileKey = `${folder}/${file.name}`;
          delete newSelected[fileKey];
        });
      }
      
      return newSelected;
    });
  };

  // Handle select all files
  const handleSelectAll = (checked: boolean): void => {
    if (checked) {
      const allFiles: SelectedFiles = {};
      
      files.hourly.forEach(file => {
        const fileKey = `Hourly/${file.name}`;
        allFiles[fileKey] = { folder: 'Hourly', name: file.name };
      });
      
      files.daily.forEach(file => {
        const fileKey = `Daily/${file.name}`;
        allFiles[fileKey] = { folder: 'Daily', name: file.name };
      });
      
      setSelectedFiles(allFiles);
    } else {
      setSelectedFiles({});
    }
  };
  
  // Handle select all hourly files
  const handleSelectAllHourly = (checked: boolean): void => {
    setSelectedFiles(prev => {
      let newSelected = { ...prev };
      
      if (checked) {
        files.hourly.forEach(file => {
          const fileKey = `Hourly/${file.name}`;
          newSelected[fileKey] = { folder: 'Hourly', name: file.name };
        });
      } else {
        files.hourly.forEach(file => {
          const fileKey = `Hourly/${file.name}`;
          delete newSelected[fileKey];
        });
      }
      
      return newSelected;
    });
  };
  
  // Handle select all daily files
  const handleSelectAllDaily = (checked: boolean): void => {
    setSelectedFiles(prev => {
      let newSelected = { ...prev };
      
      if (checked) {
        files.daily.forEach(file => {
          const fileKey = `Daily/${file.name}`;
          newSelected[fileKey] = { folder: 'Daily', name: file.name };
        });
      } else {
        files.daily.forEach(file => {
          const fileKey = `Daily/${file.name}`;
          delete newSelected[fileKey];
        });
      }
      
      return newSelected;
    });
  };

  // Download single file
  const downloadFile = async (folder: string, fileName: string): Promise<void> => {
    try {
      const response = await fetch(`${API_BASE_URL}/download/${folder}/${fileName}`);
      
      if (!response.ok) {
        const errorData: ApiError = await response.json();
        throw new Error(errorData.error || 'Download failed');
      }
      
      // Create blob and download
      const blob = await response.blob();
      downloadBlob(blob, fileName);
      
    } catch (err) {
      console.error('Download error:', err);
      alert(`Download failed: ${formatErrorMessage(err)}`);
    }
  };

  // Download multiple files as zip
  const downloadMultipleFiles = async (): Promise<void> => {
    if (Object.keys(selectedFiles).length === 0) {
      alert('Please select files to download');
      return;
    }

    try {
      setDownloading(true);
      
      const filesToDownload = Object.values(selectedFiles);
      
      const response = await fetch(`${API_BASE_URL}/download-multiple`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ files: filesToDownload }),
      });
      
      if (!response.ok) {
        const errorData: ApiError = await response.json();
        throw new Error(errorData.error || 'Download failed');
      }
      
      // Create blob and download zip
      const blob = await response.blob();
      const zipFilename = `csv_files_${generateTimestamp()}.zip`;
      downloadBlob(blob, zipFilename);
      
    } catch (err) {
      console.error('Multiple download error:', err);
      alert(`Download failed: ${formatErrorMessage(err)}`);
    } finally {
      setDownloading(false);
    }
  };

  // Check if folder (current page) is fully selected
  const isFolderSelected = (folder: string): boolean => {
    const folderFiles = files[folder.toLowerCase() as keyof Pick<FilesResponse, 'hourly' | 'daily'>] || [];
    const pagination = folder === 'Hourly' ? hourlyPagination : dailyPagination;
    const paginatedFiles = getPaginatedFiles(folderFiles, pagination);
    return paginatedFiles.length > 0 && paginatedFiles.every(file => 
      selectedFiles[`${folder}/${file.name}`]
    );
  };
  
  // Check if all hourly files are selected
  const isAllHourlySelected = (): boolean => {
    return files.hourly.length > 0 && files.hourly.every(file => 
      selectedFiles[`Hourly/${file.name}`]
    );
  };
  
  // Check if all daily files are selected
  const isAllDailySelected = (): boolean => {
    return files.daily.length > 0 && files.daily.every(file => 
      selectedFiles[`Daily/${file.name}`]
    );
  };

  // Check if any files are selected
  const hasSelectedFiles = Object.keys(selectedFiles).length > 0;
  const totalFiles = files.hourly.length + files.daily.length;
  const selectedCount = Object.keys(selectedFiles).length;
  const allSelected = hasSelectedFiles && selectedCount === totalFiles && totalFiles > 0;

  // Render file table for a folder
  const renderFileTable = (folderName: string, folderFiles: FileItem[], icon: React.ReactNode) => {
    const pagination = folderName === 'Hourly' ? hourlyPagination : dailyPagination;
    const paginatedFiles = getPaginatedFiles(folderFiles, pagination);
    const onPageChange = folderName === 'Hourly' ? handleHourlyPageChange : handleDailyPageChange;
    const onItemsPerPageChange = (itemsPerPage: number) => 
      handleItemsPerPageChange(folderName.toLowerCase() as 'hourly' | 'daily', itemsPerPage);
    
    if (!folderFiles || folderFiles.length === 0) {
      return (
        <div className="empty-state">
          <File />
          <p>No files found in {folderName} folder</p>
        </div>
      );
    }

    const isFolderFullySelected = isFolderSelected(folderName);

    return (
      <div className="file-table-container">
        <table className="file-table">
          <thead>
            <tr>
              <th>
                <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                  <input
                    type="checkbox"
                    className="checkbox"
                    checked={isFolderFullySelected}
                    onChange={(e: ChangeEvent<HTMLInputElement>) => handleSelectAllFolder(folderName, e.target.checked)}
                  />
                  Select Page ({paginatedFiles.length})
                </label>
              </th>
              <th>File Name</th>
              <th>Size</th>
              <th>Date Modified</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {paginatedFiles.map((file) => {
              const fileKey = `${folderName}/${file.name}`;
              const isSelected = !!selectedFiles[fileKey];
              
              return (
                <tr key={file.name}>
                  <td>
                    <input
                      type="checkbox"
                      className="checkbox"
                      checked={isSelected}
                      onChange={(e: ChangeEvent<HTMLInputElement>) => handleFileSelect(folderName, file.name, e.target.checked)}
                    />
                  </td>
                  <td className="file-name">
                    {icon}
                    {file.name}
                  </td>
                  <td className="file-size">{formatFileSize(file.size)}</td>
                  <td className="file-date">{formatFileDate(file.date)}</td>
                  <td>
                    <button
                      className="download-btn"
                      onClick={() => downloadFile(folderName, file.name)}
                      title="Download file"
                      type="button"
                    >
                      <Download size={12} />
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        
        <Pagination
          currentPage={pagination.currentPage}
          totalPages={pagination.totalPages}
          totalItems={pagination.totalItems}
          itemsPerPage={pagination.itemsPerPage}
          onPageChange={onPageChange}
          onItemsPerPageChange={onItemsPerPageChange}
          className="file-table-pagination"
        />
      </div>
    );
  };

  return (
    <div className="file-manager">
      {/* Stats */}
      <div className="stats">
        <div className="stat-card">
          <div className="stat-label">Total Files</div>
          <div className="stat-value">{totalFiles}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Hourly Files</div>
          <div className="stat-value">{files.hourly.length}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Daily Files</div>
          <div className="stat-value">{files.daily.length}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Selected</div>
          <div className="stat-value">{selectedCount}</div>
        </div>
      </div>

      {/* Date Filter */}
      <div className="date-filter-container">
        <div className="date-filter">
          <div className="date-inputs">
            <div className="date-input-group">
              <label htmlFor="from-date">From Date:</label>
              <input
                id="from-date"
                type="date"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
                className="date-input"
              />
            </div>
            <div className="date-input-group">
              <label htmlFor="to-date">To Date:</label>
              <input
                id="to-date"
                type="date"
                value={toDate}
                onChange={(e) => setToDate(e.target.value)}
                className="date-input"
              />
            </div>
          </div>
          <div className="date-filter-actions">
            <button
              className="button button-primary"
              onClick={handleDateFilter}
              disabled={loading}
              type="button"
            >
              <FolderOpen size={12} />
              Filter by Date
            </button>
            <button
              className="button button-secondary"
              onClick={handleShowAll}
              disabled={loading}
              type="button"
            >
              <File size={12} />
              Show All
            </button>
            <button
              className="button button-outline"
              onClick={handleClearFilter}
              disabled={loading}
              type="button"
            >
              <Square size={12} />
              Clear Filter
            </button>
          </div>
        </div>
        {isFiltering && (
          <div className="filter-status">
            <span className="filter-indicator">
              {fromDate && toDate 
                ? `Filtered by date: ${fromDate} to ${toDate}` 
                : 'Showing all files'
              }
            </span>
          </div>
        )}
      </div>

      {/* Controls */}
      <div className="controls">
        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
          <button
            className="button button-secondary"
            onClick={handleRefresh}
            disabled={loading}
            type="button"
          >
            <RefreshCw size={12} />
            Refresh
          </button>
          
          {files.hourly.length > 0 && (
            <button
              className="button button-primary"
              onClick={() => handleSelectAllHourly(!isAllHourlySelected())}
              disabled={files.hourly.length === 0}
              type="button"
            >
              {isAllHourlySelected() ? <Square size={12} /> : <CheckSquare size={12} />}
              {isAllHourlySelected() ? 'Deselect All Hourly' : 'Select All Hourly'}
            </button>
          )}
          
          {files.daily.length > 0 && (
            <button
              className="button button-primary"
              onClick={() => handleSelectAllDaily(!isAllDailySelected())}
              disabled={files.daily.length === 0}
              type="button"
            >
              {isAllDailySelected() ? <Square size={12} /> : <CheckSquare size={12} />}
              {isAllDailySelected() ? 'Deselect All Daily' : 'Select All Daily'}
            </button>
          )}
          
          <button
            className="button button-info"
            onClick={() => handleSelectAll(!allSelected)}
            disabled={totalFiles === 0}
            type="button"
          >
            {allSelected ? <Square size={12} /> : <CheckSquare size={12} />}
            {allSelected ? 'Deselect All' : 'Select All'}
          </button>
        </div>

        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
          {hasSelectedFiles && (
            <div className="selection-info">
              {selectedCount} file{selectedCount !== 1 ? 's' : ''} selected
            </div>
          )}
          
          <button
            className="button button-success"
            onClick={downloadMultipleFiles}
            disabled={!hasSelectedFiles || downloading}
            type="button"
          >
            <Archive size={12} />
            {downloading ? 'Creating ZIP...' : `Download Selected (${selectedCount})`}
          </button>
        </div>
      </div>

      {/* Error Message */}
      {error && (
        <div className="error">
          <strong>Error:</strong> {error}
        </div>
      )}

      {/* Loading State */}
      {loading && (
        <div className="loading">
          <RefreshCw className="animate-spin" size={24} style={{ marginRight: '0.5rem' }} />
          Loading files from FTP server...
        </div>
      )}

      {/* File Lists */}
      {!loading && !error && (
        <div className="folders-container">
          {/* Hourly Files */}
          <div className="folder-section">
            <div className="folder-header">
              <div className="folder-title">
                <Clock size={16} />
                Hourly Files
                <span className="folder-count">{files.hourly.length}</span>
              </div>
            </div>
            {renderFileTable('Hourly', files.hourly, <Clock size={12} style={{ marginRight: '0.375rem', color: '#6b7280' }} />)}
          </div>

          {/* Daily Files */}
          <div className="folder-section">
            <div className="folder-header">
              <div className="folder-title">
                <Calendar size={16} />
                Daily Files
                <span className="folder-count">{files.daily.length}</span>
              </div>
            </div>
            {renderFileTable('Daily', files.daily, <Calendar size={12} style={{ marginRight: '0.375rem', color: '#6b7280' }} />)}
          </div>
        </div>
      )}
    </div>
  );
};

export default ViewManagedFile;