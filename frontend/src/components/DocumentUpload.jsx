import React, { useRef } from 'react';
import { Upload } from 'lucide-react';

export default function DocumentUpload({ onUpload, isLoading }) {
  const fileInputRef = useRef(null);

  const handleFileSelect = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    // Validate file type
    const validTypes = ['application/pdf', 'text/plain'];
    if (!validTypes.includes(file.type)) {
      alert('Only PDF and TXT files are supported');
      return;
    }

    // Validate file size (10MB)
    const maxSize = 10 * 1024 * 1024;
    if (file.size > maxSize) {
      alert('File is too large. Maximum size is 10MB');
      return;
    }

    onUpload(file);
  };

  return (
    <div className="document-upload">
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.txt"
        onChange={handleFileSelect}
        style={{ display: 'none' }}
      />
      <button
        className="upload-btn"
        onClick={() => fileInputRef.current?.click()}
        disabled={isLoading}
      >
        <Upload size={18} />
        {isLoading ? 'Uploading...' : 'Upload Document'}
      </button>
    </div>
  );
}

