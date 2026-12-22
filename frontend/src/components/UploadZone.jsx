import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileText,
  Loader2,
  UploadCloud,
  X,
} from 'lucide-react';
import {
  getApiInfo,
  extractErrorMessage,
  uploadContract,
} from '../services/api';

const ALLOWED_EXTENSIONS = ['.pdf', '.txt'];

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function UploadZone({ onUploadSuccess }) {
  const [error, setError] = useState('');
  const [samples, setSamples] = useState();
  const [maxMB, setMax] = useState(10);
  useEffect(() => {
    getApiInfo()
      .then((info) => {
        setMax(info.max_file_size_mb || 10);
        if (info.document_mode === 'reviewed' && info.demo_samples === null) {
          setSamples(null);
        } else if (info.document_mode === 'synthetic' && Array.isArray(info.demo_samples)) {
          setSamples(info.demo_samples);
        } else {
          throw new Error('Unknown upload policy');
        }
      })
      .catch(() =>
        setError('Unable to check upload policy. Refresh to try again.'),
      );
  }, []);
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [uploadedContract, setUploadedContract] = useState(null);

  const validateFile = (file) => {
    if (!file) return 'No file selected.';
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      return 'Invalid file type. Only PDF (.pdf) and Text (.txt) files are supported.';
    }
    if (file.size === 0) {
      return 'The selected file is empty.';
    }
    if (file.size > maxMB * 1024 * 1024) {
      return 'File exceeds the ' + maxMB + ' MB maximum size limit.';
    }
    return '';
  };

  const handleFileSelect = (file) => {
    setError('');
    setUploadedContract(null);
    setProgress(0);
    const validationError = validateFile(file);
    if (validationError) {
      setSelectedFile(null);
      setError(validationError);
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) handleFileSelect(file);
  };

  const handleUpload = async () => {
    if (!selectedFile || uploading) return;
    setUploading(true);
    setError('');
    setProgress(0);

    try {
      const res = await uploadContract(selectedFile, (evt) => {
        if (evt.total) {
          setProgress(Math.round((evt.loaded * 100) / evt.total));
        }
      });
      setProgress(100);
      setUploadedContract(res.contract);
      if (onUploadSuccess) onUploadSuccess(res.contract);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setUploading(false);
    }
  };

  const resetSelection = () => {
    setSelectedFile(null);
    setProgress(0);
    setError('');
    setUploadedContract(null);
    if (inputRef.current) inputRef.current.value = '';
  };

  return (
    <div className="card upload">
      {error && (
        <div role="alert">
          <AlertCircle /> {error}
        </div>
      )}
      {uploadedContract ? (
        <>
          <h2 role="status">
            <CheckCircle2 /> Contract uploaded
          </h2>
          <p>
            {uploadedContract.original_name} · {uploadedContract.page_count}{' '}
            {uploadedContract.page_count === 1 ? 'page' : 'pages'} ·{' '}
            {uploadedContract.word_count} words
          </p>
          <div className="row">
            <button className="btn secondary" onClick={resetSelection}>
              Upload another
            </button>
            <Link className="btn" to={'/analysis/' + uploadedContract.id}>
              Open review <ArrowRight />
            </Link>
          </div>
        </>
      ) : (
        <>
          {samples === undefined ? (
            <p role="status">Checking upload policy…</p>
          ) : samples ? (
            <>
              <p className="notice">
                Demo mode · Only the eight built-in synthetic documents are
                accepted. Do not upload personal or confidential information.
              </p>
              <label>
                Sample document{' '}
                <select
                  disabled={uploading}
                  value={selectedFile?.name || ''}
                  onChange={(event) => {
                    const item = samples.find(
                      (entry) => entry.name === event.target.value,
                    );
                    if (!item) return resetSelection();
                    handleFileSelect(
                      new File([item.text], item.name, { type: 'text/plain' }),
                    );
                  }}
                >
                  <option value="">Choose a synthetic document</option>
                  {samples.map((item) => (
                    <option key={item.name} value={item.name}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : (
            <>
              <p className="notice">
                Reviewed mode · Use fictional, non-confidential documents only.
                Choose a searchable PDF or UTF-8 TXT file.
              </p>
              <input
                hidden
                type="file"
                ref={inputRef}
                accept=".pdf,.txt"
                onChange={(e) => {
                  if (e.target.files[0]) handleFileSelect(e.target.files[0]);
                  e.target.value = '';
                }}
              />
              <button
                className={'drop ' + (dragging ? 'drag' : '')}
                disabled={uploading}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  if (uploading) e.preventDefault();
                  else handleDrop(e);
                }}
                onClick={() => inputRef.current.click()}
              >
                <UploadCloud size={38} />
                <strong>Drop your contract here or browse files</strong>PDF or
                TXT · Up to {maxMB} MB
              </button>
            </>
          )}
          {selectedFile && (
            <>
              <div className="bar">
                <strong>
                  <FileText /> {selectedFile.name} ·{' '}
                  {formatBytes(selectedFile.size)}
                </strong>
                <button
                  disabled={uploading}
                  className="icon"
                  aria-label="Remove selection"
                  onClick={resetSelection}
                >
                  <X />
                </button>
              </div>
              {uploading && (
                <progress
                  value={progress}
                  max="100"
                  aria-label="Upload progress"
                />
              )}
              <button
                className="btn"
                disabled={uploading}
                onClick={handleUpload}
              >
                {uploading ? (
                  <>
                    <Loader2 />{' '}
                    {progress === 100 ? 'Extracting text…' : 'Uploading…'}
                  </>
                ) : (
                  'Upload contract'
                )}
              </button>
            </>
          )}
          <p>
            After upload, check the extracted text before starting analysis.
            Review sends text to the AI provider named at confirmation. Use only authorized,
            non-confidential documents without personal or sensitive data.
          </p>
        </>
      )}
    </div>
  );
}
