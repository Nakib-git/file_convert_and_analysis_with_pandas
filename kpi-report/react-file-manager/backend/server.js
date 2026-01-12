const express = require('express');
const cors = require('cors');
const FTP = require('ftp');
const archiver = require('archiver');
const path = require('path');
require('dotenv').config();

const app = express();
const PORT = process.env.PORT || 5000;

// Middleware
app.use(cors({
  origin: process.env.CORS_ORIGIN || 'http://localhost:3000',
  credentials: true
}));
app.use(express.json());

// FTP Configuration
const FTP_CONFIG = {
  host: process.env.FTP_HOST,
  user: process.env.FTP_USERNAME,
  password: process.env.FTP_PASSWORD,
  port: process.env.FTP_PORT || 21,
  connTimeout: 60000,
  pasvTimeout: 60000,
  keepalive: 60000
};

// Helper function to create FTP connection
const createFTPConnection = () => {
  return new Promise((resolve, reject) => {
    const ftp = new FTP();
    
    ftp.on('ready', () => {
      console.log('FTP connection established');
      resolve(ftp);
    });
    
    ftp.on('error', (err) => {
      console.error('FTP connection error:', err);
      reject(err);
    });
    
    ftp.connect(FTP_CONFIG);
  });
};

// Helper function to list files in a directory
const listFTPFiles = (ftp, directory) => {
  return new Promise((resolve, reject) => {
    ftp.list(directory, (err, list) => {
      if (err) {
        console.error(`Error listing files in ${directory}:`, err);
        reject(err);
      } else {
        // Filter only files (not directories)
        const files = list
          .filter(item => item.type === '-')
          .map(item => ({
            name: item.name,
            size: item.size,
            date: item.date,
            path: `${directory}/${item.name}`
          }));
        resolve(files);
      }
    });
  });
};

// API Routes

// Helper function to parse date from filename
const parseDateFromFilename = (filename) => {
  // Extract date from filename patterns like: 
  // - Hourly: 2025-12-29_hour-23.csv, 2025-12-31_hour-2.csv
  // - Daily: 2025-12-29.csv
  
  // Try hourly format first: YYYY-MM-DD_hour-H.csv or YYYY-MM-DD_hour-HH.csv
  const hourlyMatch = filename.match(/^(\d{4})-(\d{2})-(\d{2})_hour-(\d{1,2})\.csv$/);
  if (hourlyMatch) {
    const [, year, month, day, hourStr] = hourlyMatch;
    let hour = parseInt(hourStr);
    
    // Convert 1-24 hour format to 0-23 format for JavaScript Date
    if (hour === 24) {
      hour = 23; // Hour 24 becomes hour 23 (23:00-24:00 period)
    } else if (hour >= 1) {
      hour = hour - 1; // Hour 1 becomes 0, hour 2 becomes 1, etc.
    }
    
    // Create date in local timezone without UTC conversion
    return new Date(parseInt(year), parseInt(month) - 1, parseInt(day), hour, 0, 0);
  }
  
  // Try daily format: YYYY-MM-DD.csv
  const dailyMatch = filename.match(/^(\d{4})-(\d{2})-(\d{2})\.csv$/);
  if (dailyMatch) {
    const [, year, month, day] = dailyMatch;
    // Create date in local timezone without UTC conversion
    return new Date(parseInt(year), parseInt(month) - 1, parseInt(day), 0, 0, 0);
  }
  
  return null;
};

// Helper function to filter files by date range
const filterFilesByDate = (files, fromDate, toDate) => {
  if (!fromDate || !toDate) return files;
  
  // Parse date strings and create date objects in local timezone
  const [fromYear, fromMonth, fromDay] = fromDate.split('-').map(Number);
  const [toYear, toMonth, toDay] = toDate.split('-').map(Number);
  
  const from = new Date(fromYear, fromMonth - 1, fromDay, 0, 0, 0);
  const to = new Date(toYear, toMonth - 1, toDay, 23, 59, 59);
  
  console.log(`Filtering from ${from.toDateString()} to ${to.toDateString()}`);
  
  const filteredFiles = files.filter(file => {
    const fileDate = parseDateFromFilename(file.name);
    console.log(`File: ${file.name} -> Date: ${fileDate ? fileDate.toDateString() + ' ' + fileDate.toTimeString() : 'null'}`);
    
    if (!fileDate) {
      console.log(`Could not parse date from filename: ${file.name}`);
      return false;
    }
    
    const inRange = fileDate >= from && fileDate <= to;
    console.log(`Date ${fileDate.toDateString()} in range [${from.toDateString()} to ${to.toDateString()}]: ${inRange}`);
    return inRange;
  });
  
  console.log(`Filtered ${files.length} files down to ${filteredFiles.length}`);
  return filteredFiles;
};

// Get files from Hourly and Daily folders
app.get('/api/files', async (req, res) => {
  let ftp;
  
  try {
    const { fromDate, toDate, limit } = req.query;
    
    ftp = await createFTPConnection();
    
    const baseDir = process.env.FTP_MERGE_OUTPUT_DIR || '/Mahadi/csv_merge_output';
    const hourlyDir = `${baseDir}/Hourly`;
    const dailyDir = `${baseDir}/Daily`;
    
    console.log(`Fetching files from: ${hourlyDir} and ${dailyDir}`);
    console.log('Query params:', { fromDate, toDate, limit });
    
    // Get files from both directories
    let [hourlyFiles, dailyFiles] = await Promise.all([
      listFTPFiles(ftp, hourlyDir).catch(err => {
        console.warn('Hourly directory not accessible:', err.message);
        return [];
      }),
      listFTPFiles(ftp, dailyDir).catch(err => {
        console.warn('Daily directory not accessible:', err.message);
        return [];
      })
    ]);
    
    // Apply date filtering if provided
    if (fromDate && toDate) {
      console.log(`Filtering files from ${fromDate} to ${toDate}`);
      console.log(`Before filtering - Hourly: ${hourlyFiles.length}, Daily: ${dailyFiles.length}`);
      hourlyFiles = filterFilesByDate(hourlyFiles, fromDate, toDate);
      dailyFiles = filterFilesByDate(dailyFiles, fromDate, toDate);
      console.log(`After filtering - Hourly: ${hourlyFiles.length}, Daily: ${dailyFiles.length}`);
    } else if (limit && !fromDate && !toDate) {
      // Apply limit for default view (first N files)
      const limitNum = parseInt(limit);
      console.log(`Limiting to first ${limitNum} files`);
      
      // Sort by date (newest first) and limit
      hourlyFiles = hourlyFiles
        .sort((a, b) => new Date(b.date) - new Date(a.date))
        .slice(0, Math.ceil(limitNum / 2));
      
      dailyFiles = dailyFiles
        .sort((a, b) => new Date(b.date) - new Date(a.date))
        .slice(0, Math.floor(limitNum / 2));
    }
    
    const result = {
      hourly: hourlyFiles,
      daily: dailyFiles,
      totalFiles: hourlyFiles.length + dailyFiles.length,
      filtered: !!(fromDate && toDate),
      limited: !!limit && !fromDate && !toDate
    };
    
    console.log(`Returning ${result.totalFiles} files (Hourly: ${hourlyFiles.length}, Daily: ${dailyFiles.length})`);
    res.json(result);
    
  } catch (error) {
    console.error('Error fetching files:', error);
    res.status(500).json({ 
      error: 'Failed to fetch files from FTP server',
      details: error.message 
    });
  } finally {
    if (ftp) {
      ftp.end();
    }
  }
});

// Download a single file
app.get('/api/download/:folder/:filename', async (req, res) => {
  let ftp;
  
  try {
    const { folder, filename } = req.params;
    
    if (!['Hourly', 'Daily'].includes(folder)) {
      return res.status(400).json({ error: 'Invalid folder. Must be Hourly or Daily.' });
    }
    
    ftp = await createFTPConnection();
    
    const baseDir = process.env.FTP_MERGE_OUTPUT_DIR || '/Mahadi/csv_merge_output';
    const filePath = `${baseDir}/${folder}/${filename}`;
    
    console.log(`Downloading file: ${filePath}`);
    
    // Set response headers for file download
    res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
    res.setHeader('Content-Type', 'text/csv');
    
    // Stream the file directly to response
    ftp.get(filePath, (err, stream) => {
      if (err) {
        console.error('Error downloading file:', err);
        if (!res.headersSent) {
          res.status(404).json({ error: 'File not found', details: err.message });
        }
        return;
      }
      
      stream.on('close', () => {
        ftp.end();
        console.log(`File ${filename} downloaded successfully`);
      });
      
      stream.on('error', (err) => {
        console.error('Stream error:', err);
        if (!res.headersSent) {
          res.status(500).json({ error: 'Download failed', details: err.message });
        }
        ftp.end();
      });
      
      stream.pipe(res);
    });
    
  } catch (error) {
    console.error('Error in download route:', error);
    if (!res.headersSent) {
      res.status(500).json({ 
        error: 'Failed to download file',
        details: error.message 
      });
    }
    if (ftp) {
      ftp.end();
    }
  }
});

// Download multiple files as a zip
app.post('/api/download-multiple', async (req, res) => {
  let ftp;
  
  try {
    const { files } = req.body;
    
    if (!files || !Array.isArray(files) || files.length === 0) {
      return res.status(400).json({ error: 'No files specified for download' });
    }
    
    ftp = await createFTPConnection();
    
    const baseDir = process.env.FTP_MERGE_OUTPUT_DIR || '/Mahadi/csv_merge_output';
    
    // Set response headers for zip download
    const timestamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, '');
    const zipFilename = `csv_files_${timestamp}.zip`;
    
    res.setHeader('Content-Disposition', `attachment; filename="${zipFilename}"`);
    res.setHeader('Content-Type', 'application/zip');
    
    // Create zip archive
    const archive = archiver('zip', { zlib: { level: 9 } });
    
    archive.on('error', (err) => {
      console.error('Archive error:', err);
      if (!res.headersSent) {
        res.status(500).json({ error: 'Failed to create archive', details: err.message });
      }
    });
    
    archive.pipe(res);
    
    console.log(`Creating zip with ${files.length} files`);
    
    // Process each file
    let processedFiles = 0;
    let errors = [];
    
    for (const file of files) {
      try {
        const filePath = `${baseDir}/${file.folder}/${file.name}`;
        
        await new Promise((resolve, reject) => {
          ftp.get(filePath, (err, stream) => {
            if (err) {
              errors.push(`${file.name}: ${err.message}`);
              resolve();
              return;
            }
            
            // Add file to archive with folder structure
            archive.append(stream, { name: `${file.folder}/${file.name}` });
            
            stream.on('end', () => {
              processedFiles++;
              console.log(`Added ${file.name} to archive (${processedFiles}/${files.length})`);
              resolve();
            });
            
            stream.on('error', (streamErr) => {
              errors.push(`${file.name}: ${streamErr.message}`);
              resolve();
            });
          });
        });
        
      } catch (fileError) {
        errors.push(`${file.name}: ${fileError.message}`);
      }
    }
    
    // Finalize the archive
    console.log(`Archive complete. Processed: ${processedFiles}, Errors: ${errors.length}`);
    if (errors.length > 0) {
      console.warn('Download errors:', errors);
    }
    
    archive.finalize();
    
  } catch (error) {
    console.error('Error in multiple download route:', error);
    if (!res.headersSent) {
      res.status(500).json({ 
        error: 'Failed to download files',
        details: error.message 
      });
    }
  } finally {
    if (ftp) {
      ftp.end();
    }
  }
});

// Health check endpoint
app.get('/api/health', (req, res) => {
  res.json({ 
    status: 'healthy', 
    timestamp: new Date().toISOString(),
    ftpConfig: {
      host: FTP_CONFIG.host,
      port: FTP_CONFIG.port,
      baseDir: process.env.FTP_MERGE_OUTPUT_DIR
    }
  });
});

// Error handling middleware
app.use((err, req, res, next) => {
  console.error('Unhandled error:', err);
  res.status(500).json({ 
    error: 'Internal server error',
    details: err.message 
  });
});

// Start server
app.listen(PORT, () => {
  console.log(`FTP File Manager Backend running on port ${PORT}`);
  console.log(`FTP Host: ${FTP_CONFIG.host}:${FTP_CONFIG.port}`);
  console.log(`Base Directory: ${process.env.FTP_MERGE_OUTPUT_DIR}`);
  console.log(`CORS Origin: ${process.env.CORS_ORIGIN}`);
});