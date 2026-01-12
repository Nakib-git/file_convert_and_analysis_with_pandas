import React from 'react';

// Simple arrow components using text symbols
const ArrowLeft = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>‹</span>
);

const ArrowRight = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>›</span>
);

const DoubleArrowLeft = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>«</span>
);

const DoubleArrowRight = ({ size }: { size: number }) => (
  <span style={{ fontSize: size }}>»</span>
);

interface PaginationProps {
  currentPage: number;
  totalPages: number;
  totalItems: number;
  itemsPerPage: number;
  onPageChange: (page: number) => void;
  onItemsPerPageChange?: (itemsPerPage: number) => void;
  className?: string;
}

const Pagination: React.FC<PaginationProps> = ({
  currentPage,
  totalPages,
  totalItems,
  itemsPerPage,
  onPageChange,
  onItemsPerPageChange,
  className = ''
}) => {
  const startItem = Math.min((currentPage - 1) * itemsPerPage + 1, totalItems);
  const endItem = Math.min(currentPage * itemsPerPage, totalItems);

  const getVisiblePages = (): number[] => {
    const maxVisible = 5;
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

  const visiblePages = getVisiblePages();

  if (totalItems === 0) {
    return null;
  }

  return (
    <div className={`pagination-container ${className}`}>
      <div className="pagination-info">
        <span>
          Showing {startItem}-{endItem} of {totalItems} items
        </span>
        
        {onItemsPerPageChange && (
          <div className="items-per-page">
            <label htmlFor="items-per-page">Items per page:</label>
            <select
              id="items-per-page"
              value={itemsPerPage}
              onChange={(e) => onItemsPerPageChange(Number(e.target.value))}
              className="items-per-page-select"
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
              <option value={20}>20</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
          </div>
        )}
      </div>

      {totalPages > 1 && (
        <div className="pagination-controls">
          <button
            type="button"
            className="pagination-btn"
            disabled={currentPage === 1}
            onClick={() => onPageChange(1)}
            title="First page"
          >
            <DoubleArrowLeft size={16} />
          </button>

          <button
            type="button"
            className="pagination-btn"
            disabled={currentPage === 1}
            onClick={() => onPageChange(currentPage - 1)}
            title="Previous page"
          >
            <ArrowLeft size={16} />
          </button>

          <div className="pagination-pages">
            {visiblePages.map((page) => (
              <button
                key={page}
                type="button"
                className={`pagination-btn pagination-page ${
                  page === currentPage ? 'active' : ''
                }`}
                onClick={() => onPageChange(page)}
              >
                {page}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="pagination-btn"
            disabled={currentPage === totalPages}
            onClick={() => onPageChange(currentPage + 1)}
            title="Next page"
          >
            <ArrowRight size={16} />
          </button>

          <button
            type="button"
            className="pagination-btn"
            disabled={currentPage === totalPages}
            onClick={() => onPageChange(totalPages)}
            title="Last page"
          >
            <DoubleArrowRight size={16} />
          </button>
        </div>
      )}
    </div>
  );
};

export default Pagination;